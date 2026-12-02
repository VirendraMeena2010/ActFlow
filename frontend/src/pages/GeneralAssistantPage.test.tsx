import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'

import { AuthProvider } from '../state/authProvider'
import { OrgProvider } from '../state/orgProvider'
import { GeneralAssistantPage } from './GeneralAssistantPage'
import type { Conversation } from '../types/api'
import { deferred, memoryAuthState, memoryFixture, memoryOrgState, memoryWorkspace } from '../test/memoryFixtures'
import { AuthContext } from '../state/authContext'
import { OrgContext } from '../state/orgContext'

describe('GeneralAssistantPage', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('actflow_token', 'tok')
    vi.restoreAllMocks()
  })

  function mockApi(initialMessages: Array<Record<string, unknown>> = []) {
    const conversations: Conversation[] = [
      {
        id: 'c1',
        organization_id: 'o1',
        workspace_id: 'w1',
        daily_workspace_id: null,
        created_by: 'u1',
        title: 'Planning',
        conversation_type: 'general',
        origin: 'user',
        status: 'active',
        created_at: '2026-11-07T00:00:00Z',
        updated_at: '2026-11-07T00:00:00Z',
      },
    ]
    let messages: Array<Record<string, unknown>> = initialMessages
    return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.endsWith('/auth/me')) {
        return new Response(JSON.stringify({ id: 'u1', email: 'a@x.com', display_name: 'A' }), {
          status: 200,
        })
      }
      if (url.endsWith('/organizations') && method === 'GET') {
        return new Response(
          JSON.stringify([{ id: 'o1', name: 'One', slug: 'one', status: 'active', timezone: 'UTC' }]),
          { status: 200 },
        )
      }
      if (url.endsWith('/organizations/o1/members')) return new Response(JSON.stringify([]), { status: 200 })
      if (url.endsWith('/organizations/o1/access')) return new Response(JSON.stringify({ organization_id: 'o1', role: 'member', environment: 'employee', workspace_id: 'w1', can_create_workspaces: false }))
      if (url.endsWith('/organizations/o1/workspaces/w1/members')) return new Response(JSON.stringify(memoryOrgState().workspaceMembers))
      if (url.endsWith('/organizations/o1/invitations')) return new Response(JSON.stringify([]), { status: 200 })
      if (url.endsWith('/organizations/o1/workspaces')) {
        return new Response(
          JSON.stringify([
            {
              id: 'w1',
              organization_id: 'o1',
              workspace_type: 'general',
              name: 'W1',
              status: 'active',
              timezone: 'UTC',
              created_by: 'u1',
            },
          ]),
          { status: 200 },
        )
      }
      if (url.includes('/conversations?') && method === 'GET') {
        return new Response(JSON.stringify(conversations), { status: 200 })
      }
      if (url.endsWith('/conversations') && method === 'POST') {
        const created = { ...conversations[0], id: 'c2', title: null }
        conversations.unshift(created)
        return new Response(JSON.stringify(created), { status: 201 })
      }
      if (url.endsWith('/conversations/c1/messages') && method === 'GET') {
        return new Response(JSON.stringify(messages), { status: 200 })
      }
      if (url.endsWith('/conversations/c2/messages') && method === 'GET') {
        return new Response(JSON.stringify([]), { status: 200 })
      }
      if (url.endsWith('/conversations/c1/messages') && method === 'POST') {
        const userMessage = {
          id: 'm1',
          conversation_id: 'c1',
          organization_id: 'o1',
          sender_type: 'user',
          sender_id: 'u1',
          message_type: 'text',
          content: 'Hello',
          sequence_number: 1,
          status: 'completed',
          created_at: '2026-11-07T00:00:00Z',
        }
        const assistantMessage = {
          ...userMessage,
          id: 'm2',
          sender_type: 'assistant',
          sender_id: null,
          content: 'mock response',
          sequence_number: 2,
        }
        messages = [userMessage, assistantMessage]
        return new Response(
          JSON.stringify({
            conversation_id: 'c1',
            user_message: userMessage,
            assistant_message: assistantMessage,
            generation_error: null,
          }),
          { status: 201 },
        )
      }
      if (url.endsWith('/memories') && method === 'POST') {
        const payload = JSON.parse(String(init?.body)) as { content: string; scope: 'private' | 'workspace' | 'organization' }
        return new Response(JSON.stringify(memoryFixture({ content: payload.content, scope: payload.scope, source_type: 'conversation', source_reference: 'm1' })), { status: 201 })
      }
      return new Response(JSON.stringify({ detail: `unhandled ${method} ${url}` }), { status: 404 })
    })
  }

  function renderPage() {
    localStorage.setItem(
      'actflow_selection_v1',
      JSON.stringify({ organizationId: 'o1', workspaceId: 'w1' }),
    )
    return render(
      <MemoryRouter>
        <AuthProvider>
          <OrgProvider>
            <GeneralAssistantPage />
          </OrgProvider>
        </AuthProvider>
      </MemoryRouter>,
    )
  }

  it('lists conversations and sends a message', async () => {
    mockApi()
    renderPage()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Planning' })).toBeInTheDocument())
    expect(await screen.findByText('No messages yet. Send the first one below.')).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Message'), 'Hello')
    await userEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(screen.getByText('mock response')).toBeInTheDocument())
    expect(screen.getByText('Hello')).toBeInTheDocument()
  })

  it('creates a new conversation', async () => {
    mockApi()
    renderPage()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Planning' })).toBeInTheDocument())
    await userEvent.click(screen.getByRole('button', { name: 'New conversation' }))
    await waitFor(() =>
      expect(screen.getAllByRole('button', { name: 'Untitled conversation' }).length).toBeGreaterThan(0),
    )
  })

  it('opens Remember for review only and never automatically captures a sent message or assistant reply', async () => {
    const fetchSpy = mockApi()
    renderPage()
    await screen.findByRole('button', { name: 'Planning' })
    await waitFor(() => expect(screen.getByLabelText('Message')).toBeEnabled())
    await userEvent.type(screen.getByLabelText('Message'), 'Hello')
    await userEvent.click(screen.getByRole('button', { name: 'Send' }))
    await screen.findByText('mock response')
    expect(screen.getAllByRole('button', { name: 'Remember' })).toHaveLength(1)
    const memorySaves = () => fetchSpy.mock.calls.filter(([input, init]) => String(input).endsWith('/memories') && init?.method === 'POST')
    expect(memorySaves()).toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: 'Remember' }))
    expect(screen.getByLabelText('Content')).toHaveValue('Hello')
    expect(screen.getByLabelText('Visibility')).toHaveValue('private')
    expect(screen.getByText(/your completed conversation message/)).toBeInTheDocument()
    expect(memorySaves()).toHaveLength(0)
    await userEvent.clear(screen.getByLabelText('Content'))
    await userEvent.type(screen.getByLabelText('Content'), 'Only this reviewed fact')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    expect(memorySaves()).toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    await screen.findByText(/Memory saved after your review/)
    expect(memorySaves()).toHaveLength(1)
    expect(JSON.parse(String(memorySaves()[0][1]?.body))).toMatchObject({ workspace_id: 'w1', scope: 'private', content: 'Only this reviewed fact', source_message_id: 'm1' })
    expect(screen.getByText('Hello')).toBeInTheDocument()
    expect(screen.getByText('mock response')).toBeInTheDocument()
    expect(localStorage.getItem('actflow_selection_v1')).not.toContain('Only this reviewed fact')
  })

  it('never offers Remember on another user, assistant, system, pending, or failed messages', async () => {
    const message = { id: 'own', conversation_id: 'c1', organization_id: 'o1', sender_type: 'user', sender_id: 'u1', message_type: 'text', content: 'Own completed message', sequence_number: 1, status: 'completed', created_at: '2026-11-07T00:00:00Z' }
    mockApi([
      message,
      { ...message, id: 'other', sender_id: 'u2', content: 'Other member message', sequence_number: 2 },
      { ...message, id: 'assistant', sender_type: 'assistant', sender_id: null, content: 'Assistant inferred fact', sequence_number: 3 },
      { ...message, id: 'system', sender_type: 'system', sender_id: null, content: 'System context', sequence_number: 4 },
      { ...message, id: 'pending', status: 'pending', content: 'Pending message', sequence_number: 5 },
      { ...message, id: 'failed', status: 'failed', content: 'Failed message', sequence_number: 6 },
    ])
    renderPage()
    await screen.findByText('Failed message')
    expect(screen.getAllByRole('button', { name: 'Remember' })).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Remember' }).closest('li')).toHaveTextContent('Own completed message')
    expect(screen.queryByLabelText('Content')).not.toBeInTheDocument()
  })

  it('cancels a Remember review without saving or changing the conversation', async () => {
    const fetchSpy = mockApi([{ id: 'm1', conversation_id: 'c1', organization_id: 'o1', sender_type: 'user', sender_id: 'u1', message_type: 'text', content: 'Remember only if confirmed', sequence_number: 1, status: 'completed', created_at: '2026-11-07T00:00:00Z' }])
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Remember' }))
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('region', { name: 'Review memory' })).not.toBeInTheDocument()
    expect(screen.getByText('Remember only if confirmed')).toBeInTheDocument()
    expect(fetchSpy.mock.calls.some(([input, init]) => String(input).endsWith('/memories') && init?.method === 'POST')).toBe(false)
  })

  it.each(['workspace', 'user'])('clears Remember review and aborts its pending save when %s changes', async (changedContext) => {
    const message = { id: 'm1', conversation_id: 'c1', organization_id: 'o1', sender_type: 'user', sender_id: 'u1', message_type: 'text', content: 'Review this source message', sequence_number: 1, status: 'completed', created_at: '2026-11-07T00:00:00Z' }
    const fetchSpy = mockApi([message])
    const implementation = fetchSpy.getMockImplementation()!
    const pending = deferred<Response>()
    fetchSpy.mockImplementation((input, init) => String(input).endsWith('/memories') && init?.method === 'POST' ? pending.promise : implementation(input, init))
    function tree(changed: boolean) {
      const workspace = changed && changedContext === 'workspace' ? { ...memoryWorkspace, id: 'w2' } : memoryWorkspace
      const user = changed && changedContext === 'user' ? { id: 'u2', email: 'other@example.test', display_name: 'Other' } : memoryAuthState().user
      return <MemoryRouter><AuthContext.Provider value={memoryAuthState({ user })}><OrgContext.Provider value={memoryOrgState({ currentWorkspace: workspace, currentWorkspaceId: workspace.id })}><GeneralAssistantPage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
    }
    const { rerender } = render(tree(false))
    await userEvent.click(await screen.findByRole('button', { name: 'Remember' }))
    await userEvent.clear(screen.getByLabelText('Content'))
    await userEvent.type(screen.getByLabelText('Content'), 'Private reviewed draft')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    const signal = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith('/memories') && init?.method === 'POST')![1]!.signal!
    rerender(tree(true))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByRole('region', { name: 'Review memory' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remember' })).not.toBeInTheDocument()
    await act(async () => pending.resolve(new Response(JSON.stringify(memoryFixture({ content: 'Private reviewed draft' })), { status: 201 })))
    expect(screen.queryByText(/Memory saved after your review/)).not.toBeInTheDocument()
    expect(screen.queryByText('Private reviewed draft')).not.toBeInTheDocument()
  })

  it('uses General type in an assigned legacy-Daily workspace without initializing a Daily cockpit', async () => {
    const fetchSpy = mockApi()
    render(<MemoryRouter><AuthContext.Provider value={memoryAuthState()}><OrgContext.Provider value={memoryOrgState({ currentWorkspace: { ...memoryWorkspace, workspace_type: 'daily' } })}><GeneralAssistantPage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>)
    await screen.findByText('No messages yet. Send the first one below.')
    await userEvent.click(screen.getByRole('button', { name: 'New conversation' }))
    await screen.findByRole('button', { name: 'Untitled conversation' })
    const list = fetchSpy.mock.calls.find(([input]) => String(input).includes('/conversations?'))!
    expect(Object.fromEntries(new URL(String(list[0]), 'http://localhost').searchParams)).toEqual({ workspace_id: 'w1', conversation_type: 'general' })
    const create = fetchSpy.mock.calls.find(([input, init]) => String(input).endsWith('/conversations') && init?.method === 'POST')!
    expect(JSON.parse(String(create[1]?.body))).toEqual({ workspace_id: 'w1', conversation_type: 'general' })
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes('/daily-workspaces/'))).toBe(false)
  })

  it.each(['workspace', 'organization', 'user', 'session'])('aborts and ignores a late sent-message response after %s changes', async (changedContext) => {
    const fetchSpy = mockApi()
    const implementation = fetchSpy.getMockImplementation()!
    const pending = deferred<Response>()
    fetchSpy.mockImplementation((input, init) => String(input).endsWith('/conversations/c1/messages') && init?.method === 'POST' ? pending.promise : implementation(input, init))
    function tree(changed: boolean) {
      const workspace = changed && changedContext === 'workspace' ? { ...memoryWorkspace, id: 'w2' } : changed && changedContext === 'organization' ? { ...memoryWorkspace, organization_id: 'o2' } : memoryWorkspace
      const organization = changed && changedContext === 'organization' ? { ...memoryOrgState().currentOrg!, id: 'o2' } : memoryOrgState().currentOrg!
      const user = changed && changedContext === 'user' ? { id: 'u2', email: 'other@example.test', display_name: 'Other' } : memoryAuthState().user
      return <MemoryRouter><AuthContext.Provider value={memoryAuthState({ user, sessionId: changed && changedContext === 'session' ? 'new-session' : 'test-session' })}><OrgContext.Provider value={memoryOrgState({ currentOrg: organization, currentOrgId: organization.id, currentWorkspace: workspace, currentWorkspaceId: workspace.id })}><GeneralAssistantPage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
    }
    const { rerender } = render(tree(false))
    await screen.findByText('No messages yet. Send the first one below.')
    await userEvent.type(screen.getByLabelText('Message'), 'Old context draft')
    await userEvent.click(screen.getByRole('button', { name: 'Send' }))
    const signal = fetchSpy.mock.calls.find(([, init]) => init?.method === 'POST')![1]!.signal!
    rerender(tree(true))
    const message = { id: 'late-user', conversation_id: 'c1', organization_id: 'o1', sender_type: 'user', sender_id: 'u1', status: 'completed', content: 'Late old reply', sequence_number: 1 }
    await act(async () => pending.resolve(new Response(JSON.stringify({ conversation_id: 'c1', user_message: message, assistant_message: { ...message, id: 'late-assistant', sender_type: 'assistant', sequence_number: 2 }, generation_error: null }), { status: 201 })))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByText('Late old reply')).not.toBeInTheDocument()
    expect(screen.queryByDisplayValue('Old context draft')).not.toBeInTheDocument()
  })

  it('does not select a delayed created conversation after the user selected another existing conversation', async () => {
    const fetchSpy = mockApi()
    const implementation = fetchSpy.getMockImplementation()!
    const pending = deferred<Response>()
    const conversation = { id: 'c1', organization_id: 'o1', workspace_id: 'w1', daily_workspace_id: null, created_by: 'u1', title: 'Planning', conversation_type: 'general', status: 'active' }
    fetchSpy.mockImplementation((input, init) => {
      if (String(input).includes('/conversations?')) return Promise.resolve(new Response(JSON.stringify([conversation, { ...conversation, id: 'c2', title: 'Other conversation' }])))
      if (String(input).endsWith('/conversations') && init?.method === 'POST') return pending.promise
      return implementation(input, init)
    })
    renderPage()
    await screen.findByText('No messages yet. Send the first one below.')
    await userEvent.click(screen.getByRole('button', { name: 'New conversation' }))
    await userEvent.click(screen.getByRole('button', { name: 'Other conversation' }))
    await act(async () => pending.resolve(new Response(JSON.stringify({ ...conversation, id: 'c3', title: 'Delayed new conversation' }), { status: 201 })))
    expect(screen.getByRole('button', { name: 'Other conversation' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Delayed new conversation' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('isolates a pending send when selecting another conversation in the same workspace', async () => {
    const fetchSpy = mockApi()
    const implementation = fetchSpy.getMockImplementation()!
    const pending = deferred<Response>()
    const conversation = { id: 'c1', organization_id: 'o1', workspace_id: 'w1', daily_workspace_id: null, created_by: 'u1', title: 'Planning', conversation_type: 'general', status: 'active' }
    fetchSpy.mockImplementation((input, init) => {
      if (String(input).includes('/conversations?')) return Promise.resolve(new Response(JSON.stringify([conversation, { ...conversation, id: 'c2', title: 'Other conversation' }])))
      if (String(input).endsWith('/conversations/c1/messages') && init?.method === 'POST') return pending.promise
      return implementation(input, init)
    })
    renderPage()
    await screen.findByText('No messages yet. Send the first one below.')
    await userEvent.type(screen.getByLabelText('Message'), 'Planning-only draft')
    await userEvent.click(screen.getByRole('button', { name: 'Send' }))
    const signal = fetchSpy.mock.calls.find(([, init]) => init?.method === 'POST')![1]!.signal!
    await userEvent.click(screen.getByRole('button', { name: 'Other conversation' }))
    await screen.findByText('No messages yet. Send the first one below.')
    await act(async () => pending.reject(new Error('Late old failure')))
    expect(signal.aborted).toBe(true)
    expect(screen.getByLabelText('Message')).toHaveValue('')
    expect(screen.queryByText(/Late old failure/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Other conversation' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('requires history reconciliation after an uncertain send failure and never automatically resends', async () => {
    const fetchSpy = mockApi()
    const implementation = fetchSpy.getMockImplementation()!
    fetchSpy.mockImplementation((input, init) => String(input).endsWith('/conversations/c1/messages') && init?.method === 'POST' ? Promise.reject(new TypeError('offline')) : implementation(input, init))
    renderPage()
    await screen.findByText('No messages yet. Send the first one below.')
    await userEvent.type(screen.getByLabelText('Message'), 'Explicit draft')
    await userEvent.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Delivery may be uncertain')
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
    expect(fetchSpy.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'Refresh messages' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Send' })).toBeEnabled())
    expect(fetchSpy.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(1)
  })

  it('does not load another employee-owned conversation or a Daily history returned by an inconsistent General list', async () => {
    const fetchSpy = mockApi()
    const implementation = fetchSpy.getMockImplementation()!
    fetchSpy.mockImplementation((input, init) => String(input).includes('/conversations?') ? Promise.resolve(new Response(JSON.stringify([{ id: 'foreign', created_by: 'u2', organization_id: 'o1', workspace_id: 'w1', conversation_type: 'general', title: 'Another employee history' }, { id: 'daily', created_by: 'u1', organization_id: 'o1', workspace_id: 'w1', conversation_type: 'daily_user', daily_workspace_id: 'day-1', title: 'Daily history' }]))) : implementation(input, init))
    renderPage()
    await screen.findByText('No conversations yet. Start one to talk with ActFlow.')
    expect(screen.queryByRole('button', { name: 'Another employee history' })).not.toBeInTheDocument()
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes('/conversations/foreign/messages'))).toBe(false)
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes('/conversations/daily/messages'))).toBe(false)
  })
})
