import { useEffect, useState } from 'react'

import { commitmentClient, taskClient } from '../../services/workClient'
import { useOrg } from '../../state/orgContext'
import type { CommitmentListOptions, CommitmentState, Priority, TaskListOptions, TaskState, WorkKind, WorkRecord, WorkSourceType } from '../../types/work'
import { COMMITMENT_STATE_LABELS, formatWorkTime, isTask, PRIORITY_LABELS, TASK_STATE_LABELS, workDateTimeToIso, workErrorMessage } from './presentation'

const PAGE_SIZE = 50

interface WorkListProps {
  kind: WorkKind
  userId: string
  organizationId: string
  workspaceId: string
  refresh: number
  selectedId: string | null
  onInspect: (record: WorkRecord) => void
}

export function WorkList({ kind, userId, organizationId, workspaceId, refresh, selectedId, onInspect }: WorkListProps) {
  const org = useOrg()
  const [status, setStatus] = useState<TaskState | CommitmentState | ''>('')
  const [priority, setPriority] = useState<Priority | ''>('')
  const [responsible, setResponsible] = useState('')
  const [dueBefore, setDueBefore] = useState('')
  const [dueAfter, setDueAfter] = useState('')
  const [relationId, setRelationId] = useState('')
  const [committedTo, setCommittedTo] = useState('')
  const [sourceType, setSourceType] = useState<WorkSourceType | ''>('')
  const [filters, setFilters] = useState<TaskListOptions | CommitmentListOptions>({})
  const [filterError, setFilterError] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState<{ key: string; items: WorkRecord[]; total: number; error: string | null } | null>(null)
  const requestKey = JSON.stringify([kind, workspaceId, filters, offset, refresh, retry])
  const loading = result?.key !== requestKey
  const items = loading ? [] : result.items
  const total = loading ? 0 : result.total
  const error = loading ? null : result.error
  const label = kind === 'task' ? 'Tasks' : 'Commitments'
  const states = kind === 'task' ? TASK_STATE_LABELS : COMMITMENT_STATE_LABELS
  const members = org.workspaceMembers.filter((member) => member.organization_id === organizationId && member.workspace_id === workspaceId && member.role === 'member' && member.status === 'active')

  useEffect(() => {
    const controller = new AbortController()
    const options = { ...filters, limit: PAGE_SIZE, offset }
    const request = kind === 'task'
      ? taskClient.list(workspaceId, options as TaskListOptions, controller.signal)
      : commitmentClient.list(workspaceId, options as CommitmentListOptions, controller.signal)
    request.then((page) => {
      if (controller.signal.aborted) return
      if (offset > 0 && page.total <= offset) { setOffset(Math.max(0, Math.ceil(page.total / PAGE_SIZE - 1) * PAGE_SIZE)); return }
      setResult({ key: requestKey, items: page.items, total: page.total, error: null })
    }).catch((err) => { if (!controller.signal.aborted) setResult({ key: requestKey, items: [], total: 0, error: workErrorMessage(err) }) })
    return () => controller.abort()
  }, [kind, workspaceId, filters, offset, requestKey])

  function applyFilters(event: React.FormEvent) {
    event.preventDefault()
    setFilterError(null)
    try {
      const before = workDateTimeToIso(dueBefore)
      const after = workDateTimeToIso(dueAfter)
      const common = { ...(priority ? { priority } : {}), ...(before ? { due_before: before } : {}), ...(after ? { due_after: after } : {}) }
      setFilters(kind === 'task'
        ? { ...common, ...(status ? { status: status as TaskState } : {}), ...(responsible ? { assigned_to: responsible } : {}), ...(relationId.trim() ? { commitment_id: relationId.trim() } : {}) }
        : { ...common, ...(status ? { status: status as CommitmentState } : {}), ...(responsible ? { owner_id: responsible } : {}), ...(relationId.trim() ? { task_id: relationId.trim() } : {}), ...(committedTo.trim() ? { committed_to: committedTo.trim() } : {}), ...(sourceType ? { source_type: sourceType } : {}) })
      setOffset(0)
    } catch (err) { setFilterError(workErrorMessage(err)) }
  }

  return (
    <section className="card stack" aria-label={`${label} records`} aria-busy={loading}>
      <div><h2>{label}</h2><p className="meta">{kind === 'task' ? 'Actionable work, not the obligation itself.' : 'Obligations and expected outcomes, fulfilled only explicitly.'}</p></div>
      <details>
        <summary>Filter {kind === 'task' ? 'tasks' : 'commitments'}</summary>
        <form className="form-row" aria-label={`Filter ${label.toLowerCase()}`} onSubmit={applyFilters}>
          <div className="grid-2">
            <label>{kind === 'task' ? 'Task status filter' : 'Commitment status filter'}<select value={status} onChange={(event) => setStatus(event.target.value as TaskState | CommitmentState | '')}><option value="">All non-archived states</option>{Object.entries(states).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
            <label>{kind === 'task' ? 'Task priority filter' : 'Commitment priority filter'}<select value={priority} onChange={(event) => setPriority(event.target.value as Priority | '')}><option value="">All priorities</option>{Object.entries(PRIORITY_LABELS).map(([value, name]) => <option key={value} value={value}>{name}</option>)}</select></label>
            <label>{kind === 'task' ? 'Task assignee filter' : 'Commitment owner filter'}<select value={responsible} onChange={(event) => setResponsible(event.target.value)} disabled={org.workspaceMembersLoading}><option value="">{kind === 'task' ? 'All members and unassigned' : 'All owners'}</option>{members.map((member) => <option key={member.id} value={member.user_id}>{member.user_id === userId ? `You (${userId})` : member.user_id}</option>)}</select></label>
            <label>{kind === 'task' ? 'Related commitment ID filter' : 'Related task ID filter'}<input value={relationId} onChange={(event) => setRelationId(event.target.value)} /></label>
            <label>{kind === 'task' ? 'Task due before (browser timezone)' : 'Commitment due before (browser timezone)'}<input type="datetime-local" value={dueBefore} onChange={(event) => setDueBefore(event.target.value)} step={60} /></label>
            <label>{kind === 'task' ? 'Task due after (browser timezone)' : 'Commitment due after (browser timezone)'}<input type="datetime-local" value={dueAfter} onChange={(event) => setDueAfter(event.target.value)} step={60} /></label>
            {kind === 'commitment' ? <>
              <label>Committed to filter<input value={committedTo} onChange={(event) => setCommittedTo(event.target.value)} maxLength={240} /></label>
              <label>Commitment source filter<select value={sourceType} onChange={(event) => setSourceType(event.target.value as WorkSourceType | '')}><option value="">All sources</option><option value="user_input">Manual user input</option><option value="conversation">Conversation message</option></select></label>
            </> : null}
          </div>
          {filterError ? <p className="alert" role="alert">{filterError}</p> : null}
          <div className="inline-actions">
            <button type="submit">Apply {kind} filters</button>
            <button type="button" className="btn btn-secondary" onClick={() => { setStatus(''); setPriority(''); setResponsible(''); setDueBefore(''); setDueAfter(''); setRelationId(''); setCommittedTo(''); setSourceType(''); setFilters({}); setOffset(0); setFilterError(null) }}>Clear {kind} filters</button>
          </div>
        </form>
      </details>
      {loading ? <p className="muted" role="status">Loading {label.toLowerCase()}...</p> : null}
      {error ? <div className="stack"><p className="alert" role="alert">{error}</p><button type="button" className="btn btn-secondary" onClick={() => setRetry((value) => value + 1)}>Retry loading {label.toLowerCase()}</button></div> : null}
      {!loading && !error && items.length === 0 ? <p className="muted">No {label.toLowerCase()} match these filters. Create a record or change the filters.</p> : null}
      {!loading && !error ? <p className="meta">{total ? `${offset + 1}-${Math.min(offset + items.length, total)} of ${total} ${label.toLowerCase()}.` : `0 ${label.toLowerCase()}.`}</p> : null}
      <ul className="list" aria-label={label}>
        {items.map((record) => <li key={record.id} className={`list-item ${record.id === selectedId ? 'active' : ''}`}>
          <div>
            <strong>{record.title}</strong>
            <p className="meta">{isTask(record) ? TASK_STATE_LABELS[record.status] : COMMITMENT_STATE_LABELS[record.status]} / {PRIORITY_LABELS[record.priority]} priority{record.is_overdue ? ' / Overdue' : ''}</p>
            <p className="meta">Due: {formatWorkTime(record.due_at)}. {isTask(record) ? `Assigned: ${record.assigned_to === userId ? 'You' : record.assigned_to ?? 'Unassigned'}` : `Owner: ${record.owner_id === userId ? 'You' : record.owner_id}`}</p>
            <p className="meta">Source: {record.source_type === 'conversation' ? 'Conversation message' : 'Manual user input'}.{isTask(record) && record.commitment_id ? ` Linked commitment: ${record.commitment_id}` : ''}{!isTask(record) && record.committed_to ? ` Committed to: ${record.committed_to}` : ''}</p>
            <button type="button" className="btn btn-secondary" onClick={() => onInspect(record)} aria-label={`Inspect ${kind} ${record.title}`}>Inspect {kind}</button>
          </div>
        </li>)}
      </ul>
      <div className="inline-actions" aria-label={`${label} pagination`}>
        <button type="button" className="btn btn-secondary" disabled={loading || offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous {kind} page</button>
        <button type="button" className="btn btn-secondary" disabled={loading || !!error || offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next {kind} page</button>
      </div>
    </section>
  )
}
