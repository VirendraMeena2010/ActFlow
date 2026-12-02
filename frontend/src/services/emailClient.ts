import { apiRequest } from './api'
import type { ActionProposal } from '../types/actions'
import type {
  DraftResponse,
  EmailListOptions,
  EmailListResponse,
  GenerateDraftPayload,
  ProposeSendPayload,
} from '../types/email'

export const emailClient = {
  list: (organizationId: string, options: EmailListOptions = {}, signal?: AbortSignal) => {
    const params = new URLSearchParams({ organization_id: organizationId })
    if (options.start_at !== undefined) params.set('start_at', options.start_at)
    if (options.end_at !== undefined) params.set('end_at', options.end_at)
    if (options.limit !== undefined) params.set('limit', String(options.limit))
    return apiRequest<EmailListResponse>(`/emails?${params}`, { signal })
  },

  generateDraft: (payload: GenerateDraftPayload, signal?: AbortSignal) =>
    apiRequest<DraftResponse>('/emails/drafts', {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    }),

  proposeSend: (payload: ProposeSendPayload, signal?: AbortSignal) =>
    apiRequest<ActionProposal>('/emails/drafts/propose-send', {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    }),
}
