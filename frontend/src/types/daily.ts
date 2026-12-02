import type { Commitment, Task, WorkPageResult } from './work'
import type { CalendarEvent, EmailMessage, IntegrationStatus } from './integration'

export interface DailyWorkspaceResponse {
  id: string
  organization_id: string
  workspace_id: string
  user_id: string
  operational_date: string
  timezone: string
  day_start_at: string
  day_end_at: string
  initialized_at: string
  created_at: string
  initialization_status: 'ready'
  current_operational_date: string
  configured_timezone: string
}

interface DailyWorkOverview<T> extends WorkPageResult<T> {
  offset: 0
  active_total: number
  overdue_total: number
}

export type DailyUnavailableSectionKey = 'calendar' | 'email' | 'approvals' | 'daily_conversations' | 'briefings'

export interface DailyUnavailableSection {
  key: DailyUnavailableSectionKey
  status: 'not_implemented' | 'connected' | 'unavailable'
}

export interface DailyApprovalsSummary {
  pending_count: number
  oldest_pending_created_at: string | null
}

export interface DailyCockpitResponse {
  daily_workspace: DailyWorkspaceResponse
  as_of: string
  tasks: DailyWorkOverview<Task> & { completed_total: number }
  commitments: DailyWorkOverview<Commitment> & { fulfilled_total: number }
  unavailable_sections: DailyUnavailableSection[]
  calendar_events: CalendarEvent[]
  email_messages: EmailMessage[]
  integration_status: IntegrationStatus | null
  approvals_summary?: DailyApprovalsSummary | null
}
