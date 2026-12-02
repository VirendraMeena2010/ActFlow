import type { AuthState } from '../state/authContext'
import type { OrgState } from '../state/orgContext'
import type { MemoryDetail } from '../types/memory'
import type { Organization, Workspace } from '../types/api'

export const memoryOrganization: Organization = { id: 'o1', name: 'One', slug: 'one', status: 'active', timezone: 'UTC' }
export const memoryWorkspace: Workspace = { id: 'w1', organization_id: 'o1', name: 'Planning', workspace_type: 'general', status: 'active', timezone: 'UTC', created_by: 'u1' }

export function memoryFixture(overrides: Partial<MemoryDetail> = {}): MemoryDetail {
  return {
    id: 'memory-1', organization_id: 'o1', workspace_id: null, owner_user_id: 'u1', created_by: 'u1',
    scope: 'private', memory_type: 'business_knowledge', content: 'Our target market is small agencies.', summary: 'Target market',
    fact_key: 'business.target-market', source_type: 'user_input', source_reference: null, status: 'active', valid_until: null,
    created_at: '2026-11-07T09:00:00Z', updated_at: '2026-11-07T09:00:00Z', version_number: 1, supersedes_id: null,
    can_edit: true, is_current: true, versions_total: 1,
    versions: [{ version_number: 1, content_snapshot: 'Our target market is small agencies.', change_type: 'created', change_reason: null, changed_by: 'u1', created_at: '2026-11-07T09:00:00Z' }],
    ...overrides,
  }
}

export function memoryAuthState(overrides: Partial<AuthState> = {}): AuthState {
  return { user: { id: 'u1', email: 'user@example.test', display_name: 'User', must_change_password: false }, sessionId: 'test-session', loading: false, error: null, retryRestore: () => {}, login: async () => {}, register: async () => {}, logout: () => {}, changePassword: async () => {}, ...overrides }
}

export function memoryOrgState(overrides: Partial<OrgState> = {}): OrgState {
  const organization = overrides.currentOrg === undefined ? memoryOrganization : overrides.currentOrg
  const workspace = overrides.currentWorkspace === undefined ? memoryWorkspace : overrides.currentWorkspace
  const access = overrides.access === undefined ? { organization_id: organization?.id ?? 'o1', role: 'member' as const, environment: 'employee' as const, workspace_id: workspace?.id ?? null, can_create_workspaces: false } : overrides.access
  return {
    organizations: [memoryOrganization], currentOrg: memoryOrganization, currentOrgId: 'o1', members: [], invitations: [],
    workspaces: workspace ? [workspace] : [], currentWorkspace: workspace, currentWorkspaceId: workspace?.id ?? null,
    access, accessLoading: false, managedWorkspaceId: null,
    workspaceMembers: workspace ? [{ id: 'wm1', organization_id: organization?.id ?? 'o1', workspace_id: workspace.id, user_id: 'u1', role: 'member', status: 'active', assigned_at: '2026-11-07T00:00:00Z', assigned_by: 'admin-user' }] : [], workspaceMembersLoading: false,
    loading: false, orgsLoading: false, membersLoading: false, invitationsLoading: false, workspacesLoading: false, error: null,
    refreshOrganizations: async () => {}, refreshAccess: async () => {}, selectOrganization: () => {}, selectManagedWorkspace: () => {},
    createOrganization: async () => memoryOrganization, updateOrganization: async () => memoryOrganization,
    deleteOrganization: async () => {}, loadMembers: async () => {}, addMember: async () => {}, updateMember: async () => {}, removeMember: async () => {},
    transferAdmin: async () => {}, loadInvitations: async () => {}, createInvitation: async () => { throw new Error('Not used by memory tests') },
    acceptInvitation: async () => { throw new Error('Not used by memory tests') },
    cancelInvitation: async () => {}, loadWorkspaces: async () => {}, createWorkspace: async () => memoryWorkspace,
    updateWorkspace: async () => memoryWorkspace,
    ...overrides,
  }
}

export function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((resolvePromise, rejectPromise) => { resolve = resolvePromise; reject = rejectPromise })
  return { promise, resolve, reject }
}
