import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { orgClient } from '../services/orgClient'
import { AuthContext } from '../state/authContext'
import { OrgContext } from '../state/orgContext'
import { deferred, memoryAuthState, memoryOrgState } from '../test/memoryFixtures'
import type { AuditPage as AuditResult } from '../types/api'
import { AuditPage } from './AuditPage'

vi.mock('../services/orgClient', () => ({ orgClient: { auditEvents: vi.fn() } }))
const page: AuditResult = { items: [{ id: 'event-1', organization_id: 'o1', actor_user_id: 'admin-user', event_type: 'workspace.membership.assigned', target_type: 'workspace_membership', target_id: 'assignment-1', details: { workspace_id: 'w1' }, created_at: '2026-11-10T00:00:00Z' }], total: 51, limit: 50, offset: 0 }
const state = () => memoryOrgState({ currentWorkspace: null, access: { organization_id: 'o1', role: 'admin', environment: 'admin', workspace_id: null, can_create_workspaces: true } })
function renderPage(org = state()) {
  const tree = (scope = org) => <AuthContext.Provider value={memoryAuthState({ user: { id: 'admin-user', email: 'admin@example.test', display_name: 'Admin' } })}><OrgContext.Provider value={scope}><AuditPage /></OrgContext.Provider></AuthContext.Provider>
  const view = render(tree())
  return { ...view, changeContext: (scope: ReturnType<typeof state>) => view.rerender(tree(scope)) }
}

describe('Backend audit visibility', () => {
  beforeEach(() => { vi.resetAllMocks(); vi.mocked(orgClient.auditEvents).mockResolvedValue(page) })
  it('loads real event metadata with bounded pagination, not inferred browser activity', async () => {
    renderPage()
    await screen.findByText('workspace.membership.assigned')
    expect(orgClient.auditEvents).toHaveBeenCalledWith('o1', 0, expect.any(AbortSignal))
    expect(screen.getByText('51 recorded events.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Next audit page' }))
    await waitFor(() => expect(orgClient.auditEvents).toHaveBeenLastCalledWith('o1', 50, expect.any(AbortSignal)))
  })
  it('never fetches audit data for an employee environment', () => { renderPage(memoryOrgState()); expect(orgClient.auditEvents).not.toHaveBeenCalled() })
  it('aborts old org audit retrieval and never displays its late events', async () => {
    const pending = deferred<AuditResult>()
    vi.mocked(orgClient.auditEvents).mockReturnValueOnce(pending.promise).mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    const { changeContext } = renderPage()
    const signal = vi.mocked(orgClient.auditEvents).mock.calls[0][2]!
    changeContext(stateWithOtherOrg())
    await act(async () => pending.resolve(page))
    expect(signal.aborted).toBe(true); expect(screen.queryByText('workspace.membership.assigned')).not.toBeInTheDocument()
  })
})
function stateWithOtherOrg() { return memoryOrgState({ ...state(), currentOrg: { ...state().currentOrg!, id: 'o2' }, currentOrgId: 'o2', access: { ...state().access!, organization_id: 'o2' } }) }
