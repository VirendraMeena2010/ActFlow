import { apiRequest } from './api'
import type {
  AddMemberInput,
  AuditPage,
  Employee,
  EmployeeCreateInput,
  Invitation,
  InvitationAcceptInput,
  InvitationCreateInput,
  Membership,
  Organization,
  OrganizationAccess,
  OrganizationCreateInput,
  OrganizationUpdateInput,
  UpdateMemberRoleInput,
  Workspace,
  WorkspaceMembership,
  WorkspaceCreateInput,
  WorkspaceUpdateInput,
} from '../types/api'

export type { ChangePasswordInput, Employee, Invitation, Membership, Organization, Workspace } from '../types/api'

export const orgClient = {
  listOrgs: (signal?: AbortSignal) => apiRequest<Organization[]>('/organizations', { signal }),
  access: (orgId: string, signal?: AbortSignal) => apiRequest<OrganizationAccess>(`/organizations/${orgId}/access`, { signal }),
  createOrg: (payload: OrganizationCreateInput) =>
    apiRequest<Organization>('/organizations', { method: 'POST', body: JSON.stringify(payload) }),
  getOrg: (id: string) => apiRequest<Organization>(`/organizations/${id}`),
  updateOrg: (id: string, payload: OrganizationUpdateInput) =>
    apiRequest<Organization>(`/organizations/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteOrg: (id: string) => apiRequest<void>(`/organizations/${id}`, { method: 'DELETE' }),
  listMembers: (id: string, signal?: AbortSignal) => apiRequest<Membership[]>(`/organizations/${id}/members`, { signal }),
  addMember: (id: string, payload: AddMemberInput) =>
    apiRequest<Membership>(`/organizations/${id}/members`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  createEmployee: (orgId: string, payload: EmployeeCreateInput) =>
    apiRequest<Employee>(`/organizations/${orgId}/employees`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateMemberRole: (orgId: string, userId: string, payload: UpdateMemberRoleInput) =>
    apiRequest<Membership>(`/organizations/${orgId}/members/${userId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  removeMember: (orgId: string, userId: string) =>
    apiRequest<Membership>(`/organizations/${orgId}/members/${userId}`, { method: 'DELETE' }),
  transferAdmin: (orgId: string, userId: string) =>
    apiRequest<Membership[]>(`/organizations/${orgId}/members/${userId}/transfer-admin`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),
  listInvitations: (orgId: string, signal?: AbortSignal) => apiRequest<Invitation[]>(`/organizations/${orgId}/invitations`, { signal }),
  createInvitation: (orgId: string, payload: InvitationCreateInput) =>
    apiRequest<Invitation>(`/organizations/${orgId}/invitations`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  cancelInvitation: (orgId: string, invitationId: string) =>
    apiRequest<Invitation>(`/organizations/${orgId}/invitations/${invitationId}`, { method: 'DELETE' }),
  acceptInvitation: (payload: InvitationAcceptInput) =>
    apiRequest<Invitation>('/invitations/accept', { method: 'POST', body: JSON.stringify(payload) }),
  listWorkspaces: (orgId: string, signal?: AbortSignal) => apiRequest<Workspace[]>(`/organizations/${orgId}/workspaces`, { signal }),
  createWorkspace: (orgId: string, payload: WorkspaceCreateInput) =>
    apiRequest<Workspace>(`/organizations/${orgId}/workspaces`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getWorkspace: (id: string) => apiRequest<Workspace>(`/workspaces/${id}`),
  getAdminWorkspace: (orgId: string, id: string, signal?: AbortSignal) => apiRequest<Workspace>(`/organizations/${orgId}/workspaces/${id}`, { signal }),
  updateWorkspace: (id: string, payload: WorkspaceUpdateInput) =>
    apiRequest<Workspace>(`/workspaces/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  listWorkspaceMembers: (orgId: string, wsId: string, signal?: AbortSignal) =>
    apiRequest<WorkspaceMembership[]>(`/organizations/${orgId}/workspaces/${wsId}/members`, { signal }),
  userWorkspaceMemberships: (orgId: string, userId: string, signal?: AbortSignal) =>
    apiRequest<WorkspaceMembership[]>(`/organizations/${orgId}/users/${userId}/workspace-memberships`, { signal }),
  assignWorkspace: (orgId: string, wsId: string, userId: string) =>
    apiRequest<WorkspaceMembership>(`/organizations/${orgId}/workspaces/${wsId}/members`, { method: 'POST', body: JSON.stringify({ user_id: userId, role: 'member' }) }),
  reassignWorkspace: (orgId: string, wsId: string, userId: string) =>
    apiRequest<WorkspaceMembership>(`/organizations/${orgId}/workspaces/${wsId}/members/${userId}`, { method: 'PATCH' }),
  removeWorkspaceMember: (orgId: string, wsId: string, userId: string) =>
    apiRequest<WorkspaceMembership>(`/organizations/${orgId}/workspaces/${wsId}/members/${userId}`, { method: 'DELETE' }),
  auditEvents: (orgId: string, offset = 0, signal?: AbortSignal) =>
    apiRequest<AuditPage>(`/organizations/${orgId}/audit-events?${new URLSearchParams({ limit: '50', offset: String(Math.max(0, offset)) })}`, { signal }),
}
