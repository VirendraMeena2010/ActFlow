import type { ActionProposal } from './actions'

export type EmailCategory =
  | 'awaiting_founders_action'
  | 'awaiting_external_action'
  | 'informational'

export const EMAIL_CATEGORY_LABELS: Record<EmailCategory, string> = {
  awaiting_founders_action: 'Awaiting Founder Action',
  awaiting_external_action: 'Awaiting External Action',
  informational: 'Informational',
}

export type DraftPurpose =
  | 'acknowledge'
  | 'answer'
  | 'decline'
  | 'delegate'
  | 'schedule'
  | 'follow_up'

export interface EmailClassification {
  message_id: string
  category: EmailCategory
  confidence: number
  reasoning: string
  requires_action: boolean
  action_owner: 'founder' | 'external' | null
  metadata: Record<string, unknown>
}

/** Public email preview fields returned by GET /emails. */
export interface CategorizedEmail {
  id: string
  thread_id: string | null
  sender: string | null
  subject: string | null
  date: string | null
  received_at: string | null
  snippet: string | null
  label_ids: string[]
  internal_date: string | null
  category: EmailCategory
  classification: EmailClassification
}

export interface EmailListResponse {
  emails: CategorizedEmail[]
  count: number
}

export interface EmailListOptions {
  start_at?: string
  end_at?: string
  limit?: number
}

export interface DraftGenerationOriginalEmail {
  message_id: string
  sender?: string | null
  subject?: string | null
  body_preview?: string
  received_at?: string | null
}

/** Request accepted by POST /emails/drafts. */
export interface GenerateDraftPayload {
  original_email: DraftGenerationOriginalEmail
  purpose?: DraftPurpose
  tone?: 'professional' | 'casual' | 'urgent' | 'apologetic'
  key_points?: string[]
  max_length?: number
}

/** Response returned by POST /emails/drafts. */
export interface DraftResponse {
  reply_to_message_id: string
  subject: string
  body: string
  purpose: DraftPurpose
  tone: string
  generated_at: string
  model_used: string | null
  metadata: Record<string, unknown>
}

/** Request accepted by POST /emails/drafts/propose-send. */
export interface ProposeSendPayload {
  organization_id: string
  workspace_id?: string | null
  to: string[]
  cc?: string[]
  bcc?: string[]
  subject: string
  body: string
  reply_to_message_id?: string | null
  thread_id?: string | null
  expires_in_minutes?: number | null
}

export type { ActionProposal }
