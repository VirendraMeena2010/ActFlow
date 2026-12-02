export type ActionStatus =
  | 'pending'
  | 'approved'
  | 'rejected'
  | 'executing'
  | 'completed'
  | 'failed'
  | 'uncertain'
  | 'expired'

export const ACTION_STATUS_LABELS: Record<ActionStatus, string> = {
  pending: 'Pending',
  approved: 'Approved',
  rejected: 'Rejected',
  executing: 'Executing',
  completed: 'Completed',
  failed: 'Failed',
  uncertain: 'Uncertain',
  expired: 'Expired',
}

export interface ActionProposal {
  id: string
  organization_id: string
  workspace_id: string | null
  user_id: string
  action_type: string
  action_parameters: Record<string, unknown>
  status: ActionStatus
  approval_required: boolean
  approved_by: string | null
  approved_at: string | null
  approval_parameters: Record<string, unknown> | null
  approval_binding_hash: string | null
  execution_result: Record<string, unknown> | null
  executed_at: string | null
  error_message: string | null
  expires_at: string | null
  created_at: string
  updated_at: string
  version_number: number
}

export interface ActionListResponse {
  items: ActionProposal[]
  total: number
  limit: number
  offset: number
}

export interface ActionApproveRequest {
  expected_version: number
  approval_parameters?: Record<string, unknown>
}

export interface ActionApproveResponse {
  id: string
  status: ActionStatus
  approved_at: string | null
  approved_by: string | null
  approval_parameters: Record<string, unknown> | null
  version_number: number
}

export interface ActionExecuteRequest {
  expected_version: number
}

export interface ActionExecuteResponse {
  id: string
  status: ActionStatus
  execution_result: Record<string, unknown> | null
  executed_at: string | null
  error_message: string | null
  version_number: number
}

export interface ActionListOptions {
  status?: ActionStatus
  limit?: number
  offset?: number
}

export interface ActionParameterValidationRequest {
  action_type: string
  action_parameters: Record<string, unknown>
}

export interface ActionParameterValidationResponse {
  valid: boolean
  violation_category: string | null
  reason: string | null
  metadata: Record<string, unknown>
}
