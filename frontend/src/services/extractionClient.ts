import { apiRequest } from './api'
import type {
  ApproveResponse,
  ExtractResponse,
  ExtractionSuggestion,
  SuggestionEditRequest,
} from '../types/extraction'

export const extractionClient = {
  extract: (conversationId: string, signal?: AbortSignal) =>
    apiRequest<ExtractResponse>('/extractions', {
      method: 'POST',
      body: JSON.stringify({ conversation_id: conversationId }),
      signal,
    }),
  list: (conversationId: string, signal?: AbortSignal) =>
    apiRequest<ExtractionSuggestion[]>(
      `/extractions?${new URLSearchParams({ conversation_id: conversationId })}`,
      { signal }
    ),
  approve: (
    suggestionId: string,
    workspaceId: string,
    payload: SuggestionEditRequest,
    signal?: AbortSignal
  ) =>
    apiRequest<ApproveResponse>(
      `/extractions/${encodeURIComponent(suggestionId)}/approve?${new URLSearchParams({
        workspace_id: workspaceId,
      })}`,
      { method: 'PATCH', body: JSON.stringify(payload), signal }
    ),
  reject: (
    suggestionId: string,
    workspaceId: string,
    expectedVersion: number,
    signal?: AbortSignal
  ) =>
    apiRequest<ExtractionSuggestion>(
      `/extractions/${encodeURIComponent(suggestionId)}/reject?${new URLSearchParams({
        workspace_id: workspaceId,
        expected_version: String(expectedVersion),
      })}`,
      { method: 'PATCH', signal }
    ),
  dismiss: (
    suggestionId: string,
    workspaceId: string,
    expectedVersion: number,
    signal?: AbortSignal
  ) =>
    apiRequest<ExtractionSuggestion>(
      `/extractions/${encodeURIComponent(suggestionId)}/dismiss?${new URLSearchParams({
        workspace_id: workspaceId,
        expected_version: String(expectedVersion),
      })}`,
      { method: 'PATCH', signal }
    ),
}
