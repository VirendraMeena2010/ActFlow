import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { COMMITMENT_STATE_LABELS, isTask, PRIORITY_LABELS, TASK_STATE_LABELS } from '../features/work/presentation'
import { ApiRequestError } from '../services/api'
import { dailyClient } from '../services/dailyClient'
import { integrationClient } from '../services/integrationClient'
import { emailClient } from '../services/emailClient'
import { DraftComposer } from '../features/email/DraftComposer'
import { redirectToGoogle, storeGoogleAuthorization } from '../services/oauthSession'
import { DailyConversations, type DailyConversationListState } from './GeneralAssistantPage'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'
import type { Organization, Workspace } from '../types/api'
import type { CalendarEvent, EmailMessage, IntegrationStatus } from '../types/integration'
import { EMAIL_CATEGORY_LABELS, type CategorizedEmail, type EmailCategory } from '../types/email'
import type { DailyCockpitResponse, DailyUnavailableSectionKey, DailyWorkspaceResponse } from '../types/daily'
import type { WorkKind } from '../types/work'

const UNAVAILABLE_SECTIONS: Record<DailyUnavailableSectionKey, { title: string; description: string }> = {
  calendar: { title: 'Schedule', description: 'Calendar meetings are not implemented in this Daily Cockpit. No connected calendar data is shown.' },
  email: { title: 'Priority email', description: 'Email intelligence is not implemented. No connected mailbox data is shown.' },
  approvals: { title: 'Approvals', description: 'Approval proposals and external action execution are not implemented in this Daily Cockpit.' },
  daily_conversations: { title: 'Daily conversations', description: 'Date-associated daily conversations are not implemented. General Assistant history remains separate.' },
  briefings: { title: 'Briefings', description: 'Morning briefings and scheduled reviews are not implemented.' },
}

function shiftDate(value: string, days: number): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null
  const date = new Date(`${value}T00:00:00Z`)
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== value) return null
  // Move civil dates, not 24-hour intervals in a browser or workspace timezone.
  date.setUTCDate(date.getUTCDate() + days)
  return date.getUTCFullYear() >= 1 && date.getUTCFullYear() <= 9999 ? date.toISOString().slice(0, 10) : null
}

function formatDailyTime(value: string | null, timezone: string): string {
  if (!value) return 'Not set'
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return value
  try {
    return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short', timeZone: timezone }).format(date)
  } catch {
    return `${date.toISOString()} (UTC; ${timezone} display unavailable)`
  }
}

export function DailyWorkspacePage() {
  const auth = useAuth()
  const org = useOrg()
  const workspace = org.currentWorkspace
  if (auth.loading || org.accessLoading || org.orgsLoading || org.workspacesLoading) {
    return <section className="page-section"><h1>Daily Cockpit</h1><p className="muted" role="status">Loading Daily workspace context...</p></section>
  }
  if (!auth.user || !org.currentOrg || !workspace || org.access?.environment !== 'employee' || org.currentOrg.status !== 'active' || workspace.status !== 'active' || workspace.organization_id !== org.currentOrg.id) {
    return (
      <section className="page-section stack">
        <div className="af-page-header">
          <p className="eyebrow">Daily Workspace</p>
          <h1>Daily Cockpit</h1>
        </div>
        <p className="muted">Daily operations require your assigned active workspace. The same workspace also supports General Assistant; no separate Daily assignment or automatic workspace creation occurs.</p>
        {org.error ? <p className="alert" role="alert">{org.error}</p> : null}
        <div><Link className="btn" to="/employee">View workspace assignment</Link></div>
      </section>
    )
  }
  return <DailyWorkspace key={`${auth.user.id}:${auth.sessionId}:${org.currentOrg.id}:${workspace.id}`} userId={auth.user.id} sessionId={auth.sessionId} organization={org.currentOrg} workspace={workspace} />
}

function DailyWorkspace({ userId, sessionId, organization, workspace }: { userId: string; sessionId: string | null; organization: Organization; workspace: Workspace }) {
  const [selection, setSelection] = useState({ date: 'today', revision: 0 })
  const [result, setResult] = useState<{ key: string; day: DailyWorkspaceResponse | null; cockpit: DailyCockpitResponse | null; error: string | null } | null>(null)
  const [integrationStatus, setIntegrationStatus] = useState<IntegrationStatus | null>(null)
  const [connectError, setConnectError] = useState<string | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [statusLoading, setStatusLoading] = useState(true)
  const [integrationBusy, setIntegrationBusy] = useState(false)
  const [emailAttempt, setEmailAttempt] = useState(0)
  const [draftEmail, setDraftEmail] = useState<CategorizedEmail | null>(null)
  const [emailResult, setEmailResult] = useState<{ key: string; emails: CategorizedEmail[] | null; error: string | null; loading: boolean; notConnected: boolean; fallbackAllowed: boolean } | null>(null)
  const actionRequest = useRef<AbortController | null>(null)
  const meetingRequest = useRef<AbortController | null>(null)
  const [meetingPreparation, setMeetingPreparation] = useState<{ eventId: string; error: string | null } | null>(null)
  const [selectedDailyConversationId, setSelectedDailyConversationId] = useState<string | null>(null)
  const [dailyConversationRevision, setDailyConversationRevision] = useState(0)
  const [dailyConversationState, setDailyConversationState] = useState<{
    key: string
    conversations: DailyConversationListState['conversations']
    loading: boolean
    error: string | null
  } | null>(null)
  const mounted = useRef(false)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; actionRequest.current?.abort(); meetingRequest.current?.abort() } }, [])
  const requestKey = JSON.stringify([workspace.id, workspace.timezone, selection.date, selection.revision])
  const current = result?.key === requestKey ? result : null
  const day = current?.day ?? null
  const cockpit = current?.cockpit ?? null
  const error = current?.error ?? null
  const loading = !current || (!cockpit && !error)
  const navigationDate = selection.date === 'today' ? day?.operational_date ?? null : selection.date

  useEffect(() => {
    const controller = new AbortController()
    let initialized: DailyWorkspaceResponse | null = null
    async function load() {
      try {
        const nextDay = await dailyClient.initialize(selection.date, workspace.id, controller.signal)
        if (controller.signal.aborted) return
        if (nextDay.workspace_id !== workspace.id || nextDay.organization_id !== organization.id || nextDay.user_id !== userId || !shiftDate(nextDay.operational_date, 0) || (selection.date !== 'today' && nextDay.operational_date !== selection.date)) {
          throw new Error('The Daily workspace response does not match the selected account, workspace, or date. Refresh or choose an authorized Daily workspace.')
        }
        initialized = nextDay
        setResult({ key: requestKey, day: nextDay, cockpit: null, error: null })
        const nextCockpit = await dailyClient.cockpit(nextDay.operational_date, workspace.id, controller.signal)
        if (controller.signal.aborted) return
        const saved = nextCockpit.daily_workspace
        if (saved.id !== nextDay.id || saved.workspace_id !== workspace.id || saved.organization_id !== organization.id || saved.user_id !== userId || saved.operational_date !== nextDay.operational_date) {
          throw new Error('The Daily Cockpit response does not match the selected account, workspace, or date. Refresh or choose an authorized Daily workspace.')
        }
        setResult({ key: requestKey, day: saved, cockpit: nextCockpit, error: null })
      } catch (err) {
        if (controller.signal.aborted) return
        const message = err instanceof ApiRequestError ? err.detail : err instanceof Error ? err.message : 'Unable to load the Daily Cockpit. Please retry.'
        setResult({ key: requestKey, day: initialized, cockpit: null, error: message })
      }
    }
    void load()
    return () => controller.abort()
  }, [workspace.id, workspace.timezone, organization.id, userId, selection.date, requestKey])

  useEffect(() => {
    const controller = new AbortController()
    setStatusLoading(true); setStatusError(null)
    async function loadStatus() {
      try {
        const status = await integrationClient.status(organization.id, controller.signal)
        if (!controller.signal.aborted) setIntegrationStatus(status)
      } catch (err) {
        if (!controller.signal.aborted) { setIntegrationStatus(null); setStatusError(err instanceof Error ? err.message : 'Connection status unavailable.') }
      } finally { if (!controller.signal.aborted) setStatusLoading(false) }
    }
    void loadStatus()
    return () => controller.abort()
  }, [organization.id, selection.revision])

  function selectDate(date: string) {
    meetingRequest.current?.abort()
    meetingRequest.current = null
    setMeetingPreparation(null)
    setSelectedDailyConversationId(null)
    setDraftEmail(null)
    setSelection((previous) => ({ date, revision: previous.revision + 1 }))
  }

  function navigateDate(days: number) {
    meetingRequest.current?.abort()
    meetingRequest.current = null
    setMeetingPreparation(null)
    setSelectedDailyConversationId(null)
    setDraftEmail(null)
    setSelection((previous) => {
      const base = previous.date === 'today' ? navigationDate : previous.date
      const next = base ? shiftDate(base, days) : null
      return next ? { date: next, revision: previous.revision + 1 } : previous
    })
  }

  async function prepareMeeting(event: CalendarEvent) {
    if (!day || !event.id || meetingRequest.current) return
    const controller = new AbortController()
    const dayId = day.id
    meetingRequest.current = controller
    setMeetingPreparation({ eventId: event.id, error: null })
    try {
      const conversation = await dailyClient.prepareMeeting(day.operational_date, workspace.id, event.id, controller.signal)
      if (!mounted.current || controller.signal.aborted) return
      if (conversation.organization_id !== organization.id || conversation.workspace_id !== workspace.id || conversation.daily_workspace_id !== dayId || conversation.conversation_type !== 'daily_system') {
        throw new Error('The preparation response does not match this Daily workspace day. Refresh conversations before opening it.')
      }
      setSelectedDailyConversationId(conversation.id)
      setDailyConversationRevision((value) => value + 1)
      setMeetingPreparation(null)
      window.setTimeout(() => {
        const conversations = document.getElementById('daily-conversations')
        if (typeof conversations?.scrollIntoView === 'function') {
          conversations.scrollIntoView({ behavior: 'smooth', block: 'start' })
        }
      }, 0)
    } catch (err) {
      if (mounted.current && !controller.signal.aborted) {
        setMeetingPreparation({ eventId: event.id, error: err instanceof ApiRequestError ? err.detail : err instanceof Error ? err.message : 'Meeting preparation failed. Please retry.' })
      }
    } finally {
      if (meetingRequest.current === controller) meetingRequest.current = null
    }
  }

  async function handleConnect() {
    if (!sessionId || actionRequest.current) return
    const redirectUri = `${window.location.origin}/integrations/google/callback`
    const controller = new AbortController()
    actionRequest.current = controller
    setIntegrationBusy(true)
    setConnectError(null)
    try {
      const authorization = await integrationClient.authorize(redirectUri, organization.id, controller.signal)
      if (!mounted.current || controller.signal.aborted) return
      storeGoogleAuthorization({ userId, organizationId: organization.id, sessionId }, redirectUri, authorization)
      redirectToGoogle(authorization.authorization_url)
    } catch (err) { if (mounted.current && !controller.signal.aborted) setConnectError(err instanceof Error ? err.message : 'Unable to start Google connection.') }
    finally { if (actionRequest.current === controller) actionRequest.current = null; if (mounted.current && !controller.signal.aborted) setIntegrationBusy(false) }
  }

  async function handleDisconnect() {
    if (actionRequest.current || !window.confirm(`Disconnect your Google account from ${organization.name}?`)) return
    const controller = new AbortController()
    actionRequest.current = controller
    setIntegrationBusy(true); setConnectError(null)
    try {
      await integrationClient.disconnect(organization.id, controller.signal)
      if (!mounted.current || controller.signal.aborted) return
      setIntegrationStatus({ connected: false, provider: 'google', google_email: null, last_synced_at: null, services: { gmail: { connected: false }, calendar: { connected: false } } })
      setSelection((previous) => ({ ...previous, revision: previous.revision + 1 }))
    } catch (err) { if (mounted.current && !controller.signal.aborted) setConnectError(err instanceof Error ? err.message : 'Unable to disconnect Google account.') }
    finally { if (actionRequest.current === controller) actionRequest.current = null; if (mounted.current && !controller.signal.aborted) setIntegrationBusy(false) }
  }

  const calendarEvents: CalendarEvent[] = cockpit?.calendar_events ?? []
  const emailMessages: EmailMessage[] = cockpit?.email_messages ?? []
  const approvalsSummary = cockpit?.approvals_summary ?? null
  const unavailableSections = cockpit?.unavailable_sections.filter(
    (section) => section.key !== 'approvals' || approvalsSummary === null,
  ) ?? []
  if (cockpit && approvalsSummary === null && !cockpit.unavailable_sections.some((section) => section.key === 'approvals')) {
    unavailableSections.push({ key: 'approvals', status: 'not_implemented' })
  }
  const isConnected = integrationStatus?.connected ?? false
  const emailDay = cockpit?.daily_workspace ?? null
  const emailRequestKey = emailDay
    ? JSON.stringify([organization.id, workspace.id, userId, emailDay.id, emailDay.operational_date, emailDay.day_start_at, emailDay.day_end_at, selection.revision, emailAttempt])
    : null
  const currentEmailResult = emailResult?.key === emailRequestKey ? emailResult : null
  const dailyConversationKey = cockpit
    ? JSON.stringify([
        organization.id,
        workspace.id,
        cockpit.daily_workspace.id,
        cockpit.daily_workspace.operational_date,
        dailyConversationRevision,
      ])
    : null
  const currentDailyConversationState = dailyConversationState?.key === dailyConversationKey
    ? dailyConversationState
    : null
  const reportDailyConversationState = useCallback(
    (state: DailyConversationListState) => {
      if (dailyConversationKey) {
        setDailyConversationState({ key: dailyConversationKey, ...state })
      }
    },
    [dailyConversationKey],
  )
  const systemConversations = currentDailyConversationState?.conversations.filter(
    (conversation) => conversation.conversation_type === 'daily_system',
  ) ?? []

  useEffect(() => {
    if (!emailDay || !emailRequestKey || statusLoading) return
    const day = emailDay
    const key = emailRequestKey
    const organizationId = organization.id
    if (!integrationStatus) {
      setEmailResult({ key, emails: null, error: statusError ?? 'Gmail connection status is unavailable.', loading: false, notConnected: false, fallbackAllowed: false })
      return
    }
    if (!integrationStatus.services.gmail.connected) {
      setEmailResult({ key, emails: null, error: null, loading: false, notConnected: true, fallbackAllowed: false })
      return
    }

    const controller = new AbortController()
    let active = true
    setEmailResult({ key, emails: null, error: null, loading: true, notConnected: false, fallbackAllowed: false })
    async function loadEmails() {
      try {
        const response = await emailClient.list(organizationId, {
          start_at: day.day_start_at,
          end_at: day.day_end_at,
          limit: 10,
        }, controller.signal)
        if (active && !controller.signal.aborted) {
          setEmailResult({ key, emails: response.emails, error: null, loading: false, notConnected: false, fallbackAllowed: false })
        }
      } catch (err) {
        if (!active || controller.signal.aborted) return
        const message = err instanceof ApiRequestError ? err.detail : err instanceof Error ? err.message : 'Email could not be loaded. Please retry.'
        const fallbackAllowed = err instanceof ApiRequestError && [0, 502, 503, 504].includes(err.status)
        setEmailResult({ key, emails: null, error: message, loading: false, notConnected: false, fallbackAllowed })
      }
    }
    void loadEmails()
    return () => { active = false; controller.abort() }
  }, [emailDay, emailRequestKey, organization.id, statusLoading, integrationStatus, statusError])

  return (
    <section className="page-section stack daily-cockpit" aria-labelledby="daily-heading">
      <div className="af-page-header">
        <p className="eyebrow">Daily Workspace</p>
        <h1 id="daily-heading">Daily Cockpit</h1>
        <p className="muted">Live work view for the selected operational day, not a point-in-time history. Status and overdue flags reflect the latest backend state.</p>
      </div>
      <section className="card stack" aria-label="Daily date and workspace">
        <div className="daily-context">
          <div><h2>{workspace.name || 'Daily workspace'}</h2><p className="meta">Organization: {organization.name}</p></div>
          <Link className="btn btn-secondary" to="/employee">View assignment</Link>
        </div>
        <div className="daily-date-controls">
          <label>Operational date<input type="date" min="0001-01-01" max="9999-12-31" value={navigationDate ?? ''} onChange={(event) => { if (shiftDate(event.target.value, 0)) selectDate(event.target.value) }} aria-describedby="daily-date-help" /></label>
          <div className="inline-actions" role="group" aria-label="Operational date navigation">
            <button type="button" className="btn btn-secondary" disabled={!navigationDate || !shiftDate(navigationDate, -1)} onClick={() => navigateDate(-1)}>Previous day</button>
            <button type="button" className="btn btn-secondary" disabled={!navigationDate || !shiftDate(navigationDate, 1)} onClick={() => navigateDate(1)}>Next day</button>
            <button type="button" className="btn btn-secondary" onClick={() => selectDate('today')}>Today</button>
            <button type="button" className="btn" onClick={() => setSelection((previous) => ({ ...previous, revision: previous.revision + 1 }))}>Refresh cockpit</button>
          </div>
        </div>
        <p className="meta" id="daily-date-help">Today is resolved by the server in the configured Daily workspace timezone, not your browser timezone. Historical and future dates use their saved day boundaries.</p>
        {day ? <>
          <h2><time dateTime={day.operational_date}>{new Intl.DateTimeFormat(undefined, { dateStyle: 'full', timeZone: 'UTC' }).format(new Date(`${day.operational_date}T00:00:00Z`))}</time></h2>
          <dl className="daily-day-metadata">
            <dt>Selected day timezone</dt><dd>{day.timezone} (saved at initialization)</dd>
            <dt>Saved day boundaries</dt><dd>{formatDailyTime(day.day_start_at, day.timezone)} to {formatDailyTime(day.day_end_at, day.timezone)} (end exclusive)</dd>
            <dt>Current configured timezone</dt><dd>{day.configured_timezone}</dd>
            <dt>Current operational date</dt><dd>{day.current_operational_date}</dd>
          </dl>
          {day.timezone !== day.configured_timezone ? <p className="meta">The workspace timezone has changed. This day keeps its original {day.timezone} timezone and boundaries; Today uses {day.configured_timezone}.</p> : null}
          <p className="meta">All work dates below use the selected day&apos;s saved timezone: {day.timezone}.</p>
        </> : <p className="meta">Configured workspace timezone: {workspace.timezone}. Saved day metadata appears after initialization.</p>}
      </section>

      <IntegrationStatusCard status={integrationStatus} loading={statusLoading} busy={integrationBusy} onConnect={() => void handleConnect()} onDisconnect={() => void handleDisconnect()} onRetry={() => setSelection((previous) => ({ ...previous, revision: previous.revision + 1 }))} error={connectError || statusError} />

      <div aria-busy={loading} className="stack">
        {loading ? <p className="muted" role="status">{day ? 'Loading Daily Cockpit...' : 'Initializing the selected operational day...'}</p> : null}
        {error ? <div className="card stack"><p className="alert" role="alert">{error}</p><p className="meta">No previous work results are shown. Retry, choose another date, or ask your Admin to verify your active workspace assignment.</p><div><button type="button" className="btn btn-secondary" onClick={() => setSelection((previous) => ({ ...previous, revision: previous.revision + 1 }))}>Retry loading cockpit</button></div></div> : null}
        {cockpit ? <>
          <p className="meta">Retrieved at {formatDailyTime(cockpit.as_of, cockpit.daily_workspace.timezone)}. Overdue is evaluated now, including for past or future dates. Counts cover all selected records; lists are bounded.</p>
          <div className="grid-2">
            <DailyWorkSection kind="task" overview={cockpit.tasks} timezone={cockpit.daily_workspace.timezone} userId={userId} />
            <DailyWorkSection kind="commitment" overview={cockpit.commitments} timezone={cockpit.daily_workspace.timezone} userId={userId} />
          </div>

          {isConnected && calendarEvents.length > 0 ? <section className="stack" aria-label="Connected integration data">
            <h2>Connected accounts</h2>
            <div className="grid-2">
              <IntegrationSection title="Calendar events" items={calendarEvents} kind="calendar" timezone={cockpit.daily_workspace.timezone} onPrepare={prepareMeeting} preparingEventId={meetingPreparation?.error === null ? meetingPreparation.eventId : null} />
            </div>
          </section> : null}

          <CategorizedEmailPanel
            result={currentEmailResult}
            timezone={cockpit.daily_workspace.timezone}
            fallbackMessages={emailMessages}
            onRetry={() => setEmailAttempt((attempt) => attempt + 1)}
            onDraft={setDraftEmail}
          />
          {draftEmail ? <DraftComposer sourceEmail={draftEmail} organizationId={organization.id} workspaceId={workspace.id} onClose={() => setDraftEmail(null)} /> : null}

          {approvalsSummary ? <section className="card stack" aria-label="Approvals summary">
            <div>
              <h2>Approvals</h2>
              <p className="meta">Action proposals awaiting your review.</p>
            </div>
            {approvalsSummary.pending_count === 0 ? (
              <p className="muted">No pending approvals</p>
            ) : (
              <p className="meta"><strong>{approvalsSummary.pending_count}</strong> pending approval{approvalsSummary.pending_count === 1 ? '' : 's'}</p>
            )}
            {approvalsSummary.oldest_pending_created_at ? <p className="meta">Oldest pending approval: {formatDailyTime(approvalsSummary.oldest_pending_created_at, cockpit.daily_workspace.timezone)}</p> : null}
            <div><Link className="btn btn-secondary" to="/approvals">Review approvals</Link></div>
          </section> : null}

          <section className="stack" aria-label="Unavailable daily sections">
            <h2>Other Daily sections</h2>
            <div className="grid-2">{unavailableSections.filter((section) => section.key !== 'daily_conversations' && section.key !== 'email' && section.key !== 'briefings').map(({ key, status }) => {
              const section = UNAVAILABLE_SECTIONS[key]
              const isConnectedSection = status === 'connected'
              return (
                <section className="card" key={key} aria-label={section.title}>
                  <h2>{section.title}</h2>
                  <p className={isConnectedSection ? 'daily-connected' : 'daily-unavailable'}>
                    {isConnectedSection ? 'Connected / data shown above' : status === 'unavailable' ? 'Data temporarily unavailable' : 'Not implemented'}
                  </p>
                  <p className="meta">{status === 'unavailable' ? 'The connection is saved, but this date could not be loaded. Refresh the cockpit to retry; no successful sync is claimed.' : isConnectedSection ? key === 'calendar' ? 'Connected calendar data is shown above. Calendar changes and their approval workflow are not implemented.' : 'Connected mailbox data is shown above. Priority classification and email send approvals are not implemented.' : section.description}</p>
                </section>
              )
            })}</div>
          </section>
          <section className="card stack" aria-label="Today's briefings">
            <div>
              <h2>Today&apos;s Briefings</h2>
              <p className="meta">System-created conversations for {cockpit.daily_workspace.operational_date}.</p>
            </div>
            {!currentDailyConversationState || currentDailyConversationState.loading ? (
              <p className="muted" role="status">Loading today&apos;s briefings...</p>
            ) : currentDailyConversationState.error ? (
              <>
                <p className="alert" role="alert">Today&apos;s briefings could not be loaded: {currentDailyConversationState.error}</p>
                <p className="meta">No empty-state conclusion is available until the conversation list loads.</p>
                <button type="button" className="btn btn-secondary" onClick={() => setDailyConversationRevision((value) => value + 1)}>Retry briefings</button>
              </>
            ) : systemConversations.length === 0 ? (
              <>
                <p className="muted">No briefings for this day yet.</p>
                <p className="meta">Scheduled briefings are not available yet. Meeting preparation can still be started from a calendar event when one is available.</p>
              </>
            ) : (
              <ul className="list" aria-label="Today's system briefings">
                {systemConversations.map((conversation) => (
                  <li key={conversation.id} className="list-item">
                    <div>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        aria-pressed={selectedDailyConversationId === conversation.id}
                        onClick={() => setSelectedDailyConversationId(conversation.id)}
                      >
                        {conversation.title || 'Untitled briefing'}
                      </button>
                      <p className="meta">{conversation.title?.toLowerCase().startsWith('meeting prep:') ? 'Meeting preparation' : 'Daily briefing'} · Updated {formatDailyTime(conversation.updated_at, cockpit.daily_workspace.timezone)}</p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
          {meetingPreparation?.error ? <p className="alert" role="alert">Meeting preparation failed: {meetingPreparation.error}</p> : null}
          <div id="daily-conversations"><DailyConversations userId={userId} organization={organization} workspace={workspace} dailyWorkspaceId={cockpit.daily_workspace.id} operationalDate={cockpit.daily_workspace.operational_date} selectConversationId={selectedDailyConversationId} revision={dailyConversationRevision} onConversationListChange={reportDailyConversationState} /></div>
        </> : null}
      </div>
    </section>
  )
}

function IntegrationStatusCard({ status, loading, busy, onConnect, onDisconnect, onRetry, error }: { status: IntegrationStatus | null; loading: boolean; busy: boolean; onConnect: () => void; onDisconnect: () => void; onRetry: () => void; error: string | null }) {
  const gmailConnected = status?.services.gmail.connected
  const calendarConnected = status?.services.calendar.connected
  return (
    <section className="card stack" aria-label="Google integration status">
      <div>
        <h2>Google account</h2>
        <p className="meta">{loading ? 'Checking connection status...' : status?.google_email ?? (status ? 'Not connected' : 'Connection status unavailable')}</p>
      </div>
      {status?.connected ? (
        <>
          <dl className="daily-counts">
            <div><dt>Gmail</dt><dd>{gmailConnected ? 'Connected' : 'Not connected'}</dd></div>
            <div><dt>Calendar</dt><dd>{calendarConnected ? 'Connected' : 'Not connected'}</dd></div>
            {status.last_synced_at ? <div><dt>Last synced</dt><dd>{new Date(status.last_synced_at).toLocaleString()}</dd></div> : null}
          </dl>
          <div className="inline-actions">
            <button type="button" className="btn btn-secondary" disabled={loading || busy} onClick={onDisconnect}>Disconnect Google</button>
          </div>
        </>
      ) : (
        <>
          <p className="meta">Connect your Google account to see calendar events and email in your Daily Cockpit.</p>
          <div className="inline-actions">
            <button type="button" className="btn" disabled={loading || busy} onClick={onConnect}>Connect Google account</button>
          </div>
        </>
      )}
      {error ? <p className="alert" role="alert">{error}</p> : null}
      <div><button type="button" className="btn btn-secondary" disabled={loading || busy} onClick={onRetry}>Refresh connection status</button></div>
    </section>
  )
}

function CategorizedEmailPanel({ result, timezone, fallbackMessages, onRetry, onDraft }: { result: { emails: CategorizedEmail[] | null; error: string | null; loading: boolean; notConnected: boolean; fallbackAllowed: boolean } | null; timezone: string; fallbackMessages: EmailMessage[]; onRetry: () => void; onDraft: (email: CategorizedEmail) => void }) {
  if (!result) {
    return <section className="card stack" aria-label="Email"><h2>Email</h2><p className="muted" role="status">Checking Gmail connection...</p></section>
  }
  if (result.notConnected) {
    return <section className="card stack" aria-label="Email"><h2>Email</h2><p className="daily-unavailable">Gmail is not connected. Connect a Gmail account to view categorized email.</p></section>
  }
  if (result.loading) {
    return <section className="card stack" aria-label="Email" aria-busy="true"><h2>Email</h2><p className="muted" role="status">Loading categorized email for this day...</p></section>
  }
  if (result.error) {
    const showFallback = result.fallbackAllowed && fallbackMessages.length > 0
    return <section className="card stack" aria-label="Email">
      <h2>Email</h2>
      <p className="alert" role="alert">Categorized email is temporarily unavailable: {result.error}</p>
      <div><button type="button" className="btn btn-secondary" onClick={onRetry}>Retry email</button></div>
      {showFallback ? <>
        <p className="meta">Showing the available integration preview as a fallback; these messages are not categorized.</p>
        <IntegrationSection title="Email preview fallback" items={fallbackMessages} kind="email" timezone={timezone} />
      </> : <p className="muted">No email preview is available as a fallback.</p>}
    </section>
  }

  const categories: EmailCategory[] = ['awaiting_founders_action', 'awaiting_external_action', 'informational']
  const recognized = (result.emails ?? []).filter((email) => categories.includes(email.category))
  const unknown = (result.emails ?? []).filter((email) => !categories.includes(email.category))
  return <section className="card stack" aria-label="Email">
    <div><h2>Email</h2><p className="meta">Categorized messages for the selected operational day.</p></div>
    <div className="grid-2">
      {categories.map((category) => {
        const group = recognized.filter((email) => email.category === category)
        return <section className="stack" key={category} aria-label={EMAIL_CATEGORY_LABELS[category]}>
          <h3>{EMAIL_CATEGORY_LABELS[category]} <span className="badge">{group.length}</span></h3>
          {group.length === 0 ? <p className="muted">No emails in this category.</p> : <ul className="list">{group.map((email) => <li key={email.id} className="list-item">
            <div>
              <strong>{email.subject || '(no subject)'}</strong>
              <p className="meta">{email.sender || 'Sender unavailable'}</p>
              {email.snippet ? <p className="meta">{email.snippet}</p> : null}
              <span className="badge">{EMAIL_CATEGORY_LABELS[category]}</span>
              <p className="meta">{email.received_at || email.date ? formatDailyTime(email.received_at ?? email.date, timezone) : 'Received time unavailable'}</p>
              {email.id.trim() ? <button type="button" className="btn btn-secondary" onClick={() => onDraft(email)}>Draft a reply</button> : null}
            </div>
          </li>)}</ul>}
        </section>
      })}
    </div>
    {unknown.length > 0 ? <div className="alert" role="status">{unknown.length} email{unknown.length === 1 ? '' : 's'} {unknown.length === 1 ? 'has' : 'have'} an unrecognized category. These emails are not included in the category groups.</div> : null}
  </section>
}

function IntegrationSection({ title, items, kind, timezone, onPrepare, preparingEventId }: { title: string; items: CalendarEvent[] | EmailMessage[]; kind: 'calendar' | 'email'; timezone: string; onPrepare?: (event: CalendarEvent) => void; preparingEventId?: string | null }) {
  return (
    <section className="card stack" aria-label={title}>
      <h2>{title}</h2>
      <ul className="list">
        {items.map((item, index) => {
          if (kind === 'calendar') {
            const evt = item as CalendarEvent
            const start = typeof evt.start?.dateTime === 'string' ? evt.start.dateTime : null
            const allDay = typeof evt.start?.date === 'string' ? evt.start.date : null
            return (
              <li key={evt.id || index} className="list-item">
                <div>
                  <strong>{evt.summary}</strong>
                  <p className="meta">{start ? formatDailyTime(start, timezone) : allDay && shiftDate(allDay, 0) ? `All day / ${new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: 'UTC' }).format(new Date(`${allDay}T00:00:00Z`))}` : 'All day'}</p>
                  {evt.location ? <p className="meta">{evt.location}</p> : null}
                  {evt.attendees.length > 0 ? <p className="meta">{evt.attendees.length} attendee{evt.attendees.length > 1 ? 's' : ''}</p> : null}
                  {onPrepare && evt.id ? <button type="button" className="btn btn-secondary" disabled={preparingEventId !== null && preparingEventId !== undefined} onClick={() => onPrepare(evt)}>{preparingEventId === evt.id ? 'Preparing...' : 'Prepare'}</button> : null}
                </div>
              </li>
            )
          } else {
            const msg = item as EmailMessage
            return (
              <li key={msg.id || index} className="list-item">
                <div>
                  <strong>{msg.snippet ?? '(no subject)'}</strong>
                  <p className="meta">{msg.internal_date ? formatDailyTime(msg.internal_date, timezone) : 'Unknown date'}</p>
                  {msg.label_ids.length > 0 ? <p className="meta">{msg.label_ids.join(', ')}</p> : null}
                </div>
              </li>
            )
          }
        })}
      </ul>
    </section>
  )
}

function DailyWorkSection({ kind, overview, timezone, userId }: { kind: WorkKind; overview: DailyCockpitResponse['tasks'] | DailyCockpitResponse['commitments']; timezone: string; userId: string }) {
  const label = kind === 'task' ? 'Tasks' : 'Commitments'
  const terminalCount = 'completed_total' in overview ? overview.completed_total : overview.fulfilled_total
  return (
    <section className="card stack" aria-label={`Daily ${label.toLowerCase()}`}>
      <div><h2>{label}</h2><p className="meta">{kind === 'task' ? 'Active due work, tasks scheduled within this day, undated backlog, and tasks completed within this day.' : 'Active due or undated obligations and commitments fulfilled within this day. Completing a task never fulfills a commitment.'} Archived and cancelled records are excluded.</p></div>
      <dl className="daily-counts">
        <div><dt>Active</dt><dd>{overview.active_total}</dd></div>
        <div><dt>Overdue now</dt><dd>{overview.overdue_total}</dd></div>
        <div><dt>{kind === 'task' ? 'Completed in day' : 'Fulfilled in day'}</dt><dd>{terminalCount}</dd></div>
      </dl>
      <p className="meta">Showing {overview.items.length} of {overview.total} selected {label.toLowerCase()} (limit {overview.limit}).</p>
      {overview.total > overview.items.length ? <p className="meta">{overview.total - overview.items.length} more selected {label.toLowerCase()} are not shown. Open Work to inspect all records.</p> : null}
      {overview.items.length === 0 ? <p className="muted">No {label.toLowerCase()} match this operational day. Open Work to create or inspect records.</p> : null}
      <ul className="list daily-work-list" aria-label={`Selected ${label.toLowerCase()}`}>
        {overview.items.map((record) => <li key={record.id} className="list-item">
          <div>
            <strong>{record.title}</strong>
            <p className="meta">{isTask(record) ? TASK_STATE_LABELS[record.status] : COMMITMENT_STATE_LABELS[record.status]} / {PRIORITY_LABELS[record.priority]} priority{record.is_overdue ? <span className="daily-overdue"> / Overdue now</span> : null}</p>
            <p className="meta">Due: {formatDailyTime(record.due_at, timezone)}.{isTask(record) ? ` Scheduled: ${formatDailyTime(record.scheduled_at, timezone)}.` : ''}</p>
            <p className="meta">{isTask(record) ? `Assigned: ${record.assigned_to === userId ? 'You' : record.assigned_to ?? 'Unassigned'}` : `Owner: ${record.owner_id === userId ? 'You' : record.owner_id}. Committed to: ${record.committed_to ?? 'Not set'}`}</p>
            {isTask(record) && record.completed_at ? <p className="meta">Completed: {formatDailyTime(record.completed_at, timezone)}</p> : !isTask(record) && record.fulfilled_at ? <p className="meta">Fulfilled: {formatDailyTime(record.fulfilled_at, timezone)}</p> : null}
            <Link className="btn btn-secondary" to={`/work?${new URLSearchParams({ [kind === 'task' ? 'task_id' : 'commitment_id']: record.id })}`} aria-label={`Open ${kind} ${record.title}`}>Open {kind}</Link>
          </div>
        </li>)}
      </ul>
      <div><Link className="btn btn-secondary" to="/work">Manage all {label.toLowerCase()}</Link></div>
    </section>
  )
}
