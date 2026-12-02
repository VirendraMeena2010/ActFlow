import { createContext, useContext } from 'react'
import type { Invitation, InvitationCreateInput, Membership, Organization, OrganizationAccess, OrganizationCreateInput, OrganizationUpdateInput, UpdateMemberRoleInput, Workspace, WorkspaceCreateInput, WorkspaceMembership, WorkspaceUpdateInput } from '../types/api'

export interface OrgState {
  organizations: Organization[]
  currentOrg: Organization | null
  currentOrgId: string | null
  access: OrganizationAccess | null
  accessLoading: boolean
  members: Membership[]
  invitations: Invitation[]
  workspaces: Workspace[]
  currentWorkspace: Workspace | null
  currentWorkspaceId: string | null
  managedWorkspaceId: string | null
  workspaceMembers: WorkspaceMembership[]
  workspaceMembersLoading: boolean
  loading: boolean
  orgsLoading: boolean
  membersLoading: boolean
  invitationsLoading: boolean
  workspacesLoading: boolean
  error: string | null
  refreshOrganizations: () => Promise<void>
  refreshAccess: () => Promise<void>
  selectOrganization: (id: string | null) => void
  selectManagedWorkspace: (id: string | null) => void
  createOrganization: (input: OrganizationCreateInput) => Promise<Organization>
  updateOrganization: (id: string, input: OrganizationUpdateInput) => Promise<Organization>
  deleteOrganization: (id: string) => Promise<void>
  loadMembers: (orgId: string) => Promise<void>
  addMember: (orgId: string, input: { user_id: string; role?: string }) => Promise<void>
  updateMember: (orgId: string, userId: string, input: UpdateMemberRoleInput) => Promise<void>
  removeMember: (orgId: string, userId: string) => Promise<void>
  transferAdmin: (orgId: string, userId: string) => Promise<void>
  loadInvitations: (orgId: string) => Promise<void>
  createInvitation: (orgId: string, input: InvitationCreateInput) => Promise<Invitation>
  cancelInvitation: (orgId: string, invitationId: string) => Promise<void>
  acceptInvitation: (token: string) => Promise<Invitation>
  loadWorkspaces: (orgId: string) => Promise<void>
  createWorkspace: (orgId: string, input: WorkspaceCreateInput) => Promise<Workspace>
  updateWorkspace: (id: string, input: WorkspaceUpdateInput) => Promise<Workspace>
}

export const OrgContext = createContext<OrgState | undefined>(undefined)

export function useOrg(): OrgState {
  const ctx = useContext(OrgContext)
  if (!ctx) throw new Error('useOrg must be used within OrgProvider')
  return ctx
}
