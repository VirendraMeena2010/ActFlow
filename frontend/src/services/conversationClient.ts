import { apiRequest } from './api'
import type {
  Conversation,
  ConversationCreateInput,
  ConversationMessage,
  MessageSubmitResult,
} from '../types/api'

export const conversationClient = {
  list: (workspaceId: string, conversationType?: string, dailyWorkspaceId?: string, signal?: AbortSignal) => {
    const params = new URLSearchParams({ workspace_id: workspaceId })
    if (conversationType) params.set('conversation_type', conversationType)
    if (dailyWorkspaceId) params.set('daily_workspace_id', dailyWorkspaceId)
    return apiRequest<Conversation[]>(`/conversations?${params.toString()}`, { signal })
  },
  create: (payload: ConversationCreateInput, signal?: AbortSignal) =>
    apiRequest<Conversation>('/conversations', {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    }),
  get: (conversationId: string) => apiRequest<Conversation>(`/conversations/${conversationId}`),
  listMessages: (conversationId: string, signal?: AbortSignal) =>
    apiRequest<ConversationMessage[]>(`/conversations/${conversationId}/messages`, { signal }),
  sendMessage: (conversationId: string, content: string, signal?: AbortSignal) =>
    apiRequest<MessageSubmitResult>(`/conversations/${conversationId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ content }),
      signal,
    }),
}
