import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'

import { AuthContext } from '../state/authContext'
import { OrgContext } from '../state/orgContext'
import { commitmentFixture, deferred, taskFixture, workAuthState, workOrgState, workWorkspace } from '../test/workFixtures'
import type { ConversationMessage } from '../types/api'
import { GeneralAssistantPage } from './GeneralAssistantPage'

const ownMessage: ConversationMessage = { id: 'message-1', conversation_id: 'conversation-1', organization_id: 'o1', sender_type: 'user', sender_id: 'u1', message_type: 'text', content: 'Maybe we could send something to someone tomorrow.', sequence_number: 1, status: 'completed', created_at: '2026-11-07T10:00:00Z' }

describe('General Assistant manual work actions', () => {
  beforeEach(() => { vi.restoreAllMocks(); localStorage.clear(); localStorage.setItem('actflow_token', 'mock-token') })

  function mockApi(messages = [ownMessage]) {
    return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = new URL(String(input), 'http://localhost')
      if (url.pathname.endsWith('/conversations')) return new Response(JSON.stringify([{ id: 'conversation-1', organization_id: 'o1', workspace_id: 'w1', daily_workspace_id: null, created_by: 'u1', title: 'Planning', conversation_type: 'general', origin: 'user', status: 'active', created_at: '2026-11-07T10:00:00Z', updated_at: '2026-11-07T10:00:00Z' }]))
      if (url.pathname.endsWith('/messages') && init?.method !== 'POST') return new Response(JSON.stringify(messages))
      if (url.pathname.endsWith('/tasks') && init?.method === 'POST') return new Response(JSON.stringify(taskFixture({ source_type: 'conversation', source_reference: 'message-1' })), { status: 201 })
      if (url.pathname.endsWith('/commitments') && init?.method === 'POST') return new Response(JSON.stringify(commitmentFixture({ source_type: 'conversation', source_reference: 'message-1' })), { status: 201 })
      return new Response(JSON.stringify({ detail: 'Unhandled controlled work test request' }), { status: 404 })
    })
  }

  function renderPage() {
    function tree(changed: 'user' | 'workspace' | 'organization' | null = null) {
      const user = changed === 'user' ? { id: 'u2', email: 'u2@example.test', display_name: 'U2' } : workAuthState().user
      const workspace = changed === 'workspace' ? { ...workWorkspace, id: 'w2' } : changed === 'organization' ? { ...workWorkspace, id: 'w3', organization_id: 'o2' } : workWorkspace
      const org = changed === 'organization' ? workOrgState({ currentOrg: { id: 'o2', name: 'Other', slug: 'other', status: 'active', timezone: 'UTC' }, currentOrgId: 'o2', currentWorkspace: workspace, currentWorkspaceId: workspace.id }) : workOrgState({ currentWorkspace: workspace, currentWorkspaceId: workspace.id })
      return <MemoryRouter><AuthContext.Provider value={workAuthState({ user })}><OrgContext.Provider value={org}><GeneralAssistantPage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
    }
    const view = render(tree())
    return { ...view, changeContext: (changed: 'user' | 'workspace' | 'organization') => view.rerender(tree(changed)) }
  }

  it.each(['task', 'commitment'] as const)('offers a reviewed %s action without extracting tentative text or automatically saving', async (kind) => {
    const fetchSpy = mockApi()
    renderPage()
    const mutations = () => fetchSpy.mock.calls.filter(([input, init]) => /\/(tasks|commitments)$/.test(String(input)) && init?.method === 'POST')
    await userEvent.click(await screen.findByRole('button', { name: `Create ${kind}` }))
    expect(screen.getByRole('button', { name: 'Remember' })).toBeInTheDocument()
    expect(screen.getByLabelText('Title')).toHaveValue('')
    expect(screen.getByLabelText('Description (optional)')).toHaveValue(ownMessage.content)
    expect(screen.getByLabelText('Due date (optional, browser timezone)')).toHaveValue('')
    if (kind === 'commitment') expect(screen.getByLabelText('Committed to (optional)')).toHaveValue('')
    expect(screen.getByText(/Tentative language is not automatically a promise/)).toBeInTheDocument()
    expect(mutations()).toHaveLength(0)
    await userEvent.type(screen.getByLabelText('Title'), 'Explicitly reviewed record')
    await userEvent.click(screen.getByRole('button', { name: `Review ${kind}` }))
    expect(mutations()).toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: `Confirm and create ${kind}` }))
    await screen.findByText(/created pending after your review/)
    expect(mutations()).toHaveLength(1)
    expect(JSON.parse(String(mutations()[0][1]?.body))).toMatchObject({ workspace_id: 'w1', title: 'Explicitly reviewed record', source_message_id: 'message-1', due_at: null })
    expect(screen.getByText(ownMessage.content)).toBeInTheDocument()
    expect(localStorage.length).toBe(1)
    expect(localStorage.getItem('actflow_token')).toBe('mock-token')
  })

  it('never offers work creation on assistant, another user, system, pending, or failed messages', async () => {
    mockApi([ownMessage, { ...ownMessage, id: 'other', sender_id: 'u2' }, { ...ownMessage, id: 'assistant', sender_type: 'assistant', sender_id: null }, { ...ownMessage, id: 'system', sender_type: 'system', sender_id: null }, { ...ownMessage, id: 'pending', status: 'pending' }, { ...ownMessage, id: 'failed', status: 'failed' }])
    renderPage()
    await screen.findByRole('button', { name: 'Create task' })
    expect(screen.getAllByRole('button', { name: 'Create task' })).toHaveLength(1)
    expect(screen.getAllByRole('button', { name: 'Create commitment' })).toHaveLength(1)
    expect(screen.getAllByRole('button', { name: 'Remember' })).toHaveLength(1)
  })

  it('cancels a reviewed action without saving or altering the original conversation', async () => {
    const fetchSpy = mockApi()
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Create task' }))
    await userEvent.type(screen.getByLabelText('Title'), 'Do not save this')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(within(screen.getByRole('region', { name: 'Review task' })).getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('region', { name: 'Review task' })).not.toBeInTheDocument()
    expect(screen.getByText(ownMessage.content)).toBeInTheDocument()
    expect(fetchSpy.mock.calls.some(([input, init]) => String(input).endsWith('/tasks') && init?.method === 'POST')).toBe(false)
  })

  it.each(['user', 'workspace', 'organization'] as const)('clears reviewed work and aborts stale saves when %s changes', async (changed) => {
    const fetchSpy = mockApi()
    const implementation = fetchSpy.getMockImplementation()!
    const pending = deferred<Response>()
    fetchSpy.mockImplementation((input, init) => String(input).endsWith('/tasks') && init?.method === 'POST' ? pending.promise : implementation(input, init))
    const { changeContext } = renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Create task' }))
    await userEvent.type(screen.getByLabelText('Title'), 'Old context draft')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create task' }))
    const signal = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith('/tasks') && init?.method === 'POST')![1]!.signal!
    changeContext(changed)
    expect(signal.aborted).toBe(true)
    expect(screen.queryByRole('region', { name: 'Review task' })).not.toBeInTheDocument()
    await act(async () => pending.resolve(new Response(JSON.stringify(taskFixture()), { status: 201 })))
    expect(screen.queryByText(/created pending after your review/)).not.toBeInTheDocument()
    expect(screen.queryByText('Old context draft')).not.toBeInTheDocument()
  })
})
