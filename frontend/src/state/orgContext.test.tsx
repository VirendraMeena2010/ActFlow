import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { orgClient } from '../services/orgClient'
import { ApiRequestError } from '../services/api'
import { AuthContext } from './authContext'
import { OrgProvider } from './orgProvider'
import { useOrg, type OrgState } from './orgContext'
import { deferred, memoryAuthState, memoryOrganization, memoryWorkspace } from '../test/memoryFixtures'
import type { Membership, Organization, OrganizationAccess, Workspace } from '../types/api'

vi.mock('../services/orgClient', () => ({ orgClient: {
  listOrgs: vi.fn(), access: vi.fn(), listMembers: vi.fn(), listInvitations: vi.fn(), listWorkspaces: vi.fn(), listWorkspaceMembers: vi.fn(),
  createOrg: vi.fn(), updateOrg: vi.fn(), deleteOrg: vi.fn(), createWorkspace: vi.fn(), updateWorkspace: vi.fn(), transferAdmin: vi.fn(),
  assignWorkspace: vi.fn(), reassignWorkspace: vi.fn(), removeWorkspaceMember: vi.fn(),
} }))

const secondOrg = { ...memoryOrganization, id: 'o2', name: 'Second organization' }
const secondWorkspace = { ...memoryWorkspace, id: 'w2', organization_id: 'o2', name: 'Second assignment' }
const employeeAccess = (orgId = 'o1', wsId: string | null = 'w1'): OrganizationAccess => ({ organization_id: orgId, role: 'member', environment: 'employee', workspace_id: wsId, can_create_workspaces: false })
const adminAccess = (orgId = 'o1'): OrganizationAccess => ({ organization_id: orgId, role: 'admin', environment: 'admin', workspace_id: null, can_create_workspaces: true })
let observed: OrgState

function Consumer() {
  observed = useOrg()
  return <><p data-testid="org">{observed.currentOrgId ?? 'none'}</p><p data-testid="workspace">{observed.currentWorkspaceId ?? 'none'}</p><p data-testid="environment">{observed.access?.environment ?? 'none'}</p><p data-testid="managed">{observed.managedWorkspaceId ?? 'none'}</p><button onClick={() => observed.selectOrganization('o2')}>Switch organization</button><button onClick={() => observed.selectManagedWorkspace('w1')}>Manage metadata</button><button onClick={() => void observed.createWorkspace('o1', { workspace_type: 'general', name: 'Created without assignment' })}>Create workspace</button><button onClick={() => void observed.refreshAccess()}>Retry access</button>{observed.error ? <p role="alert">{observed.error}</p> : null}</>
}

function renderContext(auth = memoryAuthState()) {
  function tree(state = auth) { return <AuthContext.Provider value={state}><OrgProvider><Consumer /></OrgProvider></AuthContext.Provider> }
  const view = render(tree())
  return { ...view, changeIdentity: (state: ReturnType<typeof memoryAuthState>) => view.rerender(tree(state)) }
}

describe('Server-authorized organization context', () => {
  beforeEach(() => {
    vi.resetAllMocks(); localStorage.clear()
    vi.mocked(orgClient.listOrgs).mockResolvedValue([memoryOrganization, secondOrg])
    vi.mocked(orgClient.access).mockImplementation(async (id) => employeeAccess(id, id === 'o1' ? 'w1' : 'w2'))
    vi.mocked(orgClient.listWorkspaces).mockImplementation(async (id) => [id === 'o1' ? memoryWorkspace : secondWorkspace])
    vi.mocked(orgClient.listWorkspaceMembers).mockResolvedValue([])
    vi.mocked(orgClient.listMembers).mockResolvedValue([])
    vi.mocked(orgClient.listInvitations).mockResolvedValue([])
    vi.mocked(orgClient.createWorkspace).mockResolvedValue({ ...memoryWorkspace, id: 'new-workspace', name: 'Created without assignment' })
    vi.mocked(orgClient.updateWorkspace).mockResolvedValue(memoryWorkspace)
    vi.mocked(orgClient.deleteOrg).mockResolvedValue(undefined)
    vi.mocked(orgClient.transferAdmin).mockResolvedValue([])
  })

  it('uses the access assignment, rejects extra workspaces, and never loads the Admin org roster for employees', async () => {
    localStorage.setItem('actflow_selection_v1', JSON.stringify({ organizationId: 'o1', workspaceId: 'unassigned-old-selection' }))
    vi.mocked(orgClient.listWorkspaces).mockResolvedValue([memoryWorkspace, { ...memoryWorkspace, id: 'not-assigned' }, secondWorkspace])
    renderContext()
    await waitFor(() => expect(observed.access?.environment).toBe('employee'))
    expect(observed.currentWorkspaceId).toBe('w1')
    expect(observed.workspaces.map((ws) => ws.id)).toEqual(['w1'])
    expect(orgClient.listWorkspaceMembers).toHaveBeenCalledWith('o1', 'w1', expect.any(AbortSignal))
    expect(orgClient.listMembers).not.toHaveBeenCalled(); expect(orgClient.listInvitations).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Manage metadata' }))
    expect(observed.managedWorkspaceId).toBeNull()
  })

  it('does not automatically join or select any workspace for an unassigned employee', async () => {
    vi.mocked(orgClient.access).mockResolvedValue(employeeAccess('o1', null))
    vi.mocked(orgClient.listWorkspaces).mockResolvedValue([memoryWorkspace])
    renderContext()
    await waitFor(() => expect(observed.access?.environment).toBe('employee'))
    expect(observed.currentWorkspaceId).toBeNull(); expect(observed.workspaces).toEqual([])
    expect(orgClient.listWorkspaceMembers).not.toHaveBeenCalled(); expect(orgClient.assignWorkspace).not.toHaveBeenCalled()
  })

  it('gives Admin all metadata but no employee workspace, even with an old saved selection', async () => {
    localStorage.setItem('actflow_selection_v1', JSON.stringify({ organizationId: 'o1', workspaceId: 'w1' }))
    vi.mocked(orgClient.access).mockResolvedValue(adminAccess())
    renderContext(memoryAuthState({ user: { id: 'admin-user', email: 'admin@example.test', display_name: 'Admin' } }))
    await waitFor(() => expect(observed.access?.environment).toBe('admin'))
    expect(observed.currentWorkspace).toBeNull(); expect(observed.currentWorkspaceId).toBeNull()
    expect(observed.workspaces).toEqual([memoryWorkspace])
    await userEvent.click(screen.getByRole('button', { name: 'Manage metadata' }))
    expect(observed.managedWorkspaceId).toBe('w1'); expect(observed.currentWorkspaceId).toBeNull()
    expect(orgClient.listMembers).toHaveBeenCalledWith('o1', expect.any(AbortSignal))
    expect(orgClient.listWorkspaceMembers).not.toHaveBeenCalled()
  })

  it.each(['assigned', 'unassigned'] as const)('permission-granted creation never changes an %s employee assignment', async (kind) => {
    const access = { ...employeeAccess('o1', kind === 'assigned' ? 'w1' : null), can_create_workspaces: true }
    vi.mocked(orgClient.access).mockResolvedValue(access)
    vi.mocked(orgClient.listWorkspaces).mockResolvedValue(kind === 'assigned' ? [memoryWorkspace] : [])
    renderContext()
    await waitFor(() => expect(observed.access?.can_create_workspaces).toBe(true))
    await userEvent.click(screen.getByRole('button', { name: 'Create workspace' }))
    await waitFor(() => expect(orgClient.access).toHaveBeenCalledTimes(2))
    expect(observed.currentWorkspaceId).toBe(access.workspace_id); expect(observed.managedWorkspaceId).toBeNull()
    expect(orgClient.assignWorkspace).not.toHaveBeenCalled(); expect(orgClient.reassignWorkspace).not.toHaveBeenCalled()
    expect(orgClient.createWorkspace).toHaveBeenCalledWith('o1', { workspace_type: 'general', name: 'Created without assignment' })
  })

  it('clears old access and ignores delayed Admin roster results after an organization switch', async () => {
    const roster = deferred<Membership[]>()
    vi.mocked(orgClient.access).mockImplementation(async (id) => adminAccess(id))
    vi.mocked(orgClient.listMembers).mockImplementation((id) => id === 'o1' ? roster.promise : Promise.resolve([]))
    renderContext()
    await waitFor(() => expect(orgClient.listMembers).toHaveBeenCalledWith('o1', expect.any(AbortSignal)))
    await userEvent.click(screen.getByRole('button', { name: 'Switch organization' }))
    expect(observed.members).toEqual([]); expect(observed.currentWorkspaceId).toBeNull()
    await waitFor(() => expect(observed.access?.organization_id).toBe('o2'))
    await act(async () => roster.resolve([{ id: 'old-member', organization_id: 'o1', user_id: 'old-user', role: 'member', status: 'active', can_create_workspaces: false }]))
    expect(observed.members).toEqual([]); expect(observed.currentOrgId).toBe('o2')
  })

  it('ignores late workspace creation and org creation selection after an explicit org switch', async () => {
    const workspace = deferred<Workspace>()
    vi.mocked(orgClient.createWorkspace).mockReturnValueOnce(workspace.promise)
    const organization = deferred<Organization>()
    vi.mocked(orgClient.createOrg).mockReturnValueOnce(organization.promise)
    renderContext()
    await waitFor(() => expect(observed.currentWorkspaceId).toBe('w1'))
    let creation!: Promise<Organization>
    act(() => { creation = observed.createOrganization({ name: 'New', slug: 'new' }); void observed.createWorkspace('o1', { workspace_type: 'general' }) })
    await userEvent.click(screen.getByRole('button', { name: 'Switch organization' }))
    await waitFor(() => expect(observed.currentWorkspaceId).toBe('w2'))
    await act(async () => { workspace.resolve({ ...memoryWorkspace, id: 'new-workspace' }); organization.resolve({ ...memoryOrganization, id: 'new-org' }); await creation })
    expect(observed.currentOrgId).toBe('o2'); expect(observed.currentWorkspaceId).toBe('w2')
    expect(orgClient.listOrgs).toHaveBeenCalledTimes(1)
  })

  it('preserves org selection after a transient access failure and allows explicit retry', async () => {
    vi.mocked(orgClient.access).mockRejectedValueOnce(new ApiRequestError(503, 'Access temporarily unavailable'))
    renderContext()
    expect(await screen.findByRole('alert')).toHaveTextContent('Access temporarily unavailable')
    expect(observed.currentOrgId).toBe('o1'); expect(observed.currentWorkspaceId).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Retry access' }))
    await waitFor(() => expect(observed.currentWorkspaceId).toBe('w1'))
    expect(orgClient.access).toHaveBeenCalledTimes(2)
  })

  it('rejects inconsistent Admin employee-assignment responses instead of entering employee content', async () => {
    vi.mocked(orgClient.access).mockResolvedValue({ ...adminAccess(), workspace_id: 'w1' })
    renderContext()
    expect(await screen.findByRole('alert')).toHaveTextContent('inconsistent')
    expect(observed.access).toBeNull(); expect(observed.currentWorkspaceId).toBeNull()
    expect(orgClient.listWorkspaces).not.toHaveBeenCalled()
  })

  it('does not restore the old account org list after logout or identity switch', async () => {
    const organizations = deferred<Organization[]>()
    vi.mocked(orgClient.listOrgs).mockReturnValueOnce(organizations.promise)
    const { changeIdentity } = renderContext()
    changeIdentity(memoryAuthState({ user: null, sessionId: null }))
    await act(async () => organizations.resolve([memoryOrganization]))
    expect(observed.organizations).toEqual([]); expect(observed.access).toBeNull()
    expect(localStorage.getItem('actflow_selection_v1')).toBeNull()
  })
})
