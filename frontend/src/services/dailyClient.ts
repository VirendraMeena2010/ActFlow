import { apiRequest } from './api'
import type { DailyCockpitResponse, DailyWorkspaceResponse } from '../types/daily'
import type { Conversation } from '../types/api'

export const dailyClient = {
  initialize: (date: string, workspaceId: string, signal?: AbortSignal) =>
    apiRequest<DailyWorkspaceResponse>(`/daily-workspaces/${encodeURIComponent(date)}/initialize?${new URLSearchParams({ workspace_id: workspaceId })}`, { method: 'POST', signal }),
  cockpit: (date: string, workspaceId: string, signal?: AbortSignal) =>
    apiRequest<DailyCockpitResponse>(`/daily-workspaces/${encodeURIComponent(date)}/cockpit?${new URLSearchParams({ workspace_id: workspaceId, limit: '20' })}`, { signal }),
  prepareMeeting: (date: string, workspaceId: string, eventId: string, signal?: AbortSignal) =>
    apiRequest<Conversation>(`/daily-workspaces/${encodeURIComponent(date)}/meeting-prep`, {
      method: 'POST',
      body: JSON.stringify({ workspace_id: workspaceId, event_id: eventId }),
      signal,
    }),
}
