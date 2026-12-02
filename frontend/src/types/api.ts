export interface ApiError {
  detail: string
}

export interface Organization {
  id: string
  name: string
  slug: string
  status: string
  timezone: string
}

export interface Membership {
  id: string
  organization_id: string
  user_id: string
  role: 'admin' | 'member'
  status: string
  position: string | null
  can_create_workspaces: boolean
}

export interface OrganizationAccess {
  organization_id: string
  role: 'admin' | 'member'
  environment: 'admin' | 'employee'
  workspace_id: string | null
  can_create_workspaces: boolean
}

export interface WorkspaceMembership {
  id: string
  organization_id: string
  workspace_id: string
  user_id: string
  role: string
  status: string
  assigned_at: string
  assigned_by: string | null
}

export interface AuditEvent {
  id: string
  organization_id: string | null
  actor_user_id: string | null
  event_type: string
  target_type: string | null
  target_id: string | null
  created_at: string
  details: Record<string, unknown> | null
}

export interface AuditPage {
  items: AuditEvent[]
  total: number
  limit: number
  offset: number
}

export interface Workspace {
  id: string
  organization_id: string
  workspace_type: string
  name: string | null
  status: string
  timezone: string
  created_by: string | null
}

export interface OrganizationCreateInput {
  name: string
  slug: string
  timezone?: string
}

export interface OrganizationUpdateInput {
  name?: string
  timezone?: string
}

export interface AddMemberInput {
  user_id: string
  role?: string
}

export interface UpdateMemberRoleInput {
  role?: 'admin' | 'member'
  status?: 'active' | 'inactive'
  can_create_workspaces?: boolean
}

export interface Invitation {
  id: string
  organization_id: string
  invited_email: string
  invited_user_id: string | null
  invited_role: string
  status: string
  expires_at: string
  invited_by_user_id: string
  accepted_by_user_id: string | null
  accepted_at: string | null
  canceled_at: string | null
  created_at?: string | null
  invitation_token: string | null
}

export interface InvitationCreateInput {
  email: string
  role?: string
  expires_in_days?: number
}

export interface InvitationAcceptInput {
  token: string
}

export interface WorkspaceCreateInput {
  workspace_type: string
  name?: string
  timezone?: string
}

export interface WorkspaceUpdateInput {
  name?: string
  status?: string
  timezone?: string
}

export interface Employee {
  id: string
  email: string
  display_name: string
  position: string | null
  organization_id: string
  role: string
  status: string
  workspace_id: string
  must_change_password: boolean
}

export interface EmployeeCreateInput {
  email: string
  display_name: string
  position: string | null
  temporary_password: string
  workspace_id: string
}

export interface ChangePasswordInput {
  current_password: string
  new_password: string
}

export interface Conversation {
  id: string
  organization_id: string
  workspace_id: string
  daily_workspace_id: string | null
  created_by: string | null
  title: string | null
  conversation_type: string
  origin: string
  status: string
  created_at: string
  updated_at: string
}

export interface ConversationCreateInput {
  workspace_id: string
  title?: string
  conversation_type: string
  daily_workspace_id?: string | null
}

export interface ConversationMessage {
  id: string
  conversation_id: string
  organization_id: string
  sender_type: string
  sender_id: string | null
  message_type: string
  content: string
  sequence_number: number
  status: string
  created_at: string
  content_metadata?: Record<string, unknown> | null
}

export interface MessageSubmitResult {
  conversation_id: string
  user_message: ConversationMessage
  assistant_message: ConversationMessage
  generation_error: string | null
}
