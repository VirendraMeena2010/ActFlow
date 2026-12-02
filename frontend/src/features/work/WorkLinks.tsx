import { useEffect, useRef, useState } from 'react'

import { ApiRequestError } from '../../services/api'
import { commitmentClient, taskClient } from '../../services/workClient'
import type { Commitment, Task } from '../../types/work'
import { COMMITMENT_STATE_LABELS, formatWorkTime, TASK_STATE_LABELS, workErrorMessage } from './presentation'

const PAGE_SIZE = 50

interface WorkLinksProps {
  commitment: Commitment
  workspaceId: string
  onChanged: (message: string) => void
  onInspectTask: (id: string) => void
  onRefresh: () => void
  onActionStart: () => void
}

export function WorkLinks({ commitment, workspaceId, onChanged, onInspectTask, onRefresh, onActionStart }: WorkLinksProps) {
  const [linkedOffset, setLinkedOffset] = useState(0)
  const [candidateOffset, setCandidateOffset] = useState(0)
  const [retry, setRetry] = useState(0)
  const [linkedResult, setLinkedResult] = useState<{ key: string; items: Task[]; total: number; error: string | null } | null>(null)
  const [candidateResult, setCandidateResult] = useState<{ key: string; items: Task[]; total: number; error: string | null } | null>(null)
  const [selectedTaskId, setSelectedTaskId] = useState('')
  const [review, setReview] = useState<{ action: 'link' | 'unlink'; task: Task } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [conflicted, setConflicted] = useState(false)
  const request = useRef<AbortController | null>(null)
  const mounted = useRef(false)
  const linkedKey = `${workspaceId}:${commitment.id}:${commitment.version_number}:${linkedOffset}:${retry}`
  const candidateKey = `${workspaceId}:${commitment.id}:${commitment.version_number}:${candidateOffset}:${retry}`
  const linkedLoading = linkedResult?.key !== linkedKey
  const candidateLoading = candidateResult?.key !== candidateKey
  const linkedTasks = linkedLoading ? [] : linkedResult.items
  const candidates = candidateLoading ? [] : candidateResult.items
  const candidate = candidates.find((task) => task.id === selectedTaskId)
  const candidateEligible = !!candidate?.can_edit && !candidate.commitment_id && candidate.workspace_id === workspaceId && candidate.organization_id === commitment.organization_id

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; request.current?.abort() }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    commitmentClient.listTasks(commitment.id, workspaceId, { limit: PAGE_SIZE, offset: linkedOffset }, controller.signal)
      .then((page) => { if (!controller.signal.aborted) setLinkedResult({ key: linkedKey, items: page.items, total: page.total, error: null }) })
      .catch((err) => { if (!controller.signal.aborted) setLinkedResult({ key: linkedKey, items: [], total: 0, error: workErrorMessage(err) }) })
    return () => controller.abort()
  }, [commitment.id, workspaceId, linkedOffset, linkedKey])

  useEffect(() => {
    if (!commitment.can_edit) return
    const controller = new AbortController()
    taskClient.list(workspaceId, { limit: PAGE_SIZE, offset: candidateOffset }, controller.signal)
      .then((page) => { if (!controller.signal.aborted) setCandidateResult({ key: candidateKey, items: page.items, total: page.total, error: null }) })
      .catch((err) => { if (!controller.signal.aborted) setCandidateResult({ key: candidateKey, items: [], total: 0, error: workErrorMessage(err) }) })
    return () => controller.abort()
  }, [commitment.can_edit, workspaceId, candidateOffset, candidateKey])

  async function confirmLinkChange() {
    if (!review || !commitment.can_edit || !review.task.can_edit || conflicted || request.current) return
    if (review.task.workspace_id !== workspaceId || review.task.organization_id !== commitment.organization_id) return
    if (review.action === 'link' && review.task.commitment_id || review.action === 'unlink' && review.task.commitment_id !== commitment.id) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setError(null)
    try {
      if (review.action === 'link') await commitmentClient.linkTask(commitment.id, workspaceId, { task_id: review.task.id, expected_version: commitment.version_number, expected_task_version: review.task.version_number }, controller.signal)
      else await commitmentClient.unlinkTask(commitment.id, review.task.id, workspaceId, commitment.version_number, review.task.version_number, controller.signal)
      if (mounted.current && !controller.signal.aborted) onChanged(review.action === 'link' ? 'Task linked explicitly. Both records were refreshed; neither lifecycle changed.' : 'Task unlinked explicitly. Both records were refreshed; neither lifecycle changed.')
    } catch (err) {
      if (!mounted.current || controller.signal.aborted) return
      setError(workErrorMessage(err))
      if (err instanceof ApiRequestError && err.status === 409) setConflicted(true)
    } finally {
      if (request.current === controller) request.current = null
      if (mounted.current && !controller.signal.aborted) setBusy(false)
    }
  }

  return (
    <section className="card stack" aria-label="Commitment task links">
      <h3>Supporting tasks</h3>
      <p className="muted">A task has at most one commitment. Completing any or all linked tasks does not fulfill this commitment. Fulfillment requires its own explicit status action.</p>
      {linkedLoading ? <p className="meta" role="status">Loading linked tasks...</p> : null}
      {!linkedLoading && linkedResult.error ? <div className="stack"><p className="alert" role="alert">{linkedResult.error}</p><button type="button" className="btn btn-secondary" onClick={() => setRetry((value) => value + 1)}>Retry linked tasks</button></div> : null}
      {!linkedLoading && !linkedResult.error && linkedTasks.length === 0 ? <p className="meta">No linked tasks on this page.</p> : null}
      <ul className="list" aria-label="Linked tasks">
        {linkedTasks.map((task) => <li className="list-item" key={task.id}><div>
          <strong>{task.title}</strong><p className="meta">{TASK_STATE_LABELS[task.status]}. Due: {formatWorkTime(task.due_at)}. Version {task.version_number}.</p>
          <div className="inline-actions">
            <button type="button" className="btn btn-secondary" onClick={() => onInspectTask(task.id)} aria-label={`Inspect linked task ${task.title}`}>Inspect task</button>
            {commitment.can_edit && task.can_edit ? <button type="button" className="btn btn-secondary" onClick={() => { onActionStart(); setReview({ action: 'unlink', task }); setError(null) }} disabled={busy || conflicted || !!review} aria-label={`Unlink task ${task.title}`}>Unlink task</button> : <span className="meta">Management rights on both records are required to unlink.</span>}
          </div>
        </div></li>)}
      </ul>
      <div className="inline-actions">
        <button type="button" className="btn btn-secondary" disabled={linkedLoading || linkedOffset === 0 || busy || !!review} onClick={() => setLinkedOffset(Math.max(0, linkedOffset - PAGE_SIZE))}>Previous linked tasks</button>
        <button type="button" className="btn btn-secondary" disabled={linkedLoading || !linkedResult || linkedOffset + PAGE_SIZE >= linkedResult.total || busy || !!review} onClick={() => setLinkedOffset(linkedOffset + PAGE_SIZE)}>Next linked tasks</button>
      </div>
      {commitment.can_edit ? <>
        <label>Task to link<select value={selectedTaskId} onChange={(event) => setSelectedTaskId(event.target.value)} disabled={candidateLoading || busy || conflicted || !!review}>
          <option value="">Choose an editable, unlinked task in this workspace</option>
          {candidates.map((task) => <option key={task.id} value={task.id} disabled={!task.can_edit || !!task.commitment_id || task.workspace_id !== workspaceId || task.organization_id !== commitment.organization_id}>{task.title}{task.commitment_id ? ' (already linked; explicitly unlink first)' : !task.can_edit ? ' (management rights required)' : ''}</option>)}
        </select></label>
        {candidateLoading ? <p className="meta" role="status">Loading link candidates...</p> : candidateResult.error ? <p className="alert" role="alert">{candidateResult.error}</p> : null}
        <div className="inline-actions">
          <button type="button" className="btn btn-secondary" disabled={candidateLoading || candidateOffset === 0 || busy || !!review} onClick={() => { setCandidateOffset(Math.max(0, candidateOffset - PAGE_SIZE)); setSelectedTaskId('') }}>Previous task candidates</button>
          <button type="button" className="btn btn-secondary" disabled={candidateLoading || !candidateResult || candidateOffset + PAGE_SIZE >= candidateResult.total || busy || !!review} onClick={() => { setCandidateOffset(candidateOffset + PAGE_SIZE); setSelectedTaskId('') }}>Next task candidates</button>
          <button type="button" className="btn" disabled={!candidateEligible || busy || conflicted || !!review} onClick={() => { if (candidate && candidateEligible) { onActionStart(); setReview({ action: 'link', task: candidate }); setError(null) } }}>Review task link</button>
          <button type="button" className="btn btn-secondary" disabled={busy} onClick={onRefresh}>Refresh linking records</button>
        </div>
      </> : null}
      {error ? <p className="alert" role="alert">{error}</p> : null}
      {review ? <section className="stack" aria-label={review.action === 'link' ? 'Review task link' : 'Review task unlink'}>
        <h3>{review.action === 'link' ? 'Confirm the relationship' : 'Confirm removal of the relationship'}</h3>
        <dl className="work-metadata">
          <dt>Task</dt><dd>{review.task.title} (<code>{review.task.id}</code>)</dd>
          <dt>Task state</dt><dd>{TASK_STATE_LABELS[review.task.status]}</dd>
          <dt>Task version</dt><dd>{review.task.version_number}</dd>
          <dt>Commitment</dt><dd>{commitment.title} (<code>{commitment.id}</code>)</dd>
          <dt>Commitment state</dt><dd>{COMMITMENT_STATE_LABELS[commitment.status]}</dd>
          <dt>Commitment version</dt><dd>{commitment.version_number}</dd>
        </dl>
        <p className="meta">Only this link changes. Neither record moves workspace or changes status. No existing link is replaced silently.</p>
        <div className="inline-actions">
          <button type="button" className="btn" onClick={() => void confirmLinkChange()} disabled={busy || conflicted}>{busy ? 'Updating link...' : review.action === 'link' ? 'Confirm task link' : 'Confirm task unlink'}</button>
          <button type="button" className="btn btn-secondary" onClick={() => setReview(null)} disabled={busy}>Cancel link change</button>
        </div>
      </section> : null}
    </section>
  )
}
