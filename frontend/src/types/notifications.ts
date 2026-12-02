export type NotificationType =
  | 'pending_approval'
  | 'failed_execution'
  | 'uncertain_execution'
  | 'integration_sync_error'

export interface NotificationItem {
  id: string
  type: NotificationType
  title: string
  detail: string
  created_at: string
  target: string
}

export interface NotificationListResponse {
  items: NotificationItem[]
  count: number
  /** Mark-as-seen is deferred until a notification read model exists. */
  mark_as_seen_supported: boolean
}

export const NOTIFICATION_TYPE_LABELS: Record<NotificationType, string> = {
  pending_approval: 'Approval',
  failed_execution: 'Failed',
  uncertain_execution: 'Unconfirmed',
  integration_sync_error: 'Integration',
}
