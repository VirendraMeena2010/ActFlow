import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { orgClient } from '../services/orgClient'
import { AuthContext } from '../state/authContext'
import { OrgContext } from '../state/orgContext'
import { deferred, memoryAuthState, memoryOrgState, memoryWorkspace } from '../test/memoryFixtures'
import type { Membership, WorkspaceMembership } from '../types/api'
import { OrganizationsPage } from './OrganizationsPage'

vi.mock('../services/orgClient', () => ({ orgClient: { getAdminWorkspace: vi.fn(), userWorkspaceMemberships: vi.fn(), assignWorkspace: vi.fn(), reassignWorkspace: vi.fn(), removeWorkspaceMember: vi.fn() } }))
const employee: Membership = { id: 'm2', organization_id: 'o1', user_id: 'employee-user', role: 'member', status: 'active', can_create_workspaces: false, position: null }
const admin: Membership = { id: 'm1', organization_id: 'o1', user_id: 'admin-user', role: 'admin', status: 'active', can_create_workspaces: true, position: null }
const assignment: WorkspaceMembership = { id: 'wm1', organization_id: 'o1', workspace_id: 'w1', user_id: employee.user_id, role: 'member', status: 'active', assigned_at: '2026-11-07T00:00:00Z', assigned_by: admin.user_id }
const adminAuth = memoryAuthState({ user: { id: admin.user_id, email: 'admin@example.test', display_name: 'Admin' } })

function adminState(overrides: Parameters<typeof memoryOrgState>[0] = {}) {
  return memoryOrgState({ currentWorkspace: null, currentWorkspaceId: null, access: { organization_id: 'o1', role: 'admin', environment: 'admin', workspace_id: null, can_create_workspaces: true }, workspaces: [memoryWorkspace, { ...memoryWorkspace, id: 'w2', name: 'Operations' }], members: [admin, employee], ...overrides })
}
function renderPage(org = adminState(), initialEntry = '/admin') {
  const tree = (state = org) => <MemoryRouter initialEntries={[initialEntry]}><AuthContext.Provider value={adminAuth}><OrgContext.Provider value={state}><OrganizationsPage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
  const view = render(tree())
  return { ...view, changeContext: (state: ReturnType<typeof adminState>) => view.rerender(tree(state)) }
}

describe('Admin Portal', () => {
  beforeEach(() => { vi.resetAllMocks(); vi.spyOn(window, 'confirm').mockReturnValue(true); vi.mocked(orgClient.getAdminWorkspace).mockResolvedValue(memoryWorkspace); vi.mocked(orgClient.userWorkspaceMemberships).mockResolvedValue([]) })

  it('uses Admin-only management, with no employee conversations or role conversion control', () => {
    renderPage()
    expect(screen.getByText('Admins have no workspace assignment and do not access employee conversations or work.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Memory' })).toHaveAttribute('href', '/admin/memory')
    expect(screen.queryByRole('option', { name: 'Owner' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'General Assistant' })).not.toBeInTheDocument()
    expect(screen.queryByText('Conversations')).not.toBeInTheDocument()
  })

  it('grants creation permission and deactivates employees through exact PATCH fields, never role conversion', async () => {
    const updateMember = vi.fn().mockResolvedValue(undefined)
    renderPage(adminState({ updateMember }), '/admin/employees')
    const row = screen.getByTestId('member-employee-user')
    await userEvent.click(within(row).getByRole('button', { name: 'Grant workspace creation' }))
    expect(updateMember).toHaveBeenCalledWith('o1', 'employee-user', { can_create_workspaces: true })
    await userEvent.click(within(row).getByRole('button', { name: 'Deactivate employee' }))
    expect(updateMember).toHaveBeenLastCalledWith('o1', 'employee-user', { status: 'inactive' })
  })

  it('reactivates without assignment and removes only after explicit confirmation', async () => {
    const updateMember = vi.fn().mockResolvedValue(undefined)
    const removeMember = vi.fn().mockResolvedValue(undefined)
    const { changeContext } = renderPage(adminState({ updateMember, members: [admin, { ...employee, status: 'inactive' }] }), '/admin/employees')
    await userEvent.click(screen.getByRole('button', { name: 'Reactivate employee' }))
    expect(updateMember).toHaveBeenCalledWith('o1', employee.user_id, { status: 'active' })
    expect(orgClient.assignWorkspace).not.toHaveBeenCalled()
    changeContext(adminState({ removeMember }))
    vi.mocked(window.confirm).mockReturnValueOnce(false)
    await userEvent.click(screen.getByRole('button', { name: 'Remove employee' }))
    expect(removeMember).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Remove employee' }))
    expect(removeMember).toHaveBeenCalledWith('o1', employee.user_id)
  })

  it('requires explicit workspace target and assigns, reassigns, and removes through separate APIs', async () => {
    let assignments: WorkspaceMembership[] = []
    vi.mocked(orgClient.userWorkspaceMemberships).mockImplementation(async () => assignments)
    vi.mocked(orgClient.assignWorkspace).mockImplementation(async () => { assignments = [assignment]; return assignment })
    vi.mocked(orgClient.reassignWorkspace).mockImplementation(async () => { assignments = [{ ...assignment, workspace_id: 'w2' }]; return assignments[0] })
    vi.mocked(orgClient.removeWorkspaceMember).mockImplementation(async () => { assignments = []; return { ...assignment, status: 'removed' } })
    renderPage(adminState(), '/admin/employees')
    await userEvent.selectOptions(screen.getByLabelText('Employee to assign'), employee.user_id)
    await screen.findByLabelText('Assignment target workspace')
    expect(screen.getByLabelText('Assignment target workspace')).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Assign employee' })).toBeDisabled()
    await userEvent.selectOptions(screen.getByLabelText('Assignment target workspace'), 'w1')
    await userEvent.click(screen.getByRole('button', { name: 'Assign employee' }))
    await screen.findByRole('button', { name: 'Reassign employee' })
    expect(orgClient.assignWorkspace).toHaveBeenCalledWith('o1', 'w1', employee.user_id)
    expect(screen.getByLabelText('Assignment target workspace')).toHaveValue('')
    await userEvent.selectOptions(screen.getByLabelText('Assignment target workspace'), 'w2')
    await userEvent.click(screen.getByRole('button', { name: 'Reassign employee' }))
    await waitFor(() => expect(orgClient.userWorkspaceMemberships).toHaveBeenCalledTimes(3))
    expect(orgClient.reassignWorkspace).toHaveBeenCalledWith('o1', 'w2', employee.user_id)
    await userEvent.click(screen.getByRole('button', { name: 'Remove workspace assignment' }))
    await screen.findByRole('button', { name: 'Assign employee' })
    expect(orgClient.removeWorkspaceMember).toHaveBeenCalledWith('o1', 'w2', employee.user_id)
    expect(screen.getByText('Current assignment: None.')).toBeInTheDocument()
  })

  it('creates a workspace without automatically joining or selecting it', async () => {
    const createWorkspace = vi.fn().mockResolvedValue({ ...memoryWorkspace, id: 'new', name: 'Unassigned workspace' })
    const selectManagedWorkspace = vi.fn()
    renderPage(adminState({ createWorkspace, selectManagedWorkspace }), '/admin/workspaces')
    await userEvent.type(screen.getByLabelText('New workspace name'), 'Unassigned workspace')
    await userEvent.click(screen.getByRole('button', { name: 'Create workspace' }))
    await screen.findByText(/Creation does not assign you, select the workspace/)
    expect(createWorkspace).toHaveBeenCalledWith('o1', { workspace_type: 'general', name: 'Unassigned workspace', timezone: 'UTC' })
    expect(selectManagedWorkspace).not.toHaveBeenCalled(); expect(orgClient.assignWorkspace).not.toHaveBeenCalled()
  })

  it('uses Admin metadata endpoint, not employee workspace retrieval', async () => {
    renderPage(adminState({ managedWorkspaceId: 'w1' }), '/admin/workspaces')
    setTimeout(() => { screen.getByLabelText('Workspace settings') }, 0)
    await userEvent.selectOptions(screen.getByLabelText('Workspace settings'), 'w1')
    await screen.findByLabelText('New workspace display name')
    expect(orgClient.getAdminWorkspace).toHaveBeenCalledWith('o1', 'w1', expect.any(AbortSignal))
  })

  it('suppresses late assignment data after an organization switch', async () => {
    const pending = deferred<WorkspaceMembership[]>()
    vi.mocked(orgClient.userWorkspaceMemberships).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage(adminState(), '/admin/employees')
    await userEvent.selectOptions(screen.getByLabelText('Employee to assign'), employee.user_id)
    const signal = vi.mocked(orgClient.userWorkspaceMemberships).mock.calls[0][2]!
    changeContext(adminState({ currentOrg: { ...memoryOrgState().currentOrg!, id: 'o2', name: 'Other' }, currentOrgId: 'o2', access: { ...adminState().access!, organization_id: 'o2' }, members: [], workspaces: [] }))
    await act(async () => pending.resolve([assignment]))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByText('Current assignment: Planning.')).not.toBeInTheDocument()
  })
})
