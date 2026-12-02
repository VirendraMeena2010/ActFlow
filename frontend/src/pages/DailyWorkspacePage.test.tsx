import { StrictMode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'

import { ApiRequestError } from '../services/api'
import { dailyClient } from '../services/dailyClient'
import { emailClient } from '../services/emailClient'
import { integrationClient } from '../services/integrationClient'
import * as oauthSession from '../services/oauthSession'
import { getSessionId, setToken } from '../services/api'
import { conversationClient } from '../services/conversationClient'
import { AuthContext, type AuthState } from '../state/authContext'
import { OrgContext, type OrgState } from '../state/orgContext'
import { categorizedEmailFixture, categorizedEmailListFixture, connectedDailyCockpitFixture, dailyCockpitFixture, dailyCommitmentId, dailyDayFixture, dailyOrgState, dailyTaskId, dailyWorkspace } from '../test/dailyFixtures'
import type { CategorizedEmail } from '../types/email'
import { commitmentFixture, deferred, taskFixture, workAuthState, workOrganization, workWorkspace } from '../test/workFixtures'
import type { DailyCockpitResponse, DailyWorkspaceResponse } from '../types/daily'
import { DailyWorkspacePage } from './DailyWorkspacePage'

vi.mock('../services/dailyClient', () => ({ dailyClient: { initialize: vi.fn(), cockpit: vi.fn(), prepareMeeting: vi.fn() } }))
vi.mock('../services/emailClient', () => ({ emailClient: { list: vi.fn() } }))
vi.mock('../services/conversationClient', () => ({ conversationClient: { list: vi.fn(), create: vi.fn(), listMessages: vi.fn(), sendMessage: vi.fn() } }))
vi.mock('../services/integrationClient', () => ({ integrationClient: { status: vi.fn(), authorize: vi.fn(), disconnect: vi.fn() } }))

describe('DailyWorkspacePage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.resetAllMocks()
    localStorage.clear()
    vi.mocked(dailyClient.initialize).mockImplementation(async (date, workspaceId) => dailyDayFixture(date === 'today' ? '2026-11-07' : date, { workspace_id: workspaceId }))
    vi.mocked(dailyClient.cockpit).mockImplementation(async (date, workspaceId) => dailyCockpitFixture(dailyDayFixture(date, { workspace_id: workspaceId })))
    vi.mocked(dailyClient.prepareMeeting).mockResolvedValue({ id: 'meeting-conversation', organization_id: 'o1', workspace_id: 'w1', daily_workspace_id: 'day-2026-11-07', created_by: null, title: 'Meeting prep: Q3 Budget Review', conversation_type: 'daily_system', origin: 'system', status: 'active', created_at: '2026-11-07T12:00:00Z', updated_at: '2026-11-07T12:00:00Z' })
    vi.mocked(integrationClient.status).mockResolvedValue({
      connected: false,
      provider: 'google',
      google_email: null,
      last_synced_at: null,
      services: { gmail: { connected: false }, calendar: { connected: false } },
    })
    vi.mocked(emailClient.list).mockResolvedValue(categorizedEmailListFixture())
    vi.mocked(integrationClient.authorize).mockResolvedValue({
      authorization_url: 'https://accounts.google.com/o/oauth2/v2/auth?state=test',
      state: 'test',
    })
    vi.mocked(integrationClient.disconnect).mockResolvedValue(undefined)
    vi.mocked(conversationClient.list).mockResolvedValue([])
    vi.mocked(conversationClient.listMessages).mockResolvedValue([])
  })

  function renderPage(org = dailyOrgState(), auth = workAuthState(), strict = false) {
    function tree(orgState: OrgState, authState: AuthState) {
      const page = <MemoryRouter><AuthContext.Provider value={authState}><OrgContext.Provider value={orgState}><DailyWorkspacePage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
      return strict ? <StrictMode>{page}</StrictMode> : page
    }
    const view = render(tree(org, auth))
    return { ...view, changeContext: (orgState: OrgState, authState = auth) => view.rerender(tree(orgState, authState)) }
  }

  function chooseDate(date: string) {
    fireEvent.change(screen.getByLabelText('Operational date'), { target: { value: date } })
  }

  async function loaded() {
    await screen.findByRole('link', { name: 'Open task Prepare proposal' })
    await waitFor(() => expect(screen.getByRole('button', { name: 'New conversation' })).toBeEnabled())
  }

  function formattedTime(value: string, timezone = 'America/New_York') {
    return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short', timeZone: timezone }).format(new Date(value))
  }

  it.each([
    ['no workspace', { currentWorkspace: null }],
    ['no organization', { currentOrg: null }],
    ['archived Daily workspace', { currentWorkspace: { ...dailyWorkspace, status: 'archived' } }],
    ['inactive organization', { currentOrg: { ...workOrganization, status: 'archived' } }],
    ['foreign workspace', { currentWorkspace: { ...dailyWorkspace, organization_id: 'o2' } }],
  ] as const)('offers assignment guidance for %s without fetching, joining, or switching context', (_label, overrides) => {
    const selectOrganization = vi.fn()
    const createWorkspace = vi.fn()
    const createOrganization = vi.fn()
    renderPage(dailyOrgState({ ...overrides, selectOrganization, createWorkspace, createOrganization }))
    expect(screen.getByRole('link', { name: 'View workspace assignment' })).toHaveAttribute('href', '/employee')
    expect(screen.getByText(/no separate Daily assignment or automatic workspace creation/)).toBeInTheDocument()
    expect(dailyClient.initialize).not.toHaveBeenCalled()
    expect(dailyClient.cockpit).not.toHaveBeenCalled()
    expect(selectOrganization).not.toHaveBeenCalled()
    expect(createWorkspace).not.toHaveBeenCalled()
    expect(createOrganization).not.toHaveBeenCalled()
    expect(localStorage.length).toBe(0)
  })

  it('waits for authenticated workspace context and never loads for a missing user', () => {
    const { changeContext } = renderPage(dailyOrgState({ workspacesLoading: true }))
    expect(screen.getByRole('status')).toHaveTextContent('Loading Daily workspace context')
    expect(dailyClient.initialize).not.toHaveBeenCalled()
    changeContext(dailyOrgState(), workAuthState({ user: null }))
    expect(screen.getByRole('link', { name: 'View workspace assignment' })).toBeInTheDocument()
    expect(dailyClient.initialize).not.toHaveBeenCalled()
  })

  it('uses the server-resolved date for cockpit retrieval and shows saved/configured timezone and real detail links', async () => {
    const day = dailyDayFixture('2027-01-01', { timezone: 'Pacific/Auckland', configured_timezone: 'Pacific/Auckland', current_operational_date: '2027-01-01' })
    vi.mocked(dailyClient.initialize).mockResolvedValueOnce(day)
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(day))
    renderPage()
    expect(screen.getByRole('status')).toHaveTextContent('Initializing the selected operational day')
    await loaded()
    expect(dailyClient.initialize).toHaveBeenCalledWith('today', 'w1', expect.any(AbortSignal))
    expect(dailyClient.cockpit).toHaveBeenCalledWith('2027-01-01', 'w1', expect.any(AbortSignal))
    expect(screen.getByLabelText('Operational date')).toHaveValue('2027-01-01')
    const context = screen.getByRole('region', { name: 'Daily date and workspace' })
    expect(context).toHaveTextContent('Selected day timezonePacific/Auckland (saved at initialization)')
    expect(context).toHaveTextContent('Current configured timezonePacific/Auckland')
    expect(context).toHaveTextContent('Current operational date2027-01-01')
    expect(screen.getByText(/not a point-in-time history/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open task Prepare proposal' })).toHaveAttribute('href', `/work?task_id=${dailyTaskId}`)
    expect(screen.getByRole('link', { name: 'Open commitment Deliver proposal' })).toHaveAttribute('href', `/work?commitment_id=${dailyCommitmentId}`)
    expect(screen.queryByRole('link', { name: /Assistant/ })).not.toBeInTheDocument()
  })

  it('selects historical dates and navigates Previous, Next and Today through authoritative initialization', async () => {
    renderPage()
    await loaded()
    chooseDate('2026-11-05')
    await waitFor(() => expect(dailyClient.cockpit).toHaveBeenLastCalledWith('2026-11-05', 'w1', expect.any(AbortSignal)))
    expect(screen.getByLabelText('Operational date')).toHaveValue('2026-11-05')
    await userEvent.click(screen.getByRole('button', { name: 'Previous day' }))
    await waitFor(() => expect(dailyClient.initialize).toHaveBeenLastCalledWith('2026-11-04', 'w1', expect.any(AbortSignal)))
    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    await waitFor(() => expect(dailyClient.cockpit).toHaveBeenLastCalledWith('2026-11-05', 'w1', expect.any(AbortSignal)))
    await userEvent.click(screen.getByRole('button', { name: 'Today' }))
    await loaded()
    expect(dailyClient.initialize).toHaveBeenLastCalledWith('today', 'w1', expect.any(AbortSignal))
    expect(screen.getByLabelText('Operational date')).toHaveValue('2026-11-07')
  })

  it('moves calendar dates safely across leap days and year boundaries rather than calculating workspace-hour offsets', async () => {
    renderPage()
    await loaded()
    chooseDate('2028-02-28')
    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    expect(screen.getByLabelText('Operational date')).toHaveValue('2028-02-29')
    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    expect(screen.getByLabelText('Operational date')).toHaveValue('2028-03-01')
    chooseDate('2026-12-31')
    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    expect(screen.getByLabelText('Operational date')).toHaveValue('2027-01-01')
    await userEvent.click(screen.getByRole('button', { name: 'Previous day' }))
    expect(screen.getByLabelText('Operational date')).toHaveValue('2026-12-31')
    chooseDate('0001-01-01')
    expect(screen.getByRole('button', { name: 'Previous day' })).toBeDisabled()
    chooseDate('9999-12-31')
    expect(screen.getByRole('button', { name: 'Next day' })).toBeDisabled()
    await loaded()
  })

  it('shows frozen day boundaries and distinguishes a subsequently changed configured timezone', async () => {
    const day = dailyDayFixture('2026-03-08', { day_start_at: '2026-03-08T05:00:00Z', day_end_at: '2026-03-09T04:00:00Z', configured_timezone: 'Asia/Tokyo', current_operational_date: '2026-11-08' })
    vi.mocked(dailyClient.initialize).mockResolvedValueOnce(day)
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(day))
    renderPage()
    await loaded()
    expect(screen.getByText(/This day keeps its original America\/New_York timezone and boundaries; Today uses Asia\/Tokyo/)).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Daily date and workspace' })).toHaveTextContent(`${formattedTime(day.day_start_at)} to ${formattedTime(day.day_end_at)} (end exclusive)`)
    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    expect(dailyClient.initialize).toHaveBeenLastCalledWith('2026-03-09', 'w1', expect.any(AbortSignal))
  })

  it('keeps statuses and priorities independent and formats due/scheduled/terminal work in the saved timezone', async () => {
    const due = '2026-11-08T01:30:00Z'
    const scheduled = '2026-11-07T15:00:00Z'
    const completed = '2026-11-07T16:00:00Z'
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(dailyDayFixture(), {
      tasks: { items: [taskFixture({ id: dailyTaskId, priority: 'urgent', status: 'in_progress', is_overdue: true, due_at: due, scheduled_at: scheduled, assigned_to: 'u1' }), taskFixture({ id: 'completed-task', title: 'Completed action', status: 'completed', completed_at: completed })], total: 2, limit: 20, offset: 0, active_total: 1, overdue_total: 1, completed_total: 1 },
      commitments: { items: [commitmentFixture({ id: dailyCommitmentId, status: 'fulfilled', fulfilled_at: completed, due_at: due, priority: 'high' })], total: 1, limit: 20, offset: 0, active_total: 0, overdue_total: 0, fulfilled_total: 1 },
    }))
    renderPage()
    await loaded()
    const tasks = screen.getByRole('region', { name: 'Daily tasks' })
    const commitments = screen.getByRole('region', { name: 'Daily commitments' })
    expect(tasks).toHaveTextContent('In progress / Urgent priority / Overdue now')
    expect(tasks).toHaveTextContent(`Due: ${formattedTime(due)}. Scheduled: ${formattedTime(scheduled)}.`)
    expect(tasks).toHaveTextContent(`Completed: ${formattedTime(completed)}`)
    expect(tasks).toHaveTextContent('Assigned: You')
    expect(commitments).toHaveTextContent('Fulfilled / High priority')
    expect(commitments).toHaveTextContent(`Fulfilled: ${formattedTime(completed)}`)
    expect(commitments).toHaveTextContent('Owner: You. Committed to: Client')
    expect(commitments).toHaveTextContent('Completing a task never fulfills a commitment')
    expect(within(tasks).getAllByRole('listitem')[1]).toHaveTextContent('Completed action')
    expect(screen.getByText(/Overdue is evaluated now, including for past or future dates/)).toBeInTheDocument()
  })

  it('renders exact backend totals and truncation rather than inferring counts from the first 20 items', async () => {
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(dailyDayFixture(), {
      tasks: { items: Array.from({ length: 20 }, (_, index) => taskFixture({ id: `task-${index}`, title: `Bounded task ${index}` })), total: 37, limit: 20, offset: 0, active_total: 33, overdue_total: 8, completed_total: 4 },
      commitments: { items: [commitmentFixture()], total: 5, limit: 20, offset: 0, active_total: 3, overdue_total: 2, fulfilled_total: 2 },
    }))
    renderPage()
    await screen.findByText('Showing 20 of 37 selected tasks (limit 20).')
    const tasks = screen.getByRole('region', { name: 'Daily tasks' })
    const commitments = screen.getByRole('region', { name: 'Daily commitments' })
    expect(tasks).toHaveTextContent('Active33Overdue now8Completed in day4')
    expect(tasks).toHaveTextContent('17 more selected tasks are not shown')
    expect(within(tasks).getAllByRole('listitem')).toHaveLength(20)
    expect(commitments).toHaveTextContent('Active3Overdue now2Fulfilled in day2')
    expect(commitments).toHaveTextContent('4 more selected commitments are not shown')
    expect(screen.getByRole('link', { name: 'Manage all tasks' })).toHaveAttribute('href', '/work')
  })

  it('shows honest empty states and all explicitly unavailable sections without fabricated integrations or conversations', async () => {
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(dailyDayFixture(), {
      tasks: { items: [], total: 0, limit: 20, offset: 0, active_total: 0, overdue_total: 0, completed_total: 0 },
      commitments: { items: [], total: 0, limit: 20, offset: 0, active_total: 0, overdue_total: 0, fulfilled_total: 0 },
    }))
    renderPage()
    await screen.findByText(/No tasks match this operational day/)
    expect(screen.getByText(/No commitments match this operational day/)).toBeInTheDocument()
    expect(screen.getByText('Showing 0 of 0 selected tasks (limit 20).')).toBeInTheDocument()
    const unavailable = screen.getByRole('region', { name: 'Unavailable daily sections' })
    expect(within(unavailable).getAllByText('Not implemented')).toHaveLength(2)
    expect(within(unavailable).getByRole('region', { name: 'Schedule' })).toHaveTextContent('No connected calendar data is shown')
    expect(await screen.findByText(/Gmail is not connected/)).toBeInTheDocument()
    expect(within(unavailable).queryByRole('region', { name: 'Priority email' })).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Date-bound daily conversations' })).toHaveTextContent('General Assistant history remains separate')
    expect(conversationClient.list).toHaveBeenCalledWith('w1', undefined, dailyDayFixture().id, expect.any(AbortSignal))
    expect(screen.queryByRole('button', { name: /Approve|Send|Create conversation/ })).not.toBeInTheDocument()
  })

  it('renders backend approvals count, oldest pending timestamp, and Approvals navigation', async () => {
    const oldest = '2026-11-07T08:30:00Z'
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(dailyDayFixture(), {
      approvals_summary: { pending_count: 3, oldest_pending_created_at: oldest },
    }))
    renderPage()
    const approvals = await screen.findByRole('region', { name: 'Approvals summary' })
    expect(approvals).toHaveTextContent('3 pending approvals')
    expect(approvals).toHaveTextContent(`Oldest pending approval: ${formattedTime(oldest)}`)
    expect(within(approvals).getByRole('link', { name: 'Review approvals' })).toHaveAttribute('href', '/approvals')
    expect(screen.queryByRole('region', { name: 'Unavailable daily sections' })).not.toHaveTextContent('Approval proposals and external action execution are not implemented')
  })

  it('renders zero as an available summary, handles a null oldest timestamp, and removes the fallback card', async () => {
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(dailyDayFixture(), {
      approvals_summary: { pending_count: 0, oldest_pending_created_at: null },
    }))
    renderPage()
    const approvals = await screen.findByRole('region', { name: 'Approvals summary' })
    expect(approvals).toHaveTextContent('No pending approvals')
    expect(approvals).not.toHaveTextContent('Oldest pending approval:')
    expect(within(approvals).getByRole('link', { name: 'Review approvals' })).toHaveAttribute('href', '/approvals')
    expect(screen.queryByRole('region', { name: 'Unavailable daily sections' })).not.toHaveTextContent('Approval proposals and external action execution are not implemented')
  })

  it.each([
    ['missing', undefined],
    ['null', null],
  ] as const)('keeps the established unavailable fallback when the approvals summary is %s', async (_label, summary) => {
    const cockpit = dailyCockpitFixture()
    const payload = summary === undefined
      ? cockpit
      : { ...cockpit, approvals_summary: summary }
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(payload)
    renderPage()
    await loaded()
    expect(screen.queryByRole('region', { name: 'Approvals summary' })).not.toBeInTheDocument()
    const unavailable = screen.getByRole('region', { name: 'Unavailable daily sections' })
    const approvals = within(unavailable).getByRole('region', { name: 'Approvals' })
    expect(approvals).toHaveTextContent('Not implemented')
    expect(approvals).toHaveTextContent('Approval proposals and external action execution are not implemented')
  })

  it('retries initialization explicitly after failure without requesting cockpit prematurely', async () => {
    vi.mocked(dailyClient.initialize).mockRejectedValueOnce(new ApiRequestError(403, 'Daily workspace access denied'))
    renderPage()
    expect(await screen.findByRole('alert')).toHaveTextContent('Daily workspace access denied')
    expect(dailyClient.cockpit).not.toHaveBeenCalled()
    expect(screen.getByText(/ask your Admin to verify your active workspace assignment/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Retry loading cockpit' }))
    await loaded()
    expect(dailyClient.initialize).toHaveBeenCalledTimes(2)
    expect(dailyClient.cockpit).toHaveBeenCalledTimes(1)
  })

  it('clears previous work and counts during refresh and after a cockpit failure, then supports retry', async () => {
    const pending = deferred<DailyCockpitResponse>()
    renderPage()
    await loaded()
    vi.mocked(dailyClient.cockpit).mockReturnValueOnce(pending.promise)
    await userEvent.click(screen.getByRole('button', { name: 'Refresh cockpit' }))
    expect(screen.queryByText('Prepare proposal')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Approvals summary' })).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Loading Daily Cockpit'))
    await act(async () => pending.reject(new ApiRequestError(503, 'Cockpit unavailable')))
    expect(await screen.findByRole('alert')).toHaveTextContent('Cockpit unavailable')
    expect(screen.queryByText(/Showing 1 of 1 selected tasks/)).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Daily commitments' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Approvals summary' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Retry loading cockpit' }))
    await loaded()
  })

  it('allows choosing another date after a skipped local date is rejected without displaying the preceding day', async () => {
    renderPage()
    await loaded()
    vi.mocked(dailyClient.initialize).mockRejectedValueOnce(new ApiRequestError(422, 'The selected date does not exist in the configured timezone'))
    chooseDate('2011-12-30')
    expect(await screen.findByRole('alert')).toHaveTextContent('selected date does not exist')
    expect(screen.queryByText('Prepare proposal')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Operational date')).toHaveValue('2011-12-30')
    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    await loaded()
    expect(dailyClient.cockpit).toHaveBeenLastCalledWith('2011-12-31', 'w1', expect.any(AbortSignal))
  })

  it('aborts old initialization when the date changes and never requests its resolved cockpit', async () => {
    const pending = deferred<DailyWorkspaceResponse>()
    vi.mocked(dailyClient.initialize).mockReturnValueOnce(pending.promise)
    renderPage()
    const signal = vi.mocked(dailyClient.initialize).mock.calls[0][2]!
    chooseDate('2026-11-06')
    await loaded()
    expect(signal.aborted).toBe(true)
    await act(async () => pending.resolve(dailyDayFixture('2026-11-08')))
    expect(dailyClient.cockpit).toHaveBeenCalledTimes(1)
    expect(dailyClient.cockpit).toHaveBeenCalledWith('2026-11-06', 'w1', expect.any(AbortSignal))
    expect(screen.getByLabelText('Operational date')).toHaveValue('2026-11-06')
  })

  it('ignores a stale old-date cockpit completion after next-day navigation', async () => {
    const pending = deferred<DailyCockpitResponse>()
    vi.mocked(dailyClient.cockpit).mockReturnValueOnce(pending.promise)
    renderPage()
    await waitFor(() => expect(dailyClient.cockpit).toHaveBeenCalledTimes(1))
    const signal = vi.mocked(dailyClient.cockpit).mock.calls[0][2]!
    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    await loaded()
    await act(async () => pending.resolve(dailyCockpitFixture(dailyDayFixture(), {
      tasks: { items: [taskFixture({ title: 'Old date private work' })], total: 1, limit: 20, offset: 0, active_total: 1, overdue_total: 0, completed_total: 0 },
      approvals_summary: { pending_count: 99, oldest_pending_created_at: '2026-11-07T08:00:00Z' },
    })))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByText('Old date private work')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Approvals summary' })).not.toBeInTheDocument()
    expect(screen.queryByText('99 pending approvals')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Operational date')).toHaveValue('2026-11-08')
  })

  it('handles rapid date clicks and same-date refresh revisions without stale work or stale errors', async () => {
    const oldDay = deferred<DailyCockpitResponse>()
    const oldRefresh = deferred<DailyCockpitResponse>()
    renderPage()
    await loaded()
    vi.mocked(dailyClient.cockpit).mockReturnValueOnce(oldDay.promise)
    await userEvent.click(screen.getByRole('button', { name: 'Next day' }))
    await waitFor(() => expect(dailyClient.cockpit).toHaveBeenLastCalledWith('2026-11-08', 'w1', expect.any(AbortSignal)))
    const oldDaySignal = vi.mocked(dailyClient.cockpit).mock.calls.at(-1)![2]!
    fireEvent.click(screen.getByRole('button', { name: 'Next day' }))
    fireEvent.click(screen.getByRole('button', { name: 'Previous day' }))
    await loaded()
    expect(screen.getByLabelText('Operational date')).toHaveValue('2026-11-08')
    expect(oldDaySignal.aborted).toBe(true)
    vi.mocked(dailyClient.cockpit).mockReturnValueOnce(oldRefresh.promise)
    await userEvent.click(screen.getByRole('button', { name: 'Refresh cockpit' }))
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Loading Daily Cockpit'))
    const oldRefreshSignal = vi.mocked(dailyClient.cockpit).mock.calls.at(-1)![2]!
    await userEvent.click(screen.getByRole('button', { name: 'Refresh cockpit' }))
    await loaded()
    await act(async () => {
      oldDay.reject(new ApiRequestError(503, 'Stale day error'))
      oldRefresh.resolve(dailyCockpitFixture(dailyDayFixture('2026-11-08'), { tasks: { items: [taskFixture({ title: 'Old refresh secret' })], total: 1, limit: 20, offset: 0, active_total: 1, overdue_total: 0, completed_total: 0 } }))
    })
    expect(oldRefreshSignal.aborted).toBe(true)
    expect(screen.queryByText('Old refresh secret')).not.toBeInTheDocument()
    expect(screen.queryByText('Stale day error')).not.toBeInTheDocument()
  })

  it('remounts for workspace changes and does not finish old workspace initialization or switch context automatically', async () => {
    const pending = deferred<DailyWorkspaceResponse>()
    vi.mocked(dailyClient.initialize).mockReturnValueOnce(pending.promise)
    const oldOrg = dailyOrgState()
    const { changeContext } = renderPage(oldOrg)
    const signal = vi.mocked(dailyClient.initialize).mock.calls[0][2]!
    const second = { ...dailyWorkspace, id: 'w2', name: 'Second Daily workspace' }
    changeContext(dailyOrgState({ currentWorkspace: second, currentWorkspaceId: 'w2', workspaces: [second] }))
    await loaded()
    await act(async () => pending.resolve(dailyDayFixture('2026-11-09')))
    expect(signal.aborted).toBe(true)
    expect(dailyClient.initialize).toHaveBeenLastCalledWith('today', 'w2', expect.any(AbortSignal))
    expect(dailyClient.cockpit).toHaveBeenCalledTimes(1)
    expect(dailyClient.cockpit).toHaveBeenLastCalledWith('2026-11-07', 'w2', expect.any(AbortSignal))
    expect(screen.getByLabelText('Operational date')).toHaveValue('2026-11-07')
    expect(screen.queryByLabelText('Work workspace')).not.toBeInTheDocument()
  })

  it('aborts and hides old user cockpit results on an account change', async () => {
    const pending = deferred<DailyCockpitResponse>()
    vi.mocked(dailyClient.cockpit).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage()
    await waitFor(() => expect(dailyClient.cockpit).toHaveBeenCalledTimes(1))
    const signal = vi.mocked(dailyClient.cockpit).mock.calls[0][2]!
    const nextDay = dailyDayFixture('2026-11-07', { user_id: 'u2' })
    vi.mocked(dailyClient.initialize).mockResolvedValueOnce(nextDay)
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(nextDay))
    changeContext(dailyOrgState(), workAuthState({ user: { id: 'u2', email: 'second@example.test', display_name: 'Second user' } }))
    await loaded()
    await act(async () => pending.resolve(dailyCockpitFixture(dailyDayFixture(), { tasks: { items: [taskFixture({ title: 'Old user secret' })], total: 1, limit: 20, offset: 0, active_total: 1, overdue_total: 0, completed_total: 0 } })))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByText('Old user secret')).not.toBeInTheDocument()
  })

  it('invalidates pending results when the same workspace timezone changes and resolves Today afresh', async () => {
    const pending = deferred<DailyCockpitResponse>()
    vi.mocked(dailyClient.cockpit).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage()
    await waitFor(() => expect(dailyClient.cockpit).toHaveBeenCalledTimes(1))
    const signal = vi.mocked(dailyClient.cockpit).mock.calls[0][2]!
    const day = dailyDayFixture('2026-11-08', { timezone: 'Pacific/Auckland', configured_timezone: 'Pacific/Auckland', current_operational_date: '2026-11-08' })
    vi.mocked(dailyClient.initialize).mockResolvedValueOnce(day)
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(day))
    changeContext(dailyOrgState({ currentWorkspace: { ...dailyWorkspace, timezone: 'Pacific/Auckland' } }))
    await loaded()
    await act(async () => pending.reject(new ApiRequestError(503, 'Old timezone error')))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByText('Old timezone error')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Operational date')).toHaveValue('2026-11-08')
    expect(dailyClient.initialize).toHaveBeenLastCalledWith('today', 'w1', expect.any(AbortSignal))
  })

  it('aborts requests and drops saved results when the workspace becomes inactive', async () => {
    const pending = deferred<DailyCockpitResponse>()
    vi.mocked(dailyClient.cockpit).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage()
    await waitFor(() => expect(dailyClient.cockpit).toHaveBeenCalledTimes(1))
    const signal = vi.mocked(dailyClient.cockpit).mock.calls[0][2]!
    changeContext(dailyOrgState({ currentWorkspace: { ...dailyWorkspace, status: 'archived' } }))
    expect(signal.aborted).toBe(true)
    await act(async () => pending.resolve(dailyCockpitFixture()))
    expect(screen.getByRole('link', { name: 'View workspace assignment' })).toBeInTheDocument()
    expect(screen.queryByText('Prepare proposal')).not.toBeInTheDocument()
  })

  it('shows connected calendar events and categorized email status without rendering duplicate raw email preview', async () => {
    vi.mocked(integrationClient.status).mockResolvedValue({
      connected: true,
      provider: 'google',
      google_email: 'user@example.com',
      last_synced_at: '2026-11-07T09:00:00Z',
      services: { gmail: { connected: true }, calendar: { connected: true } },
    })
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(connectedDailyCockpitFixture())
    renderPage()
    await screen.findByRole('region', { name: 'Google integration status' })
    await screen.findByRole('button', { name: 'Disconnect Google' })
    expect(screen.getByText('user@example.com')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Disconnect Google' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Calendar events' })).toBeInTheDocument()
    expect(screen.getByText('Q3 Budget Review')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Prepare' })).toBeInTheDocument()
    const email = await screen.findByRole('region', { name: 'Email' })
    await within(email).findAllByText('No emails in this category.')
    expect(screen.queryByRole('region', { name: 'Recent email' })).not.toBeInTheDocument()
    expect(screen.queryByText('Please review the Q3 budget by Friday')).not.toBeInTheDocument()
    expect(emailClient.list).toHaveBeenCalledWith('o1', { start_at: '2026-11-07T05:00:00Z', end_at: '2026-11-08T05:00:00.000Z', limit: 10 }, expect.any(AbortSignal))
    // Calendar remains connected; the email panel has its own honest status.
    expect(screen.getAllByText(/Connected \/ data shown above/)).toHaveLength(1)
  })

  it('prepares a selected calendar event and selects only a matching daily_system conversation', async () => {
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: 'user@example.com', last_synced_at: null, services: { gmail: { connected: false }, calendar: { connected: true } } })
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(connectedDailyCockpitFixture())
    vi.mocked(conversationClient.list).mockResolvedValueOnce([]).mockResolvedValueOnce([{
      id: 'meeting-conversation', organization_id: 'o1', workspace_id: 'w1', daily_workspace_id: 'day-2026-11-07', created_by: null, title: 'Meeting prep: Q3 Budget Review', conversation_type: 'daily_system', origin: 'system', status: 'active', created_at: '2026-11-07T12:00:00Z', updated_at: '2026-11-07T12:00:00Z',
    }])
    vi.mocked(conversationClient.listMessages).mockResolvedValue([{ id: 'first-message', conversation_id: 'meeting-conversation', organization_id: 'o1', sender_type: 'assistant', sender_id: null, message_type: 'text', content: 'Meeting purpose and preparation details.', sequence_number: 1, status: 'completed', created_at: '2026-11-07T12:00:00Z' }])
    renderPage()
    const prepare = await screen.findByRole('button', { name: 'Prepare' })
    await userEvent.click(prepare)
    expect(dailyClient.prepareMeeting).toHaveBeenCalledWith('2026-11-07', 'w1', 'evt-1', expect.any(AbortSignal))
    const briefingList = screen.getByRole('region', { name: "Today's briefings" })
    expect(await within(briefingList).findByRole('button', { name: 'Meeting prep: Q3 Budget Review' })).toHaveAttribute('aria-pressed', 'true')
    expect(await screen.findByText('Meeting purpose and preparation details.')).toBeInTheDocument()
    expect(conversationClient.list).toHaveBeenLastCalledWith('w1', undefined, 'day-2026-11-07', expect.any(AbortSignal))
  })

  it('lists only daily_system conversations as briefings and selects one in the existing Daily panel', async () => {
    const system = {
      id: 'system-briefing', organization_id: 'o1', workspace_id: 'w1', daily_workspace_id: 'day-2026-11-07',
      created_by: null, title: 'Meeting prep: Q3 budget', conversation_type: 'daily_system', origin: 'system', status: 'active',
      created_at: '2026-11-07T12:00:00Z', updated_at: '2026-11-07T12:30:00Z',
    }
    const userDaily = { ...system, id: 'user-daily', created_by: 'u1', title: 'My notes', conversation_type: 'daily_user', origin: 'user' }
    const general = { ...system, id: 'general', daily_workspace_id: null, created_by: 'u1', title: 'General plan', conversation_type: 'general', origin: 'user' }
    vi.mocked(conversationClient.list).mockResolvedValue([general, userDaily, system])
    vi.mocked(conversationClient.listMessages).mockResolvedValue([{
      id: 'system-message', conversation_id: system.id, organization_id: 'o1', sender_type: 'assistant', sender_id: null,
      message_type: 'text', content: 'Meeting preparation content.', sequence_number: 1, status: 'completed', created_at: system.created_at,
    }])
    renderPage()

    const briefingPanel = await screen.findByRole('region', { name: "Today's briefings" })
    const briefing = await within(briefingPanel).findByRole('button', { name: 'Meeting prep: Q3 budget' })
    expect(briefingPanel).toHaveTextContent('Meeting preparation')
    expect(briefingPanel).not.toHaveTextContent('My notes')
    expect(briefingPanel).not.toHaveTextContent('General plan')
    await userEvent.click(briefing)
    expect(await screen.findByText('Meeting preparation content.')).toBeInTheDocument()
    expect(briefing).toHaveAttribute('aria-pressed', 'true')
    expect(conversationClient.list).toHaveBeenCalledWith('w1', undefined, 'day-2026-11-07', expect.any(AbortSignal))
  })

  it('shows the honest empty state and scheduler-only explanation when no system conversations exist', async () => {
    vi.mocked(conversationClient.list).mockResolvedValue([{
      id: 'user-daily', organization_id: 'o1', workspace_id: 'w1', daily_workspace_id: 'day-2026-11-07',
      created_by: 'u1', title: 'Personal operations', conversation_type: 'daily_user', origin: 'user', status: 'active',
      created_at: '2026-11-07T12:00:00Z', updated_at: '2026-11-07T12:30:00Z',
    }])
    renderPage()
    const briefingPanel = await screen.findByRole('region', { name: "Today's briefings" })
    expect(await within(briefingPanel).findByText('No briefings for this day yet.')).toBeInTheDocument()
    expect(briefingPanel).toHaveTextContent('Scheduled briefings are not available yet.')
    expect(briefingPanel).toHaveTextContent('Meeting preparation can still be started from a calendar event')
    expect(within(briefingPanel).queryByRole('button', { name: 'Personal operations' })).not.toBeInTheDocument()
  })

  it('shows loading and explicit error states for the Daily conversation list', async () => {
    const pending = deferred<Awaited<ReturnType<typeof conversationClient.list>>>()
    vi.mocked(conversationClient.list).mockReturnValueOnce(pending.promise)
    renderPage()
    const briefingPanel = await screen.findByRole('region', { name: "Today's briefings" })
    expect(within(briefingPanel).getByRole('status')).toHaveTextContent("Loading today's briefings")
    await act(async () => pending.reject(new ApiRequestError(503, 'Daily conversations unavailable')))
    expect(within(briefingPanel).getByRole('alert')).toHaveTextContent('Daily conversations unavailable')
    expect(within(briefingPanel).queryByText('No briefings for this day yet.')).not.toBeInTheDocument()
    expect(within(briefingPanel).getByRole('button', { name: 'Retry briefings' })).toBeInTheDocument()
  })

  it('does not show old briefings after changing the operational date while the new list loads', async () => {
    vi.mocked(conversationClient.list).mockResolvedValueOnce([{
      id: 'old-briefing', organization_id: 'o1', workspace_id: 'w1', daily_workspace_id: 'day-2026-11-07',
      created_by: null, title: 'Old day briefing', conversation_type: 'daily_system', origin: 'system', status: 'active',
      created_at: '2026-11-07T12:00:00Z', updated_at: '2026-11-07T12:30:00Z',
    }])
    renderPage()
    const briefingPanel = await screen.findByRole('region', { name: "Today's briefings" })
    expect(await within(briefingPanel).findByRole('button', { name: 'Old day briefing' })).toBeInTheDocument()

    const pending = deferred<Awaited<ReturnType<typeof conversationClient.list>>>()
    vi.mocked(conversationClient.list).mockReturnValueOnce(pending.promise)
    chooseDate('2026-11-06')
    await waitFor(() => expect(dailyClient.cockpit).toHaveBeenLastCalledWith('2026-11-06', 'w1', expect.any(AbortSignal)))
    const currentBriefings = await screen.findByRole('region', { name: "Today's briefings" })
    expect(within(currentBriefings).queryByRole('button', { name: 'Old day briefing' })).not.toBeInTheDocument()
    expect(within(currentBriefings).getByRole('status')).toHaveTextContent("Loading today's briefings")
    await act(async () => pending.resolve([]))
    expect(await within(currentBriefings).findByText('No briefings for this day yet.')).toBeInTheDocument()
  })

  it('does not show old briefings after changing workspace while the new list loads', async () => {
    const { changeContext } = renderPage()
    const briefingPanel = await screen.findByRole('region', { name: "Today's briefings" })
    await within(briefingPanel).findByText('No briefings for this day yet.')

    const pending = deferred<Awaited<ReturnType<typeof conversationClient.list>>>()
    vi.mocked(conversationClient.list).mockReturnValueOnce(pending.promise)
    const otherWorkspace = { ...dailyWorkspace, id: 'w2', name: 'Other workspace' }
    changeContext(dailyOrgState({ workspaces: [otherWorkspace], currentWorkspace: otherWorkspace }))
    await waitFor(() => expect(conversationClient.list).toHaveBeenLastCalledWith('w2', undefined, 'day-2026-11-07', expect.any(AbortSignal)))
    const newBriefings = await screen.findByRole('region', { name: "Today's briefings" })
    expect(within(newBriefings).getByRole('status')).toHaveTextContent("Loading today's briefings")
    await act(async () => pending.resolve([{
      id: 'other-workspace-briefing', organization_id: 'o1', workspace_id: 'w2', daily_workspace_id: 'day-2026-11-07',
      created_by: null, title: 'Other workspace briefing', conversation_type: 'daily_system', origin: 'system', status: 'active',
      created_at: '2026-11-07T12:00:00Z', updated_at: '2026-11-07T12:30:00Z',
    }]))
    expect(await within(newBriefings).findByRole('button', { name: 'Other workspace briefing' })).toBeInTheDocument()
  })

  it('shows a retryable meeting preparation error and does not change selection', async () => {
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: 'user@example.com', last_synced_at: null, services: { gmail: { connected: false }, calendar: { connected: true } } })
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(connectedDailyCockpitFixture())
    vi.mocked(dailyClient.prepareMeeting).mockRejectedValueOnce(new ApiRequestError(503, 'Meeting preparation unavailable'))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Prepare' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Meeting preparation unavailable')
    expect(screen.getByRole('button', { name: 'Prepare' })).toBeEnabled()
    expect(conversationClient.listMessages).not.toHaveBeenCalled()
  })

  it('groups categorized emails, renders category counts and available metadata, and keeps unknown categories separate', async () => {
    const founderEmail = categorizedEmailFixture({ id: 'founder-1', subject: 'Review budget', sender: 'finance@example.test', snippet: 'Please review the budget.', received_at: '2026-11-07T10:30:00Z' })
    const externalEmail = categorizedEmailFixture({ id: 'external-1', category: 'awaiting_external_action', subject: 'Please submit invoice', sender: 'vendor@example.test', snippet: 'Submit the invoice by Friday.', classification: { ...categorizedEmailFixture().classification, message_id: 'external-1', category: 'awaiting_external_action', action_owner: 'external' } })
    const infoEmail = categorizedEmailFixture({ id: 'info-1', category: 'informational', subject: null, sender: null, snippet: null, received_at: null, date: null, classification: { ...categorizedEmailFixture().classification, message_id: 'info-1', category: 'informational', action_owner: null, requires_action: false } })
    const unexpected = { ...categorizedEmailFixture({ id: 'unknown-1' }), category: 'future_category' } as unknown as CategorizedEmail
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: 'user@example.com', last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: false } } })
    vi.mocked(emailClient.list).mockResolvedValue(categorizedEmailListFixture([founderEmail, externalEmail, infoEmail, unexpected]))
    renderPage()

    const emailPanel = await screen.findByRole('region', { name: 'Email' })
    expect(await within(emailPanel).findByText('Review budget')).toBeInTheDocument()
    const founderGroup = within(emailPanel).getByRole('region', { name: 'Awaiting Founder Action' })
    const externalGroup = within(emailPanel).getByRole('region', { name: 'Awaiting External Action' })
    const informationalGroup = within(emailPanel).getByRole('region', { name: 'Informational' })
    expect(within(founderGroup).getByText('1')).toBeInTheDocument()
    expect(within(externalGroup).getByText('1')).toBeInTheDocument()
    expect(within(informationalGroup).getByText('1')).toBeInTheDocument()
    expect(founderGroup).toHaveTextContent('finance@example.test')
    expect(founderGroup).toHaveTextContent('Please review the budget.')
    expect(founderGroup).toHaveTextContent('Awaiting Founder Action')
    expect(founderGroup).toHaveTextContent(formattedTime('2026-11-07T10:30:00Z'))
    expect(externalGroup).toHaveTextContent('Please submit invoice')
    expect(externalGroup).toHaveTextContent('vendor@example.test')
    expect(informationalGroup).toHaveTextContent('(no subject)')
    expect(informationalGroup).toHaveTextContent('Sender unavailable')
    expect(informationalGroup).toHaveTextContent('Received time unavailable')
    expect(informationalGroup).not.toHaveTextContent('Sender unavailable Please review')
    expect(emailPanel).toHaveTextContent('1 email has an unrecognized category')
    expect(emailPanel).not.toHaveTextContent('future_category')
    expect(screen.queryByRole('region', { name: 'Email preview fallback' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Recent email' })).not.toBeInTheDocument()
  })

  it('opens the composer from the selected categorized email and closes back to the intact panel', async () => {
    const selected = categorizedEmailFixture({ id: 'reply-source', thread_id: 'reply-thread', sender: 'Founder <founder@example.com>', subject: 'Reply context' })
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: 'user@example.com', last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: false } } })
    vi.mocked(emailClient.list).mockResolvedValue(categorizedEmailListFixture([selected]))
    renderPage()
    const panel = await screen.findByRole('region', { name: 'Email' })
    const founderGroup = await within(panel).findByRole('region', { name: 'Awaiting Founder Action' })
    const message = within(founderGroup).getByText('Reply context').closest('li')!
    expect(within(message).getByRole('button', { name: 'Draft a reply' })).toBeInTheDocument()
    await userEvent.click(within(message).getByRole('button', { name: 'Draft a reply' }))
    const composer = await screen.findByRole('region', { name: 'Draft email reply' })
    expect(composer).toHaveTextContent('Replying to: Reply context')
    expect(within(composer).getByLabelText('To')).toHaveValue('founder@example.com')
    expect(within(composer).getByLabelText('Subject')).toHaveValue('Re: Reply context')
    await userEvent.click(within(composer).getByRole('button', { name: 'Close composer' }))
    expect(screen.queryByRole('region', { name: 'Draft email reply' })).not.toBeInTheDocument()
    expect(within(panel).getByText('Reply context')).toBeInTheDocument()
    expect(emailClient.list).toHaveBeenCalledTimes(1)
  })

  it('does not offer reply drafting for categorized emails without a source message ID', async () => {
    const unavailableId = categorizedEmailFixture({ id: '   ', subject: 'No source id' })
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: null, last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: false } } })
    vi.mocked(emailClient.list).mockResolvedValue(categorizedEmailListFixture([unavailableId]))
    renderPage()
    const panel = await screen.findByRole('region', { name: 'Email' })
    expect(await within(panel).findByText('No source id')).toBeInTheDocument()
    expect(within(panel).queryByRole('button', { name: 'Draft a reply' })).not.toBeInTheDocument()
  })

  it('closes an open composer when the selected operational date changes', async () => {
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: null, last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: false } } })
    vi.mocked(emailClient.list).mockResolvedValue(categorizedEmailListFixture([categorizedEmailFixture()]))
    renderPage()
    const panel = await screen.findByRole('region', { name: 'Email' })
    await userEvent.click(await within(panel).findByRole('button', { name: 'Draft a reply' }))
    expect(await screen.findByRole('region', { name: 'Draft email reply' })).toBeInTheDocument()
    chooseDate('2026-11-06')
    expect(screen.queryByRole('region', { name: 'Draft email reply' })).not.toBeInTheDocument()
    await waitFor(() => expect(emailClient.list).toHaveBeenCalledTimes(2))
  })

  it('shows all empty category groups when categorized email returns no messages', async () => {
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: null, last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: false } } })
    vi.mocked(emailClient.list).mockResolvedValue(categorizedEmailListFixture())
    renderPage()
    const panel = await screen.findByRole('region', { name: 'Email' })
    await within(panel).findAllByText('No emails in this category.')
    expect(within(panel).getAllByText('No emails in this category.')).toHaveLength(3)
    expect(within(panel).getAllByText('0')).toHaveLength(3)
  })

  it('shows a retryable 503 error and uses raw integration preview only as a labeled fallback', async () => {
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: null, last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: false } } })
    vi.mocked(emailClient.list).mockRejectedValueOnce(new ApiRequestError(503, 'Gmail data is temporarily unavailable. (gmail_unavailable)'))
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(connectedDailyCockpitFixture())
    renderPage()
    const panel = await screen.findByRole('region', { name: 'Email' })
    expect(await within(panel).findByRole('alert')).toHaveTextContent('Gmail data is temporarily unavailable. (gmail_unavailable)')
    expect(within(panel).getByRole('region', { name: 'Email preview fallback' })).toHaveTextContent('Please review the Q3 budget by Friday')
    expect(within(panel).getByText(/not categorized/)).toBeInTheDocument()
    expect(within(panel).getByRole('button', { name: 'Retry email' })).toBeEnabled()
    vi.mocked(emailClient.list).mockResolvedValueOnce(categorizedEmailListFixture([categorizedEmailFixture()]))
    await userEvent.click(within(panel).getByRole('button', { name: 'Retry email' }))
    expect(await within(panel).findByText('Please review the proposal')).toBeInTheDocument()
    expect(within(panel).queryByRole('region', { name: 'Email preview fallback' })).not.toBeInTheDocument()
    expect(within(panel).queryByRole('alert')).not.toBeInTheDocument()
    expect(emailClient.list).toHaveBeenCalledTimes(2)
  })

  it('shows other temporary request failures honestly and retries the current date without claiming success', async () => {
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: null, last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: false } } })
    vi.mocked(emailClient.list).mockRejectedValueOnce(new ApiRequestError(502, 'Email preview is invalid.'))
    renderPage()
    const panel = await screen.findByRole('region', { name: 'Email' })
    expect(await within(panel).findByRole('alert')).toHaveTextContent('Email preview is invalid.')
    expect(within(panel).queryByText('No emails in this category.')).not.toBeInTheDocument()
    expect(within(panel).getByText('No email preview is available as a fallback.')).toBeInTheDocument()
    vi.mocked(emailClient.list).mockResolvedValueOnce(categorizedEmailListFixture())
    await userEvent.click(within(panel).getByRole('button', { name: 'Retry email' }))
    await within(panel).findAllByText('No emails in this category.')
    expect(emailClient.list).toHaveBeenCalledTimes(2)
  })

  it('uses selected-day boundaries and aborts stale email requests when the date changes', async () => {
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: null, last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: false } } })
    const oldRequest = deferred<ReturnType<typeof categorizedEmailListFixture>>()
    vi.mocked(emailClient.list).mockReturnValueOnce(oldRequest.promise)
    renderPage()
    await waitFor(() => expect(emailClient.list).toHaveBeenCalledTimes(1))
    const oldSignal = vi.mocked(emailClient.list).mock.calls[0][2]!
    expect(emailClient.list).toHaveBeenNthCalledWith(1, 'o1', { start_at: '2026-11-07T05:00:00Z', end_at: '2026-11-08T05:00:00.000Z', limit: 10 }, expect.any(AbortSignal))

    chooseDate('2026-11-06')
    await waitFor(() => expect(emailClient.list).toHaveBeenCalledTimes(2))
    expect(oldSignal.aborted).toBe(true)
    const currentSignal = vi.mocked(emailClient.list).mock.calls[1][2]!
    expect(vi.mocked(emailClient.list).mock.calls[1]).toMatchObject(['o1', { start_at: '2026-11-06T05:00:00Z', end_at: '2026-11-07T05:00:00.000Z', limit: 10 }, currentSignal])
    await act(async () => oldRequest.resolve(categorizedEmailListFixture([categorizedEmailFixture({ subject: 'Stale private email' })])))
    expect(screen.queryByText('Stale private email')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Operational date')).toHaveValue('2026-11-06')
  })

  it('aborts pending email requests on organization changes and unmount', async () => {
    vi.mocked(integrationClient.status).mockResolvedValue({ connected: true, provider: 'google', google_email: null, last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: false } } })
    const pending = deferred<ReturnType<typeof categorizedEmailListFixture>>()
    vi.mocked(emailClient.list).mockReturnValueOnce(pending.promise)
    const { changeContext, unmount } = renderPage()
    await waitFor(() => expect(emailClient.list).toHaveBeenCalledTimes(1))
    const oldSignal = vi.mocked(emailClient.list).mock.calls[0][2]!
    const nextDay = dailyDayFixture('2026-11-07', { organization_id: 'o2', workspace_id: 'w2' })
    vi.mocked(dailyClient.initialize).mockResolvedValueOnce(nextDay)
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(nextDay))
    changeContext(dailyOrgState({ currentOrg: { ...workOrganization, id: 'o2' }, currentOrgId: 'o2', currentWorkspace: { ...dailyWorkspace, organization_id: 'o2', id: 'w2' }, currentWorkspaceId: 'w2' }))
    await waitFor(() => expect(emailClient.list).toHaveBeenCalledTimes(2))
    expect(oldSignal.aborted).toBe(true)
    expect(emailClient.list).toHaveBeenLastCalledWith('o2', { start_at: '2026-11-07T05:00:00Z', end_at: '2026-11-08T05:00:00.000Z', limit: 10 }, expect.any(AbortSignal))
    const currentSignal = vi.mocked(emailClient.list).mock.calls[1][2]!
    await act(async () => pending.resolve(categorizedEmailListFixture([categorizedEmailFixture({ subject: 'Old organization data' })])))
    expect(screen.queryByText('Old organization data')).not.toBeInTheDocument()
    unmount()
    expect(currentSignal.aborted).toBe(true)
  })

  it('rejects a mismatched response context rather than displaying foreign work', async () => {
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(dailyDayFixture('2026-11-07', { workspace_id: 'w2' })))
    renderPage()
    expect(await screen.findByRole('alert')).toHaveTextContent('does not match the selected account, workspace, or date')
    expect(screen.queryByText('Prepare proposal')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Daily tasks' })).not.toBeInTheDocument()
  })

  it('is safe under StrictMode idempotent initialization and aborts on unmount', async () => {
    const { unmount } = renderPage(dailyOrgState(), workAuthState(), true)
    await loaded()
    expect(dailyClient.initialize).toHaveBeenCalledTimes(2)
    expect(vi.mocked(dailyClient.initialize).mock.calls[0][2]!.aborted).toBe(true)
    expect(dailyClient.cockpit).toHaveBeenCalledTimes(1)
    const signal = vi.mocked(dailyClient.cockpit).mock.calls[0][2]!
    unmount()
    expect(signal.aborted).toBe(true)
  })

  it('uses an assigned legacy-General workspace for Daily without selecting or creating another workspace', async () => {
    renderPage(dailyOrgState({ currentWorkspace: workWorkspace }))
    await loaded()
    expect(dailyClient.initialize).toHaveBeenCalledWith('today', 'w1', expect.any(AbortSignal))
    expect(conversationClient.list).toHaveBeenCalledWith('w1', undefined, dailyDayFixture().id, expect.any(AbortSignal))
  })

  it('stores server-issued OAuth state bound to this org/user/session, not a client-generated state', async () => {
    setToken('synthetic-session-token')
    const redirect = vi.spyOn(oauthSession, 'redirectToGoogle').mockImplementation(() => {})
    renderPage(dailyOrgState(), workAuthState({ sessionId: getSessionId() }))
    await loaded()
    await userEvent.click(screen.getByRole('button', { name: 'Connect Google account' }))
    await waitFor(() => expect(redirect).toHaveBeenCalledTimes(1))
    expect(integrationClient.authorize).toHaveBeenCalledWith(`${window.location.origin}/integrations/google/callback`, 'o1', expect.any(AbortSignal))
    expect(JSON.parse(sessionStorage.getItem('actflow_oauth_pending')!)).toMatchObject({ state: 'test', organizationId: 'o1', userId: 'u1', sessionId: getSessionId() })
    expect(integrationClient.status).toHaveBeenCalledWith('o1', expect.any(AbortSignal))
  })

  it('distinguishes provider data failure from an unimplemented capability', async () => {
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(dailyDayFixture(), {
      unavailable_sections: [{ key: 'calendar', status: 'unavailable' }],
    }))
    renderPage()
    await loaded()
    const schedule = screen.getByRole('region', { name: 'Schedule' })
    expect(schedule).toHaveTextContent('Data temporarily unavailable')
    expect(schedule).toHaveTextContent('no successful sync is claimed')
    expect(within(schedule).queryByText('Not implemented')).not.toBeInTheDocument()
  })

  it('supports disconnected and unavailable status recovery without hiding the connection card', async () => {
    vi.mocked(integrationClient.status).mockRejectedValueOnce(new Error('Status unavailable'))
    renderPage()
    expect(await screen.findByRole('alert')).toHaveTextContent('Status unavailable')
    expect(screen.getByRole('region', { name: 'Google integration status' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Refresh connection status' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Connect Google account' })).toBeEnabled())
    expect(screen.queryByText('Status unavailable')).not.toBeInTheDocument()
  })

  it('does not shift provider date-only all-day calendar events into the previous workspace date', async () => {
    const connected = connectedDailyCockpitFixture()
    vi.mocked(integrationClient.status).mockResolvedValueOnce(connected.integration_status!)
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce({ ...connected, calendar_events: [{ ...connected.calendar_events[0], start: { date: '2026-11-07' }, end: { date: '2026-11-08' }, summary: 'All-day event' }] })
    renderPage()
    const calendar = await screen.findByRole('region', { name: 'Calendar events' })
    const date = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: 'UTC' }).format(new Date('2026-11-07T00:00:00Z'))
    expect(calendar).toHaveTextContent(`All day / ${date}`)
    expect(calendar).not.toHaveTextContent(formattedTime('2026-11-07T00:00:00Z'))
  })

  it('does not display a late Google status from another organization', async () => {
    const pending = deferred<Awaited<ReturnType<typeof integrationClient.status>>>()
    vi.mocked(integrationClient.status).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage()
    const signal = vi.mocked(integrationClient.status).mock.calls[0][1]!
    const day = dailyDayFixture('2026-11-07', { organization_id: 'o2', workspace_id: 'w2' })
    vi.mocked(dailyClient.initialize).mockResolvedValueOnce(day)
    vi.mocked(dailyClient.cockpit).mockResolvedValueOnce(dailyCockpitFixture(day))
    changeContext(dailyOrgState({ currentOrg: { ...workOrganization, id: 'o2' }, currentOrgId: 'o2', currentWorkspace: { ...dailyWorkspace, organization_id: 'o2', id: 'w2' }, currentWorkspaceId: 'w2' }))
    await loaded()
    await act(async () => pending.resolve({ connected: true, provider: 'google', google_email: 'old-org@example.test', last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: true } } }))
    expect(signal.aborted).toBe(true); expect(screen.queryByText('old-org@example.test')).not.toBeInTheDocument()
    expect(integrationClient.status).toHaveBeenLastCalledWith('o2', expect.any(AbortSignal))
  })
})
