import { useEffect, useRef, useState } from 'react'

import { ApiRequestError } from '../../services/api'
import { commitmentClient, taskClient } from '../../services/workClient'
import { useOrg } from '../../state/orgContext'
import type { CommitmentUpdateInput, Priority, TaskUpdateInput, WorkKind, WorkRecord } from '../../types/work'
import { formatWorkTime, isTask, PRIORITY_LABELS, workDateTimeToIso, workErrorMessage, workLocalDateTime } from './presentation'

export interface WorkFormProps {
  kind: WorkKind
  userId: string
  organizationId: string
  workspaceId: string
  organizationName: string
  workspaceName: string
  record?: WorkRecord
  sourceMessage?: { id: string; content: string }
  onSaved: (record: WorkRecord) => void
  onCancel: () => void
  onRefresh?: () => void
}

interface WorkReview {
  title: string
  description: string | null
  priority: Priority
  responsible: string | null
  dueAt: string | null
  dueChanged: boolean
  scheduledAt: string | null
  scheduledChanged: boolean
  committedTo: string | null
}

export function WorkForm(props: WorkFormProps) {
  if (props.record && !props.record.can_edit) return (
    <section className="card stack work-controls" aria-label={`Read-only ${props.kind}`}>
      <p className="muted">Management access is unavailable for this record. Permitted status actions remain in the record details.</p>
      <button type="button" className="btn btn-secondary" onClick={props.onCancel}>Close work form</button>
    </section>
  )
  const key = `${props.userId}:${props.organizationId}:${props.workspaceId}:${props.kind}:${props.record?.id}:${props.record?.version_number}:${props.sourceMessage?.id}`
  return <WorkFormSession key={key} {...props} />
}

function WorkFormSession({ kind, userId, organizationId, workspaceId, organizationName, workspaceName, record, sourceMessage, onSaved, onCancel, onRefresh }: WorkFormProps) {
  const org = useOrg()
  const [title, setTitle] = useState(record?.title ?? '')
  const [description, setDescription] = useState(record?.description ?? sourceMessage?.content ?? '')
  const [priority, setPriority] = useState<Priority>(record?.priority ?? 'medium')
  const initialResponsible = record ? isTask(record) ? record.assigned_to : record.owner_id : kind === 'task' ? null : userId
  const [responsible, setResponsible] = useState(initialResponsible ?? '')
  const [due, setDue] = useState(workLocalDateTime(record?.due_at ?? null))
  const [scheduled, setScheduled] = useState(workLocalDateTime(record && isTask(record) ? record.scheduled_at : null))
  const [committedTo, setCommittedTo] = useState(record && !isTask(record) ? record.committed_to ?? '' : '')
  const [review, setReview] = useState<WorkReview | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [conflicted, setConflicted] = useState(false)
  const request = useRef<AbortController | null>(null)
  const mounted = useRef(false)
  const members = org.workspaceMembers.filter((member) => member.organization_id === organizationId && member.workspace_id === workspaceId && member.role === 'member' && member.status === 'active')
  const candidateIds = new Set(members.map((member) => member.user_id))
  const reviewedResponsibleValid = !review?.responsible || (!!record && review.responsible === initialResponsible) || candidateIds.has(review.responsible)
  const label = record ? `Update ${kind}` : `Create ${kind}`

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; request.current?.abort() }
  }, [])

  function handleReview(event: React.FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      const trimmedTitle = title.trim()
      const trimmedDescription = description.trim() || null
      const stakeholder = committedTo.trim() || null
      if (!trimmedTitle || trimmedTitle.length > 255) throw new Error('Title must contain 1 to 255 characters.')
      if (description.length > 4000) throw new Error('Description must be 4000 characters or fewer.')
      if (committedTo.length > 240) throw new Error('Committed to must be 240 characters or fewer.')
      if (kind === 'commitment' && !responsible) throw new Error('Choose the responsible commitment owner.')
      if (responsible && (org.workspaceMembersLoading || (!record || responsible !== initialResponsible) && !candidateIds.has(responsible))) throw new Error('Choose an authorized active member of this workspace.')
      const dueChanged = !record || due !== workLocalDateTime(record.due_at)
      const scheduledChanged = !record || !isTask(record) || scheduled !== workLocalDateTime(record.scheduled_at)
      const dueAt = !dueChanged && record ? record.due_at : workDateTimeToIso(due)
      const scheduledAt = kind === 'task' ? !scheduledChanged && record && isTask(record) ? record.scheduled_at : workDateTimeToIso(scheduled) : null
      if (record && trimmedTitle === record.title && trimmedDescription === record.description && priority === record.priority && (responsible || null) === initialResponsible && !dueChanged &&
        (isTask(record) ? !scheduledChanged : stakeholder === record.committed_to)) {
        throw new Error('Change a supported field before reviewing an update.')
      }
      setReview({ title: trimmedTitle, description: trimmedDescription, priority, responsible: responsible || null, dueAt, dueChanged, scheduledAt, scheduledChanged, committedTo: stakeholder })
    } catch (err) { setError(workErrorMessage(err)) }
  }

  async function save() {
    if (!review || conflicted || request.current || !reviewedResponsibleValid || (!!review.responsible && org.workspaceMembersLoading) || (record && !record.can_edit)) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setError(null)
    try {
      let saved: WorkRecord
      if (!record) {
        const common = { workspace_id: workspaceId, title: review.title, description: review.description, priority: review.priority, due_at: review.dueAt, ...(sourceMessage ? { source_message_id: sourceMessage.id } : {}) }
        saved = kind === 'task'
          ? await taskClient.create({ ...common, assigned_to: review.responsible, scheduled_at: review.scheduledAt }, controller.signal)
          : await commitmentClient.create({ ...common, owner_id: review.responsible!, committed_to: review.committedTo }, controller.signal)
      } else {
        const common: Pick<TaskUpdateInput, 'expected_version' | 'title' | 'description' | 'priority' | 'due_at'> = { expected_version: record.version_number }
        if (review.title !== record.title) common.title = review.title
        if (review.description !== record.description) common.description = review.description
        if (review.priority !== record.priority) common.priority = review.priority
        if (review.dueChanged) common.due_at = review.dueAt
        if (kind === 'task' && isTask(record)) {
          const payload: TaskUpdateInput = { ...common }
          if (review.responsible !== record.assigned_to) payload.assigned_to = review.responsible
          if (review.scheduledChanged) payload.scheduled_at = review.scheduledAt
          saved = await taskClient.update(record.id, workspaceId, payload, controller.signal)
        } else if (kind === 'commitment' && !isTask(record)) {
          const payload: CommitmentUpdateInput = { ...common }
          if (review.responsible !== record.owner_id) payload.owner_id = review.responsible!
          if (review.committedTo !== record.committed_to) payload.committed_to = review.committedTo
          saved = await commitmentClient.update(record.id, workspaceId, payload, controller.signal)
        } else throw new Error('Refresh the selected work record before updating it.')
      }
      if (mounted.current && !controller.signal.aborted) onSaved(saved)
    } catch (err) {
      if (!mounted.current || controller.signal.aborted) return
      setError(workErrorMessage(err, !record))
      if (record && err instanceof ApiRequestError && err.status === 409) setConflicted(true)
    } finally {
      if (request.current === controller) request.current = null
      if (mounted.current && !controller.signal.aborted) setBusy(false)
    }
  }

  return (
    <section className="card stack work-controls" aria-label={label}>
      <h2>{label}</h2>
      <p className="muted">{record ? 'Review supported field changes. This form does not change status or related records.' : 'Confirming creates this record in this workspace. Tentative language is not automatically a promise; tasks and commitments are never inferred or saved automatically.'}</p>
      <p className="meta">Organization: {organizationName}. Workspace: {workspaceName}. Work records are visible to authorized workspace members.</p>
      {sourceMessage ? <p className="meta">Source: your own completed user message. The original description is offered for review only. Enter the title, dates, and stakeholder yourself.</p> : null}
      {error ? <p className="alert" role="alert">{error}</p> : null}
      {conflicted && onRefresh ? <button type="button" className="btn btn-secondary" onClick={onRefresh}>Refresh record and discard this draft</button> : null}
      {!review ? (
        <form className="form-row" aria-label={label} onSubmit={handleReview}>
          <fieldset className="stack" disabled={busy || conflicted || !!record && !record.can_edit}>
            <label>Title<input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={255} required /></label>
            <label>Description (optional)<textarea value={description} onChange={(event) => setDescription(event.target.value)} rows={4} maxLength={4000} /></label>
            <div className="grid-2">
              <label>Priority<select value={priority} onChange={(event) => setPriority(event.target.value as Priority)}>{Object.entries(PRIORITY_LABELS).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
              <label>{kind === 'task' ? 'Assigned to' : 'Responsible owner'}
                 <select value={responsible} onChange={(event) => setResponsible(event.target.value)} disabled={org.workspaceMembersLoading} required={kind === 'commitment'}>
                  {kind === 'task' ? <option value="">Unassigned</option> : null}
                  {[...candidateIds].map((id) => <option key={id} value={id}>{id === userId ? `You (${id})` : id}</option>)}
                  {responsible && !candidateIds.has(responsible) ? <option value={responsible} disabled>{responsible} (not in the active member list)</option> : null}
                </select>
              </label>
              <label>Due date (optional, browser timezone)<input type="datetime-local" value={due} onChange={(event) => setDue(event.target.value)} step={60} /></label>
              {kind === 'task' ? <label>Scheduled date (optional, browser timezone)<input type="datetime-local" value={scheduled} onChange={(event) => setScheduled(event.target.value)} step={60} /></label>
                : <label>Committed to (optional)<input value={committedTo} onChange={(event) => setCommittedTo(event.target.value)} maxLength={240} /></label>}
            </div>
            {org.workspaceMembersLoading ? <p className="meta" role="status">Loading authorized workspace members...</p> : null}
            <p className="meta">Only active employees assigned to this workspace are offered for new responsibilities. Dates use your browser timezone; no deadlines are parsed from source text or invented.</p>
            <div className="inline-actions"><button type="submit">Review {kind}</button><button type="button" className="btn btn-secondary" onClick={onCancel}>Cancel</button></div>
          </fieldset>
        </form>
      ) : (
        <section className="stack" aria-label={`Review ${kind}`}>
          <h3>Review before confirming</h3>
          <dl className="work-metadata">
            <dt>Record type</dt><dd>{kind === 'task' ? 'Task: actionable work' : 'Commitment: obligation or expected outcome'}</dd>
            <dt>Title</dt><dd>{review.title}</dd>
            <dt>Priority</dt><dd>{PRIORITY_LABELS[review.priority]}</dd>
            <dt>{kind === 'task' ? 'Assigned to' : 'Responsible owner'}</dt><dd>{review.responsible === userId ? `You (${userId})` : review.responsible ?? 'Unassigned'}</dd>
            <dt>Due date</dt><dd>{review.dueAt ? `${formatWorkTime(review.dueAt)} (${review.dueAt})` : 'None, not inferred'}</dd>
            {kind === 'task' ? <><dt>Scheduled date</dt><dd>{review.scheduledAt ? `${formatWorkTime(review.scheduledAt)} (${review.scheduledAt})` : 'None'}</dd></> : <><dt>Committed to</dt><dd>{review.committedTo ?? 'None, not inferred'}</dd></>}
            {record ? <><dt>Expected version</dt><dd>{record.version_number}</dd></> : <><dt>Initial state</dt><dd>Pending</dd></>}
          </dl>
          <p className="work-content">{review.description ?? 'No description'}</p>
          <p className="meta">{kind === 'task' ? 'Completing a task never fulfills a commitment. Linking requires a separate explicit action.' : 'Creating a commitment explicitly confirms this obligation. Fulfillment is a separate action and never completes its tasks.'}</p>
          <div className="inline-actions">
             <button type="button" className="btn" onClick={() => void save()} disabled={busy || conflicted || !reviewedResponsibleValid || (!!review.responsible && org.workspaceMembersLoading)}>{busy ? `Saving ${kind}...` : record ? `Confirm ${kind} update` : `Confirm and create ${kind}`}</button>
            <button type="button" className="btn btn-secondary" onClick={() => { setReview(null); setError(null) }} disabled={busy || conflicted}>Back to editing</button>
            <button type="button" className="btn btn-secondary" onClick={onCancel} disabled={busy}>Cancel</button>
          </div>
        </section>
      )}
    </section>
  )
}
