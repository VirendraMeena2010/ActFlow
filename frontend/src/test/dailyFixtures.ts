import type { DailyCockpitResponse, DailyWorkspaceResponse } from '../types/daily'
import type { CategorizedEmail, EmailListResponse } from '../types/email'
import { commitmentFixture, taskFixture, workOrgState, workWorkspace } from './workFixtures'

export const dailyTaskId = '11111111-1111-4111-8111-111111111111'
export const dailyCommitmentId = '22222222-2222-4222-8222-222222222222'
export const dailyWorkspace = { ...workWorkspace, workspace_type: 'daily', name: 'Daily operations', timezone: 'America/New_York' }

export function dailyOrgState(overrides: Parameters<typeof workOrgState>[0] = {}) {
  return workOrgState({ workspaces: [dailyWorkspace], currentWorkspace: dailyWorkspace, ...overrides })
}

export function dailyDayFixture(date = '2026-11-07', overrides: Partial<DailyWorkspaceResponse> = {}): DailyWorkspaceResponse {
  const end = new Date(`${date}T05:00:00Z`)
  end.setUTCDate(end.getUTCDate() + 1)
  return {
    id: `day-${date}`, organization_id: 'o1', workspace_id: 'w1', user_id: 'u1', operational_date: date,
    timezone: 'America/New_York', day_start_at: `${date}T05:00:00Z`, day_end_at: end.toISOString(),
    initialized_at: '2026-11-07T12:00:00Z', created_at: '2026-11-07T12:00:00Z', initialization_status: 'ready',
    current_operational_date: '2026-11-07', configured_timezone: 'America/New_York', ...overrides,
  }
}

export function dailyCockpitFixture(day = dailyDayFixture(), overrides: Partial<DailyCockpitResponse> = {}): DailyCockpitResponse {
  return {
    daily_workspace: day, as_of: '2026-11-07T14:00:00Z',
    tasks: { items: [taskFixture({ id: dailyTaskId })], total: 1, limit: 20, offset: 0, active_total: 1, overdue_total: 0, completed_total: 0 },
    commitments: { items: [commitmentFixture({ id: dailyCommitmentId })], total: 1, limit: 20, offset: 0, active_total: 1, overdue_total: 0, fulfilled_total: 0 },
    unavailable_sections: [
      { key: 'calendar', status: 'not_implemented' }, { key: 'email', status: 'not_implemented' },
      { key: 'approvals', status: 'not_implemented' }, { key: 'daily_conversations', status: 'not_implemented' },
      { key: 'briefings', status: 'not_implemented' },
    ],
    calendar_events: [],
    email_messages: [],
    integration_status: null,
    ...overrides,
  }
}

export function categorizedEmailFixture(overrides: Partial<CategorizedEmail> = {}): CategorizedEmail {
  const messageId = overrides.id ?? 'categorized-message-1'
  return {
    id: messageId,
    thread_id: 'categorized-thread-1',
    sender: 'sender@example.test',
    subject: 'Please review the proposal',
    date: 'Sat, 07 Nov 2026 08:00:00 +0000',
    received_at: '2026-11-07T08:00:00Z',
    snippet: 'Please review the proposal by Friday.',
    label_ids: ['INBOX'],
    internal_date: '1794038400000',
    category: 'awaiting_founders_action',
    classification: {
      message_id: messageId,
      category: 'awaiting_founders_action',
      confidence: 0.85,
      reasoning: 'Email contains explicit founder-action language.',
      requires_action: true,
      action_owner: 'founder',
      metadata: {},
    },
    ...overrides,
  }
}

export const categorizedEmailListFixture = (emails: CategorizedEmail[] = []): EmailListResponse => ({ emails, count: emails.length })

export const connectedDailyCockpitFixture = (day = dailyDayFixture()): DailyCockpitResponse => ({
  daily_workspace: day, as_of: '2026-11-07T14:00:00Z',
  tasks: { items: [], total: 0, limit: 20, offset: 0, active_total: 0, overdue_total: 0, completed_total: 0 },
  commitments: { items: [], total: 0, limit: 20, offset: 0, active_total: 0, overdue_total: 0, fulfilled_total: 0 },
  unavailable_sections: [
    { key: 'calendar', status: 'connected' }, { key: 'email', status: 'connected' },
    { key: 'approvals', status: 'not_implemented' }, { key: 'daily_conversations', status: 'not_implemented' },
    { key: 'briefings', status: 'not_implemented' },
  ],
  calendar_events: [
    {
      id: 'evt-1',
      summary: 'Q3 Budget Review',
      description: 'Review the Q3 budget with the finance team',
      start: { dateTime: '2026-11-07T10:00:00Z', timeZone: 'UTC' },
      end: { dateTime: '2026-11-07T11:00:00Z', timeZone: 'UTC' },
      attendees: [{ email: 'finance@example.com', displayName: 'Finance Team' }],
      location: 'Conference Room A',
      html_link: 'https://calendar.google.com/event/evt-1',
      status: 'confirmed',
      organizer: { email: 'user@example.com', displayName: 'User' },
    },
  ],
  email_messages: [
    {
      id: 'msg-1',
      thread_id: 'thread-1',
      label_ids: ['INBOX', 'UNREAD'],
      snippet: 'Please review the Q3 budget by Friday',
      internal_date: '2026-11-07T08:00:00Z',
      history_id: 'hist-1',
      size_estimate: 2048,
    },
  ],
  integration_status: {
    connected: true,
    provider: 'google',
    google_email: 'user@example.com',
    last_synced_at: '2026-11-07T09:00:00Z',
    services: { gmail: { connected: true }, calendar: { connected: true } },
  },
})

