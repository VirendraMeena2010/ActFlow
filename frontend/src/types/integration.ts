export interface CalendarEvent {
  id: string
  summary: string
  description: string | null
  start: Record<string, unknown>
  end: Record<string, unknown>
  attendees: Array<Record<string, unknown>>
  location: string | null
  html_link: string | null
  status: string
  organizer: Record<string, unknown> | null
}

export interface EmailMessage {
  id: string
  thread_id: string | null
  label_ids: string[]
  snippet: string | null
  internal_date: string | null
  history_id: string | null
  size_estimate: number | null
}

export interface IntegrationServiceStatus {
  connected: boolean
  available?: boolean
}

export interface IntegrationStatus {
  connected: boolean
  provider: string | null
  google_email: string | null
  last_synced_at: string | null
  services: {
    gmail: IntegrationServiceStatus
    calendar: IntegrationServiceStatus
  }
}
