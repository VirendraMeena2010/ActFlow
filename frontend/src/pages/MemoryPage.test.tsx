import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'

import { localDateTime, localDateTimeToIso } from '../features/memory/presentation'
import { ApiRequestError } from '../services/api'
import { memoryClient } from '../services/memoryClient'
import { AuthContext, type AuthState } from '../state/authContext'
import { OrgContext, type OrgState } from '../state/orgContext'
import { deferred, memoryAuthState, memoryFixture, memoryOrgState, memoryWorkspace } from '../test/memoryFixtures'
import type { MemoryDetail, MemoryListResult, MemorySearchResult } from '../types/memory'
import { MemoryPage } from './MemoryPage'

vi.mock('../services/memoryClient', () => ({ memoryClient: { list: vi.fn(), get: vi.fn(), create: vi.fn(), update: vi.fn(), supersede: vi.fn(), delete: vi.fn(), search: vi.fn() } }))

const secondWorkspace = { ...memoryWorkspace, id: 'w2', name: 'Operations' }

describe('MemoryPage', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    vi.mocked(memoryClient.list).mockResolvedValue({ items: [memoryFixture()], total: 1, limit: 50, offset: 0 })
    vi.mocked(memoryClient.get).mockResolvedValue(memoryFixture())
    vi.mocked(memoryClient.create).mockResolvedValue(memoryFixture({ id: 'created-memory' }))
    vi.mocked(memoryClient.update).mockResolvedValue(memoryFixture({ version_number: 2 }))
    vi.mocked(memoryClient.supersede).mockResolvedValue(memoryFixture({ id: 'replacement-memory', supersedes_id: 'memory-1' }))
    vi.mocked(memoryClient.delete).mockResolvedValue(undefined)
    vi.mocked(memoryClient.search).mockResolvedValue({ items: [], method: 'lexical' })
  })

  function renderPage(org = memoryOrgState(), auth = memoryAuthState()) {
    function tree(orgState: OrgState, authState: AuthState) {
      return <MemoryRouter><AuthContext.Provider value={authState}><OrgContext.Provider value={orgState}><MemoryPage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
    }
    const view = render(tree(org, auth))
    return { ...view, changeContext: (orgState: OrgState, authState = auth) => view.rerender(tree(orgState, authState)) }
  }

  async function inspectFirst() {
    await userEvent.click(await screen.findByRole('button', { name: 'Inspect memory Target market' }))
    await screen.findByRole('button', { name: 'Delete memory' })
    return screen.getByRole('region', { name: 'Memory details' })
  }

  it('requires an authorized organization/workspace and distinguishes context loading', () => {
    const { changeContext } = renderPage(memoryOrgState({ currentWorkspace: null }))
    expect(screen.getByRole('link', { name: 'View assignment' })).toHaveAttribute('href', '/employee')
    expect(memoryClient.list).not.toHaveBeenCalled()
    changeContext(memoryOrgState({ workspacesLoading: true }))
    expect(screen.getByRole('status')).toHaveTextContent('Loading memory context')
  })

  it('lists all supported statuses by default and never performs automatic capture', async () => {
    const historical = memoryFixture({ id: 'historical', summary: 'Previous target', status: 'superseded', is_current: false })
    const expired = memoryFixture({ id: 'expired', summary: 'Expired operation', valid_until: '2020-01-01T00:00:00Z', is_current: false, memory_type: 'recent_operations' })
    vi.mocked(memoryClient.list).mockResolvedValue({ items: [memoryFixture(), historical, expired], total: 3, limit: 50, offset: 0 })
    renderPage()
    await screen.findByRole('button', { name: 'Inspect memory Previous target' })
    expect(memoryClient.list).toHaveBeenCalledWith('w1', { limit: 50, offset: 0 }, expect.any(AbortSignal))
    expect(screen.getByLabelText('Filter status')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Inspect memory Expired operation' }).closest('li')).toHaveTextContent('Not current')
    expect(screen.getByText(/its history remains independently authorized and owner-bound/)).toBeInTheDocument()
    expect(memoryClient.create).not.toHaveBeenCalled()
    expect(memoryClient.update).not.toHaveBeenCalled()
    expect(memoryClient.supersede).not.toHaveBeenCalled()
    expect(localStorage.length).toBe(0)
  })

  it('shows loading, denied errors, retry, and empty states without claiming success', async () => {
    const pending = deferred<MemoryListResult>()
    vi.mocked(memoryClient.list).mockReturnValueOnce(pending.promise)
    renderPage()
    expect(screen.getByText('Loading memories...')).toBeInTheDocument()
    await act(async () => pending.reject(new ApiRequestError(403, 'Workspace access denied')))
    expect(await screen.findByRole('alert')).toHaveTextContent('Workspace access denied')
    vi.mocked(memoryClient.list).mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    await userEvent.click(screen.getByRole('button', { name: 'Retry loading memories' }))
    expect(await screen.findByText(/No memories match these filters/)).toBeInTheDocument()
    expect(screen.queryByText(/Memory saved/)).not.toBeInTheDocument()
  })

  it('uses bounded paging and resets the offset when category/scope/status filters change', async () => {
    vi.mocked(memoryClient.list).mockImplementation(async (_workspaceId, options) => options?.offset === 50
      ? { items: [memoryFixture({ summary: 'Last record' })], total: 51, limit: 50, offset: 50 }
      : { items: Array.from({ length: 50 }, (_, index) => memoryFixture({ id: `memory-${index}`, summary: `Record ${index}` })), total: 51, limit: 50, offset: 0 })
    renderPage()
    await screen.findByText('1-50 of 51 records.')
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    await screen.findByText('51-51 of 51 records.')
    expect(memoryClient.list).toHaveBeenLastCalledWith('w1', { limit: 50, offset: 50 }, expect.any(AbortSignal))
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
    await userEvent.selectOptions(screen.getByLabelText('Filter category'), 'founder_profile')
    await userEvent.selectOptions(screen.getByLabelText('Filter visibility'), 'private')
    await userEvent.selectOptions(screen.getByLabelText('Filter status'), 'excluded')
    await waitFor(() => expect(memoryClient.list).toHaveBeenLastCalledWith('w1', { memory_type: 'founder_profile', scope: 'private', status: 'excluded', limit: 50, offset: 0 }, expect.any(AbortSignal)))
  })

  it('performs clearly labeled lexical search with metadata and returns to unfiltered-status listing', async () => {
    vi.mocked(memoryClient.search).mockResolvedValueOnce({ items: [{ memory: memoryFixture({ summary: 'Lexical match' }), score: 3 }], method: 'lexical' })
    renderPage()
    await screen.findByRole('button', { name: 'Inspect memory Target market' })
    await userEvent.selectOptions(screen.getByLabelText('Filter category'), 'business_knowledge')
    await userEvent.selectOptions(screen.getByLabelText('Filter visibility'), 'organization')
    await userEvent.selectOptions(screen.getByLabelText('Filter status'), 'excluded')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Refresh memories' })).toBeEnabled())
    await userEvent.type(screen.getByLabelText('Search text'), 'target market')
    await userEvent.selectOptions(screen.getByLabelText('Search source'), 'conversation')
    await userEvent.selectOptions(screen.getByLabelText('Maximum search results'), '10')
    const since = localDateTime(new Date(Date.now() - 86400000).toISOString())
    fireEvent.change(screen.getByLabelText('Search updated since (optional)'), { target: { value: since } })
    await userEvent.click(screen.getByRole('button', { name: 'Search memories' }))
    await screen.findByRole('heading', { name: 'Lexical search results' })
    expect(memoryClient.search).toHaveBeenCalledWith({ workspace_id: 'w1', query: 'target market', memory_type: 'business_knowledge', scope: 'organization', source_type: 'conversation', updated_since: localDateTimeToIso(since), limit: 10 }, expect.any(AbortSignal))
    expect(screen.getByLabelText('Filter status')).toBeDisabled()
    expect(await screen.findByText('1 lexical matches, at most 10.')).toBeInTheDocument()
    expect(screen.getByText(/Text search is lexical, not semantic/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Back to listing' }))
    await waitFor(() => expect(memoryClient.list).toHaveBeenLastCalledWith('w1', { memory_type: 'business_knowledge', scope: 'organization', limit: 50, offset: 0 }, expect.any(AbortSignal)))
    expect(screen.getByLabelText('Filter status')).toHaveValue('')
  })

  it('inspects provenance/version history and explains bounded historical results', async () => {
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memoryFixture({ source_type: 'conversation', source_reference: 'message-1', versions_total: 101, versions: [
      { version_number: 2, content_snapshot: 'Corrected target', change_type: 'corrected', change_reason: 'Correct customer segment', changed_by: 'u1', created_at: '2026-11-07T10:00:00Z' },
      { version_number: 1, content_snapshot: 'Original target', change_type: 'created', change_reason: null, changed_by: 'u1', created_at: '2026-11-07T09:00:00Z' },
    ] }))
    renderPage()
    const detail = await inspectFirst()
    expect(within(detail).getByText('Conversation message')).toBeInTheDocument()
    expect(within(detail).getByText('message-1')).toBeInTheDocument()
    await userEvent.click(within(detail).getByText('Version history (101)'))
    expect(within(detail).getByText('Original target')).toBeVisible()
    expect(within(detail).getByText('Reason: Correct customer segment')).toBeVisible()
    expect(within(detail).getByText(/Showing the latest 2 of 101 versions/)).toBeVisible()
  })

  it('uses can_edit to keep another creator shared memory read-only', async () => {
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memoryFixture({ scope: 'organization', owner_user_id: null, created_by: 'u2', can_edit: false }))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Inspect memory Target market' }))
    expect(await screen.findByText(/This memory is read-only for you/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Correct memory' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Delete memory' })).not.toBeInTheDocument()
  })

  it('does not offer reactivation or correction for superseded records', async () => {
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memoryFixture({ status: 'superseded', is_current: false }))
    renderPage()
    await inspectFirst()
    expect(screen.getByText('Superseded memories cannot be reactivated.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Restore to active' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Correct memory' })).not.toBeInTheDocument()
    expect(screen.getByText(/Not current\. Excluded/)).toBeInTheDocument()
  })

  it('creates through review, then selects the server-confirmed record', async () => {
    renderPage()
    await userEvent.click(screen.getByRole('button', { name: 'Create memory' }))
    await userEvent.type(screen.getByLabelText('Content'), 'My reviewed fact')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    expect(memoryClient.create).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    expect(await screen.findByText('Memory saved after your explicit confirmation.')).toBeInTheDocument()
    expect(memoryClient.get).toHaveBeenCalledWith('created-memory', 'w1', expect.any(AbortSignal))
  })

  it('corrects with version/reason and requires an explicit refresh after 409', async () => {
    vi.mocked(memoryClient.update).mockRejectedValueOnce(new ApiRequestError(409, 'Stale version'))
    renderPage()
    await inspectFirst()
    await userEvent.click(screen.getByRole('button', { name: 'Correct memory' }))
    await userEvent.clear(screen.getByLabelText('Content'))
    await userEvent.type(screen.getByLabelText('Content'), 'Mid-market customers')
    await userEvent.type(screen.getByLabelText('Reason for change'), 'Correct outdated segment')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm correction' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('review the latest version')
    expect(memoryClient.update).toHaveBeenCalledWith('memory-1', 'w1', { expected_version: 1, content: 'Mid-market customers', change_reason: 'Correct outdated segment' }, expect.any(AbortSignal))
    expect(memoryClient.get).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('button', { name: 'Confirm correction' })).toBeDisabled()
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memoryFixture({ version_number: 2 }))
    await userEvent.click(screen.getByRole('button', { name: 'Refresh memory and discard this draft' }))
    await screen.findByRole('button', { name: 'Correct memory' })
    expect(memoryClient.get).toHaveBeenCalledTimes(2)
    expect(screen.queryByLabelText('Content')).not.toBeInTheDocument()
  })

  it('excludes and restores using the current version without changing scope or category', async () => {
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memoryFixture())
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memoryFixture({ status: 'excluded', is_current: false, version_number: 2 }))
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memoryFixture({ version_number: 3 }))
    vi.mocked(memoryClient.update).mockResolvedValueOnce(memoryFixture({ status: 'excluded', is_current: false, version_number: 2 }))
    vi.mocked(memoryClient.update).mockResolvedValueOnce(memoryFixture({ version_number: 3 }))
    renderPage()
    await inspectFirst()
    await userEvent.click(screen.getByRole('button', { name: 'Exclude from retrieval' }))
    expect(await screen.findByText('Memory excluded from retrieval. Its history is preserved.')).toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: 'Restore to active' }))
    await screen.findByText(/Memory restored to active/)
    expect(memoryClient.update).toHaveBeenNthCalledWith(1, 'memory-1', 'w1', { expected_version: 1, status: 'excluded' }, expect.any(AbortSignal))
    expect(memoryClient.update).toHaveBeenNthCalledWith(2, 'memory-1', 'w1', { expected_version: 2, status: 'active' }, expect.any(AbortSignal))
  })

  it('requires a newly chosen expiry before restoring recent operations', async () => {
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memoryFixture({ memory_type: 'recent_operations', status: 'excluded', is_current: false, version_number: 4 }))
    renderPage()
    await inspectFirst()
    const expiry = screen.getByLabelText('Expiry for restored recent memory')
    expect(expiry).toHaveValue('')
    fireEvent.submit(screen.getByRole('form', { name: 'Restore recent memory' }))
    expect(await screen.findAllByRole('alert')).toHaveLength(1)
    expect(memoryClient.update).not.toHaveBeenCalled()
    const chosen = localDateTime(new Date(Date.now() + 2 * 86400000).toISOString())
    fireEvent.change(expiry, { target: { value: chosen } })
    await userEvent.click(screen.getByRole('button', { name: 'Restore to active' }))
    expect(memoryClient.update).toHaveBeenCalledWith('memory-1', 'w1', { expected_version: 4, status: 'active', valid_until: localDateTimeToIso(chosen) }, expect.any(AbortSignal))
  })

  it('supersedes into a new selected record without removing the historical record from listing', async () => {
    renderPage()
    await inspectFirst()
    await userEvent.click(screen.getByRole('button', { name: 'Supersede memory' }))
    await userEvent.clear(screen.getByLabelText('Content'))
    await userEvent.type(screen.getByLabelText('Content'), 'New target market')
    await userEvent.type(screen.getByLabelText('Reason for change'), 'Strategy changed')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm supersession' }))
    await screen.findByText(/Memory superseded\. The replacement is selected/)
    expect(memoryClient.get).toHaveBeenLastCalledWith('replacement-memory', 'w1', expect.any(AbortSignal))
    expect(await screen.findByRole('button', { name: 'Inspect memory Target market' })).toBeInTheDocument()
  })

  it('requires visible deletion confirmation, handles failure, and reports hard deletion only after success', async () => {
    vi.mocked(memoryClient.delete).mockRejectedValueOnce(new ApiRequestError(503, 'Delete unavailable'))
    renderPage()
    await inspectFirst()
    await userEvent.click(screen.getByRole('button', { name: 'Delete memory' }))
    const confirm = screen.getByRole('region', { name: 'Confirm memory deletion' })
    expect(confirm).toHaveTextContent('all its versions')
    expect(confirm).toHaveTextContent('Conversation histories will not be deleted')
    expect(within(confirm).getByRole('button', { name: 'Permanently delete memory' })).toBeDisabled()
    expect(memoryClient.delete).not.toHaveBeenCalled()
    await userEvent.click(within(confirm).getByRole('button', { name: 'Cancel deletion' }))
    expect(memoryClient.delete).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Delete memory' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /deletes this memory and all its versions/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Permanently delete memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Delete unavailable')
    expect(screen.getByRole('region', { name: 'Confirm memory deletion' })).toBeInTheDocument()
    expect(screen.queryByText(/permanently deleted/)).not.toBeInTheDocument()
    vi.mocked(memoryClient.list).mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    await userEvent.click(screen.getByRole('button', { name: 'Permanently delete memory' }))
    await screen.findByText(/Memory and all its versions permanently deleted/)
    expect(memoryClient.delete).toHaveBeenLastCalledWith('memory-1', 'w1', 1, expect.any(AbortSignal))
    expect(screen.queryByRole('region', { name: 'Memory details' })).not.toBeInTheDocument()
  })

  it('preserves owned cleanup in archived workspaces without enabling new writes', async () => {
    renderPage(memoryOrgState({ currentWorkspace: { ...memoryWorkspace, status: 'archived' } }))
    await inspectFirst()
    expect(screen.getByRole('button', { name: 'Create memory' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Correct memory' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Supersede memory' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Exclude from retrieval' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Delete memory' })).toBeEnabled()
    expect(screen.getByText(/This workspace is archived/)).toBeInTheDocument()
  })

  it('clears another record deletion success and waits for the next authoritative result', async () => {
    const first = memoryFixture()
    const second = memoryFixture({ id: 'memory-2', summary: 'Second record' })
    vi.mocked(memoryClient.list).mockResolvedValue({ items: [first, second], total: 2, limit: 50, offset: 0 })
    vi.mocked(memoryClient.get).mockImplementation(async (id) => id === second.id ? second : first)
    renderPage()
    await inspectFirst()
    vi.mocked(memoryClient.list).mockResolvedValue({ items: [second], total: 1, limit: 50, offset: 0 })
    await userEvent.click(screen.getByRole('button', { name: 'Delete memory' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /deletes this memory and all its versions/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Permanently delete memory' }))
    await screen.findByText(/Memory and all its versions permanently deleted/)
    await userEvent.click(await screen.findByRole('button', { name: 'Inspect memory Second record' }))
    expect(screen.queryByText(/Memory and all its versions permanently deleted/)).not.toBeInTheDocument()
    const pending = deferred<void>()
    vi.mocked(memoryClient.delete).mockReturnValueOnce(pending.promise)
    await userEvent.click(await screen.findByRole('button', { name: 'Delete memory' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /deletes this memory and all its versions/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Permanently delete memory' }))
    expect(screen.queryByText(/Memory and all its versions permanently deleted/)).not.toBeInTheDocument()
    expect(memoryClient.delete).toHaveBeenLastCalledWith(second.id, 'w1', 1, expect.any(AbortSignal))
    vi.mocked(memoryClient.list).mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })
    await act(async () => pending.resolve(undefined))
    await screen.findByText(/Memory and all its versions permanently deleted/)
  })

  it('blocks further mutations after stale deletion until the user refreshes the record', async () => {
    vi.mocked(memoryClient.delete).mockRejectedValueOnce(new ApiRequestError(409, 'Stale version'))
    renderPage()
    await inspectFirst()
    await userEvent.click(screen.getByRole('button', { name: 'Delete memory' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /deletes this memory and all its versions/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Permanently delete memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Refresh this memory')
    expect(screen.getByRole('button', { name: 'Permanently delete memory' })).toBeDisabled()
    expect(memoryClient.delete).toHaveBeenCalledTimes(1)
    await userEvent.click(screen.getByRole('button', { name: 'Refresh memory' }))
    await screen.findByRole('button', { name: 'Delete memory' })
    expect(screen.queryByRole('region', { name: 'Confirm memory deletion' })).not.toBeInTheDocument()
  })

  it('clears context state, aborts old workspace lists, and ignores stale results', async () => {
    const pending = deferred<MemoryListResult>()
    vi.mocked(memoryClient.list).mockReturnValueOnce(pending.promise)
    vi.mocked(memoryClient.list).mockResolvedValueOnce({ items: [memoryFixture({ summary: 'New workspace fact' })], total: 1, limit: 50, offset: 0 })
    const org = memoryOrgState()
    const { changeContext } = renderPage(org)
    const signal = vi.mocked(memoryClient.list).mock.calls[0][2]!
    expect(screen.queryByLabelText('Memory workspace')).not.toBeInTheDocument()
    changeContext(memoryOrgState({ currentWorkspace: secondWorkspace, currentWorkspaceId: 'w2' }))
    expect(signal.aborted).toBe(true)
    await screen.findByRole('button', { name: 'Inspect memory New workspace fact' })
    await act(async () => pending.resolve({ items: [memoryFixture({ summary: 'Old private secret' })], total: 1, limit: 50, offset: 0 }))
    expect(screen.queryByText('Old private secret')).not.toBeInTheDocument()
    expect(memoryClient.list).toHaveBeenLastCalledWith('w2', { limit: 50, offset: 0 }, expect.any(AbortSignal))
  })

  it('aborts stale detail loads when the current user changes', async () => {
    const pending = deferred<MemoryDetail>()
    vi.mocked(memoryClient.get).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Inspect memory Target market' }))
    await screen.findByText('Loading memory details...')
    const signal = vi.mocked(memoryClient.get).mock.calls[0][2]!
    vi.mocked(memoryClient.list).mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    changeContext(memoryOrgState(), memoryAuthState({ user: { id: 'u2', email: 'other@example.test', display_name: 'Other' } }))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByRole('region', { name: 'Memory details' })).not.toBeInTheDocument()
    await act(async () => pending.resolve(memoryFixture({ content: 'First user private detail' })))
    expect(screen.queryByText('First user private detail')).not.toBeInTheDocument()
  })

  it('clears search drafts and aborts stale search results on workspace changes', async () => {
    const pending = deferred<MemorySearchResult>()
    vi.mocked(memoryClient.search).mockReturnValueOnce(pending.promise)
    const org = memoryOrgState({ workspaces: [memoryWorkspace, secondWorkspace] })
    const { changeContext } = renderPage(org)
    await screen.findByRole('button', { name: 'Inspect memory Target market' })
    await userEvent.type(screen.getByLabelText('Search text'), 'private query')
    await userEvent.click(screen.getByRole('button', { name: 'Search memories' }))
    const signal = vi.mocked(memoryClient.search).mock.calls[0][1]!
    changeContext({ ...org, currentWorkspace: secondWorkspace, currentWorkspaceId: 'w2' })
    expect(signal.aborted).toBe(true)
    expect(screen.getByLabelText('Search text')).toHaveValue('')
    await act(async () => pending.resolve({ items: [{ memory: memoryFixture({ summary: 'Old search secret' }), score: 5 }], method: 'lexical' }))
    expect(screen.queryByText('Old search secret')).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Lexical search results' })).not.toBeInTheDocument()
  })

  it('aborts reviewed creation and never displays stale success after a workspace switch', async () => {
    const pending = deferred<MemoryDetail>()
    vi.mocked(memoryClient.create).mockReturnValueOnce(pending.promise)
    const org = memoryOrgState({ workspaces: [memoryWorkspace, secondWorkspace] })
    const { changeContext } = renderPage(org)
    await userEvent.click(screen.getByRole('button', { name: 'Create memory' }))
    await userEvent.type(screen.getByLabelText('Content'), 'Old private draft')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    const signal = vi.mocked(memoryClient.create).mock.calls[0][1]!
    changeContext({ ...org, currentWorkspace: secondWorkspace, currentWorkspaceId: 'w2' })
    expect(signal.aborted).toBe(true)
    expect(screen.queryByRole('region', { name: 'Review memory' })).not.toBeInTheDocument()
    await act(async () => pending.resolve(memoryFixture({ content: 'Old private draft' })))
    expect(screen.queryByText(/Memory saved after your explicit confirmation/)).not.toBeInTheDocument()
    expect(screen.queryByText('Old private draft')).not.toBeInTheDocument()
    expect(localStorage.length).toBe(0)
  })

  it('allows Admin org-only memory inspection and creation without any employee workspace', async () => {
    const memory = memoryFixture({ scope: 'admin_private', owner_user_id: 'admin-user', created_by: 'admin-user' })
    vi.mocked(memoryClient.list).mockResolvedValueOnce({ items: [memory], total: 1, limit: 50, offset: 0 })
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memory)
    const org = memoryOrgState({ currentWorkspace: null, currentWorkspaceId: null, workspaces: [], access: { organization_id: 'o1', role: 'admin', environment: 'admin', workspace_id: null, can_create_workspaces: true } })
    renderPage(org, memoryAuthState({ user: { id: 'admin-user', email: 'admin@example.test', display_name: 'Admin' } }))
    await inspectFirst()
    expect(memoryClient.list).toHaveBeenCalledWith({ organization_id: 'o1' }, { limit: 50, offset: 0 }, expect.any(AbortSignal))
    expect(memoryClient.get).toHaveBeenCalledWith('memory-1', { organization_id: 'o1' }, expect.any(AbortSignal))
    expect(screen.getByLabelText('Admin memory context')).toHaveValue('')
    await userEvent.click(screen.getByRole('button', { name: 'Create memory' }))
    expect(screen.getByLabelText('Visibility')).toHaveValue('admin_private')
  })

  it('requires explicit Admin org+workspace context to manage workspace-shared records', async () => {
    const memory = memoryFixture({ scope: 'workspace', workspace_id: 'w1', owner_user_id: null, created_by: 'employee-user', can_edit: true })
    vi.mocked(memoryClient.list).mockResolvedValueOnce({ items: [memory], total: 1, limit: 50, offset: 0 })
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memory)
    renderPage(memoryOrgState({ currentWorkspace: null, currentWorkspaceId: null, managedWorkspaceId: 'w1', workspaces: [memoryWorkspace], access: { organization_id: 'o1', role: 'admin', environment: 'admin', workspace_id: null, can_create_workspaces: true } }), memoryAuthState({ user: { id: 'admin-user', email: 'admin@example.test', display_name: 'Admin' } }))
    await inspectFirst()
    expect(memoryClient.list).toHaveBeenCalledWith({ organization_id: 'o1', workspace_id: 'w1' }, { limit: 50, offset: 0 }, expect.any(AbortSignal))
    expect(screen.getByRole('button', { name: 'Correct memory' })).toBeEnabled()
  })

  it('drops a reviewed memory draft when a refreshed authoritative record has a new version', async () => {
    renderPage()
    await inspectFirst()
    await userEvent.click(screen.getByRole('button', { name: 'Correct memory' }))
    await userEvent.clear(screen.getByLabelText('Content'))
    await userEvent.type(screen.getByLabelText('Content'), 'Stale reviewed value')
    await userEvent.type(screen.getByLabelText('Reason for change'), 'Review before server update')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    vi.mocked(memoryClient.get).mockResolvedValueOnce(memoryFixture({ version_number: 2 }))
    await userEvent.click(screen.getByRole('button', { name: 'Refresh memories' }))
    await screen.findByRole('button', { name: 'Correct memory' })
    expect(screen.queryByRole('region', { name: 'Review memory' })).not.toBeInTheDocument()
    expect(memoryClient.update).not.toHaveBeenCalled()
  })
})
