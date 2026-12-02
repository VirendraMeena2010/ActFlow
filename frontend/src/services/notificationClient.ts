import { apiRequest } from './api'
import type { NotificationListResponse } from '../types/notifications'

export const notificationClient = {
  list: (organizationId: string, signal?: AbortSignal, limit?: number) => {
    const params = new URLSearchParams({ organization_id: organizationId })
    if (limit !== undefined) params.set('limit', String(limit))
    return apiRequest<NotificationListResponse>(`/notifications?${params}`, { signal })
  },
}
