export type ExtractionKind = 'task' | 'commitment'
export type ExtractionStatus = 'pending' | 'approved' | 'rejected' | 'dismissed'

export interface ExtractionSuggestion {
  id: string
  organization_id: string
  workspace_id: string
  conversation_id: string
  message_id: string
  kind: ExtractionKind
  status: ExtractionStatus
  proposed_title: string
  proposed_description: string | null
  proposed_priority: 'low' | 'medium' | 'high' | 'urgent'
  proposed_due_at: string | null
  proposed_assigned_to: string | null
  proposed_owner_id: string | null
  proposed_committed_to: string | null
  evidence_quote: string | null
  decided_at: string | null
  decided_by: string | null
  version_number: number
  created_at: string
  updated_at: string
}

export interface ExtractRequest {
  conversation_id: string
}

export interface ExtractResponse {
  suggestions: ExtractionSuggestion[]
  extracted_at: string
}

export interface SuggestionEditRequest {
  expected_version: number
  title?: string | null
  description?: string | null
  priority?: 'low' | 'medium' | 'high' | 'urgent' | null
  due_at?: string | null
  assigned_to?: string | null
  owner_id?: string | null
  committed_to?: string | null
}

export interface ApproveResponse {
  kind: ExtractionKind
  record_id: string
  suggestion_id: string
}

export const EXTRACTION_KIND_LABELS: Record<ExtractionKind, string> = {
  task: 'Task: actionable work',
  commitment: 'Commitment: obligation or expected outcome',
}

export const EXTRACTION_STATUS_LABELS: Record<ExtractionStatus, string> = {
  pending: 'Pending your review',
  approved: 'Approved',
  rejected: 'Rejected',
  dismissed: 'Dismissed',
}
