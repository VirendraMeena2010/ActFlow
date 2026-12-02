import { useEffect, useRef, useState } from 'react'

import { ApiRequestError } from '../../services/api'
import { commitmentClient, taskClient } from '../../services/workClient'
import type { CommitmentState, TaskState, WorkKind, WorkRecord } from '../../types/work'
import { WorkForm } from './WorkForm'
import { WorkLinks } from './WorkLinks'
import { COMMITMENT_STATE_LABELS, formatWorkTime, isTask, isTerminal, PRIORITY_LABELS, TASK_STATE_LABELS, workErrorMessage } from './presentation'

interface WorkDetailProps {
  kind: WorkKind
  recordId: string
  userId: string
  organizationId: string
  workspaceId: string
  organizationName: string
  workspaceName: string
  refresh: number
  onChanged: (record: WorkRecord | null, message: string) => void
  onInspect: (kind: WorkKind, id: string) => void
  onActionStart: () => void
}

export function WorkDetail(props: WorkDetailProps) {
  const { kind, recordId, workspaceId, userId, refresh, onChanged, onInspect, onActionStart } = props
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState<{ key: string; record: WorkRecord | null; error: string | null } | null>(null)
  const [editor, setEditor] = useState(false)
  const [targetStatus, setTargetStatus] = useState<TaskState | CommitmentState | ''>('')
  const [statusReview, setStatusReview] = useState<{ status: TaskState | CommitmentState; version: number } | null>(null)
  const [archiveReview, setArchiveReview] = useState<{ title: string; version: number } | null>(null)
  const [archiveAcknowledged, setArchiveAcknowledged] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [conflicted, setConflicted] = useState(false)
  const request = useRef<AbortController | null>(null)
  const mounted = useRef(false)
  const requestKey = `${kind}:${recordId}:${workspaceId}:${refresh}:${retry}`
  const loading = result?.key !== requestKey
  const record = loading ? null : result.record
  const error = actionError ?? (loading ? null : result.error)
  const states = kind === 'task' ? TASK_STATE_LABELS : COMMITMENT_STATE_LABELS

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; request.current?.abort() }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    const request = kind === 'task' ? taskClient.get(recordId, workspaceId, controller.signal) : commitmentClient.get(recordId, workspaceId, controller.signal)
    request.then((record) => { if (!controller.signal.aborted) setResult({ key: requestKey, record, error: null }) })
      .catch((err) => { if (!controller.signal.aborted) setResult({ key: requestKey, record: null, error: workErrorMessage(err) }) })
    return () => controller.abort()
  }, [kind, recordId, workspaceId, requestKey])

  function refreshRecord() {
    onActionStart()
    setEditor(false)
    setTargetStatus('')
    setStatusReview(null)
    setArchiveReview(null)
    setArchiveAcknowledged(false)
    setActionError(null)
    setConflicted(false)
    setRetry((value) => value + 1)
  }

  async function confirmAction(action: 'status' | 'archive') {
    if (!record || request.current || conflicted) return
    if (action === 'archive' && (!record.can_edit || !archiveReview || !archiveAcknowledged || archiveReview.version !== record.version_number)) return
    if (action === 'status' && (!record.can_change_status || isTerminal(record) || !statusReview)) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setActionError(null)
    try {
      if (action === 'archive') {
        if (isTask(record)) await taskClient.archive(record.id, workspaceId, archiveReview!.version, controller.signal)
        else await commitmentClient.archive(record.id, workspaceId, archiveReview!.version, controller.signal)
        if (mounted.current && !controller.signal.aborted) onChanged(null, `${kind === 'task' ? 'Task' : 'Commitment'} archived. Related records remain intact and their lifecycle states are unchanged; links were removed.`)
      } else if (statusReview) {
        const updated = isTask(record)
          ? await taskClient.update(record.id, workspaceId, { expected_version: statusReview.version, status: statusReview.status as TaskState }, controller.signal)
          : await commitmentClient.update(record.id, workspaceId, { expected_version: statusReview.version, status: statusReview.status as CommitmentState }, controller.signal)
        if (!mounted.current || controller.signal.aborted) return
        refreshRecord()
        onChanged(updated, isTask(updated)
          ? `Task marked ${TASK_STATE_LABELS[updated.status].toLowerCase()}. Any linked commitment's status is unchanged.`
          : `Commitment marked ${COMMITMENT_STATE_LABELS[updated.status].toLowerCase()} by your explicit action. Related task states are unchanged.`)
      }
    } catch (err) {
      if (!mounted.current || controller.signal.aborted) return
      setActionError(workErrorMessage(err))
      if (err instanceof ApiRequestError && err.status === 409) setConflicted(true)
    } finally {
      if (request.current === controller) request.current = null
      if (mounted.current && !controller.signal.aborted) setBusy(false)
    }
  }

  return (
    <section className="stack" aria-label={`${kind === 'task' ? 'Task' : 'Commitment'} details`}>
      <div className="card stack">
        <div className="inline-actions"><h2>{kind === 'task' ? 'Task details' : 'Commitment details'}</h2><button type="button" className="btn btn-secondary" onClick={refreshRecord} disabled={loading || busy}>Refresh {kind}</button></div>
        {loading ? <p className="muted" role="status">Loading {kind} details...</p> : null}
        {error ? <p className="alert" role="alert">{error}</p> : null}
        {record ? <>
          <h3>{record.title}</h3><p className="work-content">{record.description ?? 'No description'}</p>
          {record.is_overdue ? <p className="alert">Overdue, as reported by the backend. Overdue is not a separate lifecycle state.</p> : null}
          <dl className="work-metadata">
            <dt>Status</dt><dd>{isTask(record) ? TASK_STATE_LABELS[record.status] : COMMITMENT_STATE_LABELS[record.status]}</dd>
            <dt>Priority</dt><dd>{PRIORITY_LABELS[record.priority]}</dd>
            <dt>Due date</dt><dd>{formatWorkTime(record.due_at)}</dd>
            <dt>{isTask(record) ? 'Assigned to' : 'Responsible owner'}</dt><dd>{isTask(record) ? record.assigned_to === userId ? 'You' : record.assigned_to ?? 'Unassigned' : record.owner_id === userId ? 'You' : record.owner_id}</dd>
            {isTask(record) ? <><dt>Scheduled date</dt><dd>{formatWorkTime(record.scheduled_at)}</dd><dt>Completed at</dt><dd>{formatWorkTime(record.completed_at)}</dd><dt>Related commitment</dt><dd>{record.commitment_id ?? 'None'}</dd></>
              : <><dt>Committed to</dt><dd>{record.committed_to ?? 'None'}</dd><dt>Fulfilled at</dt><dd>{formatWorkTime(record.fulfilled_at)}</dd></>}
            <dt>Source</dt><dd>{record.source_type === 'conversation' ? 'Conversation message' : 'Manual user input'}</dd>
            <dt>Source reference</dt><dd><code>{record.source_reference ?? 'None'}</code></dd>
            <dt>Created by</dt><dd>{record.created_by === userId ? 'You' : record.created_by}</dd>
            <dt>Created</dt><dd>{formatWorkTime(record.created_at)}</dd><dt>Updated</dt><dd>{formatWorkTime(record.updated_at)}</dd>
            <dt>Organization</dt><dd><code>{record.organization_id}</code></dd><dt>Workspace</dt><dd><code>{record.workspace_id}</code></dd>
            <dt>Version</dt><dd>{record.version_number}</dd>
          </dl>
          <p className="meta">Dates are displayed in your browser timezone. {isTask(record) ? 'Task completion never fulfills a commitment.' : 'Commitment fulfillment never completes related tasks.'}</p>
          {isTask(record) && record.commitment_id ? <button type="button" className="btn btn-secondary" onClick={() => onInspect('commitment', record.commitment_id!)}>Inspect linked commitment</button> : null}
          {record.can_edit ? <div className="inline-actions">
             <button type="button" className="btn btn-secondary" disabled={busy || conflicted || editor || !!statusReview || !!archiveReview} onClick={() => { onActionStart(); setEditor(true) }}>Update {kind}</button>
             <button type="button" className="btn btn-danger" disabled={busy || conflicted || editor || !!statusReview || !!archiveReview} onClick={() => { onActionStart(); setArchiveReview({ title: record.title, version: record.version_number }); setArchiveAcknowledged(false) }}>Archive {kind}</button>
          </div> : <p className="meta">{record.can_change_status ? 'You have status-only access. Only management rights allow field updates, archiving, or links.' : 'This record is read-only for you.'}</p>}
          {isTerminal(record) ? <p className="meta">This is a terminal state and cannot be reopened through ordinary status changes.</p> : record.can_change_status ? <section className="stack" aria-label={`${kind} status controls`}>
             <label>Next {kind} status<select value={targetStatus} onChange={(event) => setTargetStatus(event.target.value as TaskState | CommitmentState | '')} disabled={busy || conflicted || editor || !!statusReview || !!archiveReview}><option value="">Choose an explicit next state</option>{Object.entries(states).filter(([value]) => value !== record.status).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
             <button type="button" className="btn btn-secondary" disabled={!targetStatus || targetStatus === record.status || busy || conflicted || editor || !!statusReview || !!archiveReview} onClick={() => { if (targetStatus) { onActionStart(); setStatusReview({ status: targetStatus, version: record.version_number }) } }}>Review {kind} status change</button>
          </section> : null}
          {statusReview ? <section className="stack" aria-label={`Review ${kind} status change`}>
            <h3>Review this status change</h3><p>{record.title}: {record.status} to {statusReview.status}. Expected version {statusReview.version}.</p>
            <p className="meta">{kind === 'task' ? 'This changes only the task. It does not fulfill or cancel its commitment.' : 'This changes only the commitment. It does not complete or cancel its tasks.'}</p>
            <div className="inline-actions"><button type="button" className="btn" disabled={busy || conflicted || !record.can_change_status || isTerminal(record)} onClick={() => void confirmAction('status')}>{busy ? 'Updating status...' : statusReview.status === 'fulfilled' ? 'Confirm commitment fulfillment' : statusReview.status === 'completed' ? 'Confirm task completion' : `Confirm ${kind} status change`}</button><button type="button" className="btn btn-secondary" disabled={busy} onClick={() => setStatusReview(null)}>Cancel status change</button></div>
          </section> : null}
          {archiveReview ? <section className="alert stack" aria-label={`Confirm ${kind} archive`}>
             <h3>Archive this {kind}?</h3><p>Archive {archiveReview.title} (version {archiveReview.version}) and remove its links. It disappears from normal lists. Related {kind === 'task' ? 'commitments' : 'tasks'} and their states remain unchanged. Conversation history is not deleted.</p>
             {archiveReview.version !== record.version_number ? <p className="alert" role="alert">This record changed after your review. Refresh and review its new version before archiving.</p> : null}
            <label className="checkbox-label"><input type="checkbox" checked={archiveAcknowledged} onChange={(event) => setArchiveAcknowledged(event.target.checked)} disabled={!record.can_edit || busy || conflicted} />I understand this archives only this {kind} and removes its links.</label>
             <div className="inline-actions"><button type="button" className="btn btn-danger" disabled={!record.can_edit || !archiveAcknowledged || busy || conflicted || archiveReview.version !== record.version_number} onClick={() => void confirmAction('archive')}>{busy ? 'Archiving...' : `Confirm ${kind} archive`}</button><button type="button" className="btn btn-secondary" disabled={busy} onClick={() => { setArchiveReview(null); setArchiveAcknowledged(false) }}>Cancel archive</button></div>
          </section> : null}
        </> : null}
      </div>
      {editor && record ? <WorkForm {...props} record={record} onCancel={() => setEditor(false)} onRefresh={refreshRecord} onSaved={(updated) => { refreshRecord(); onChanged(updated, `${kind === 'task' ? 'Task' : 'Commitment'} updated after your review. Status and related records were not changed.`) }} /> : null}
      {record && !isTask(record) && !editor && !statusReview && !archiveReview ? <WorkLinks key={`${record.id}:${record.version_number}`} commitment={record} workspaceId={workspaceId} onInspectTask={(id) => onInspect('task', id)} onRefresh={refreshRecord} onActionStart={onActionStart} onChanged={(message) => onChanged(record, message)} /> : null}
    </section>
  )
}
