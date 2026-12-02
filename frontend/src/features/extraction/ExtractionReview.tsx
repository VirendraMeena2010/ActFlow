import { useEffect, useRef, useState } from 'react'

import { ApiRequestError } from '../../services/api'
import { extractionClient } from '../../services/extractionClient'
import type { ExtractionKind, ExtractionSuggestion, SuggestionEditRequest } from '../../types/extraction'
import { EXTRACTION_KIND_LABELS, EXTRACTION_STATUS_LABELS } from '../../types/extraction'
import { workDateTimeToIso, workErrorMessage, workLocalDateTime } from '../work/presentation'

interface ExtractionReviewProps {
  conversationId: string
  userId: string
  organizationId: string
  workspaceId: string
  organizationName: string
  workspaceName: string
  timezone: string
  candidateIds: string[]
  candidatesLoading?: boolean
  onWorkCreated: (record: { kind: ExtractionKind; id: string }) => void
}

interface SuggestionDraft {
  version: number
  title: string
  description: string
  priority: ExtractionSuggestion['proposed_priority']
  due: string
  responsible: string
  committedTo: string
}

export function ExtractionReview(props: ExtractionReviewProps) {
  return <ExtractionSession key={`${props.userId}:${props.organizationId}:${props.workspaceId}:${props.conversationId}`} {...props} />
}

function ExtractionSession({ conversationId, userId, organizationId, workspaceId, organizationName, workspaceName, timezone, candidateIds, candidatesLoading = false, onWorkCreated }: ExtractionReviewProps) {
  const [suggestions, setSuggestions] = useState<ExtractionSuggestion[]>([])
  const [loading, setLoading] = useState(true)
  const [extracting, setExtracting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editId, setEditId] = useState<string | null>(null)
  const [drafts, setDrafts] = useState<Record<string, SuggestionDraft>>({})
  const [review, setReview] = useState<{ id: string; kind: ExtractionKind; payload: SuggestionEditRequest } | null>(null)
  const [busyIds, setBusyIds] = useState<Set<string>>(new Set())
  const [conflictedIds, setConflictedIds] = useState<Set<string>>(new Set())
  const [revision, setRevision] = useState(0)
  const mounted = useRef(false)
  const listRequest = useRef<AbortController | null>(null)
  const extractRequest = useRef<AbortController | null>(null)
  const actions = useRef(new Map<string, AbortController>())
  const authorized = (item: ExtractionSuggestion) => item.organization_id === organizationId && item.workspace_id === workspaceId && item.conversation_id === conversationId
  const reviewedResponsible = review?.kind === 'task' ? review.payload.assigned_to : review?.payload.owner_id
  const reviewPermitted = !candidatesLoading && (reviewedResponsible ? candidateIds.includes(reviewedResponsible) : review?.kind === 'task')

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; listRequest.current?.abort(); extractRequest.current?.abort(); actions.current.forEach((controller) => controller.abort()) }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    listRequest.current = controller
    setLoading(true); setError(null); setDrafts({}); setEditId(null); setReview(null); setConflictedIds(new Set())
    extractionClient.list(conversationId, controller.signal).then((items) => {
      if (mounted.current && !controller.signal.aborted) setSuggestions(items.filter(authorized))
    }).catch((err) => { if (mounted.current && !controller.signal.aborted) setError(workErrorMessage(err)) })
      .finally(() => { if (mounted.current && !controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [conversationId, organizationId, workspaceId, revision])

  async function extract() {
    if (extractRequest.current || actions.current.size || review) return
    const controller = new AbortController()
    extractRequest.current = controller
    listRequest.current?.abort()
    setLoading(false); setExtracting(true); setError(null); setDrafts({}); setEditId(null)
    try {
      const result = await extractionClient.extract(conversationId, controller.signal)
      if (mounted.current && !controller.signal.aborted) { setSuggestions(result.suggestions.filter(authorized)); setConflictedIds(new Set()) }
    } catch (err) { if (mounted.current && !controller.signal.aborted) setError(workErrorMessage(err)) }
    finally { if (extractRequest.current === controller) extractRequest.current = null; if (mounted.current && !controller.signal.aborted) setExtracting(false) }
  }

  function draftFor(suggestion: ExtractionSuggestion): SuggestionDraft {
    return drafts[suggestion.id] ?? {
      version: suggestion.version_number, title: suggestion.proposed_title, description: suggestion.proposed_description ?? '', priority: suggestion.proposed_priority,
      due: workLocalDateTime(suggestion.proposed_due_at), responsible: suggestion.kind === 'task' ? suggestion.proposed_assigned_to ?? '' : suggestion.proposed_owner_id ?? (candidateIds.includes(userId) ? userId : ''), committedTo: suggestion.proposed_committed_to ?? '',
    }
  }

  function reviewApproval(suggestion: ExtractionSuggestion) {
    if (conflictedIds.has(suggestion.id) || candidatesLoading) return
    setError(null)
    try {
      const draft = draftFor(suggestion)
      if (!draft.title.trim() || draft.title.trim().length > 255) throw new Error('Review a title of 1 to 255 characters.')
      if (draft.description.length > 4000 || draft.committedTo.length > 240) throw new Error('The description or committed-to value exceeds the supported length.')
      if (draft.responsible && !candidateIds.includes(draft.responsible) || suggestion.kind === 'commitment' && !draft.responsible) throw new Error('Choose an authorized active employee in this workspace before approval.')
      const dueAt = draft.due === workLocalDateTime(suggestion.proposed_due_at) ? suggestion.proposed_due_at : workDateTimeToIso(draft.due)
      const payload: SuggestionEditRequest = { expected_version: draft.version, title: draft.title.trim(), description: draft.description.trim() || null, priority: draft.priority, due_at: dueAt, ...(suggestion.kind === 'task' ? { assigned_to: draft.responsible || null } : { owner_id: draft.responsible, committed_to: draft.committedTo.trim() || null }) }
      setReview({ id: suggestion.id, kind: suggestion.kind, payload })
    } catch (err) { setError(workErrorMessage(err)) }
  }

  async function decide(suggestion: ExtractionSuggestion, action: 'approve' | 'reject' | 'dismiss') {
    if (actions.current.has(suggestion.id) || conflictedIds.has(suggestion.id)) return
    if (action === 'approve' && (!reviewPermitted || !review || review.id !== suggestion.id || review.payload.expected_version !== suggestion.version_number)) { setError('This suggestion or its authorized responsibility changed after review. Refresh suggestions and review the latest version.'); return }
    const controller = new AbortController()
    actions.current.set(suggestion.id, controller)
    setBusyIds(new Set(actions.current.keys())); setError(null)
    try {
      if (action === 'approve' && review) {
        const result = await extractionClient.approve(suggestion.id, workspaceId, review.payload, controller.signal)
        if (!mounted.current || controller.signal.aborted) return
        setSuggestions((items) => items.map((item) => item.id === suggestion.id ? { ...item, status: 'approved' } : item))
        onWorkCreated({ kind: result.kind, id: result.record_id })
      } else {
        const updated = action === 'reject' ? await extractionClient.reject(suggestion.id, workspaceId, suggestion.version_number, controller.signal) : await extractionClient.dismiss(suggestion.id, workspaceId, suggestion.version_number, controller.signal)
        if (!mounted.current || controller.signal.aborted) return
        setSuggestions((items) => items.map((item) => item.id === suggestion.id ? updated : item))
      }
      setReview(null); setEditId(null)
    } catch (err) {
      if (!mounted.current || controller.signal.aborted) return
      setError(workErrorMessage(err))
      if (err instanceof ApiRequestError && err.status === 409) { setConflictedIds((ids) => new Set([...ids, suggestion.id])); setReview(null) }
    } finally { actions.current.delete(suggestion.id); if (mounted.current && !controller.signal.aborted) setBusyIds(new Set(actions.current.keys())) }
  }

  return <section className="card stack work-controls" aria-label="AI work suggestions">
    <h2>AI work suggestions</h2>
    <p className="meta">Suggestions are persisted proposals, not work records. Review exact fields and responsible identities before explicit approval. Tasks and commitments remain independent.</p>
    <div className="inline-actions"><button type="button" className="btn" disabled={loading || extracting || busyIds.size > 0 || !!review} onClick={() => void extract()}>{extracting ? 'Extracting...' : 'Extract suggestions from conversation'}</button><button type="button" className="btn btn-secondary" disabled={extracting || busyIds.size > 0} onClick={() => setRevision((value) => value + 1)}>Refresh suggestions and discard drafts</button></div>
    {loading || extracting ? <p className="muted" role="status">{extracting ? 'Extracting suggestions...' : 'Loading suggestions...'}</p> : null}
    {error ? <p className="alert" role="alert">{error}</p> : null}
    {!loading && !extracting && !suggestions.length ? <p className="muted">No work suggestions yet. Extract from this conversation to review proposed tasks and commitments.</p> : null}
    <h3>Pending suggestions</h3>
    <ul className="list" aria-label="Pending extraction suggestions">{suggestions.filter((item) => item.status === 'pending').map((suggestion) => {
      const draft = draftFor(suggestion)
      const blocked = busyIds.has(suggestion.id) || conflictedIds.has(suggestion.id) || !!review || extracting || loading
      return <li className="list-item stack" key={suggestion.id}>
        <strong>{suggestion.proposed_title}</strong><span className="badge">{EXTRACTION_KIND_LABELS[suggestion.kind]}</span>
        <p className="work-content">{suggestion.proposed_description ?? 'No description'}</p>
        <dl className="work-metadata"><dt>Priority</dt><dd>{suggestion.proposed_priority}</dd><dt>Due date</dt><dd>{suggestion.proposed_due_at ?? 'None'}</dd><dt>{suggestion.kind === 'task' ? 'Proposed assignee' : 'Proposed owner'}</dt><dd>{suggestion.kind === 'task' ? suggestion.proposed_assigned_to ?? 'Unassigned' : suggestion.proposed_owner_id ?? 'You must review the responsible owner'}</dd>{suggestion.kind === 'commitment' ? <><dt>Committed to</dt><dd>{suggestion.proposed_committed_to ?? 'None'}</dd></> : null}<dt>Evidence</dt><dd>{suggestion.evidence_quote ?? 'No evidence quote'}</dd><dt>Source message</dt><dd><code>{suggestion.message_id}</code></dd><dt>Expected version</dt><dd>{suggestion.version_number}</dd></dl>
        {editId === suggestion.id ? <section className="stack" aria-label="Edit suggestion before approving"><h3>Review and edit</h3><fieldset disabled={blocked} className="stack"><label>Title<input value={draft.title} onChange={(event) => setDrafts((items) => ({ ...items, [suggestion.id]: { ...draft, title: event.target.value } }))} maxLength={255} required /></label><label>Description<textarea value={draft.description} onChange={(event) => setDrafts((items) => ({ ...items, [suggestion.id]: { ...draft, description: event.target.value } }))} maxLength={4000} /></label><label>Priority<select value={draft.priority} onChange={(event) => setDrafts((items) => ({ ...items, [suggestion.id]: { ...draft, priority: event.target.value as SuggestionDraft['priority'] } }))}>{['low', 'medium', 'high', 'urgent'].map((priority) => <option key={priority} value={priority}>{priority}</option>)}</select></label><label>Due date (optional, browser timezone)<input type="datetime-local" value={draft.due} onChange={(event) => setDrafts((items) => ({ ...items, [suggestion.id]: { ...draft, due: event.target.value } }))} step={60} /></label><label>{suggestion.kind === 'task' ? 'Assigned to' : 'Responsible owner'}<select value={draft.responsible} disabled={candidatesLoading} onChange={(event) => setDrafts((items) => ({ ...items, [suggestion.id]: { ...draft, responsible: event.target.value } }))}><option value="">{suggestion.kind === 'task' ? 'Unassigned' : 'Choose owner'}</option>{candidateIds.map((id) => <option key={id} value={id}>{id === userId ? `You (${id})` : id}</option>)}{draft.responsible && !candidateIds.includes(draft.responsible) ? <option value={draft.responsible} disabled>{draft.responsible} (not authorized in this workspace)</option> : null}</select></label>{suggestion.kind === 'commitment' ? <label>Committed to (optional)<input value={draft.committedTo} onChange={(event) => setDrafts((items) => ({ ...items, [suggestion.id]: { ...draft, committedTo: event.target.value } }))} maxLength={240} /></label> : null}<button type="button" className="btn btn-secondary" onClick={() => { setEditId(null); setDrafts((items) => { const next = { ...items }; delete next[suggestion.id]; return next }) }}>Cancel edit</button></fieldset><p className="meta">Date input uses your device timezone; workspace timezone is {timezone}. An unchanged date preserves the original aware timestamp.</p></section> : null}
        <div className="inline-actions"><button type="button" className="btn btn-secondary" disabled={blocked || !!editId} onClick={() => { setDrafts((items) => ({ ...items, [suggestion.id]: draft })); setEditId(suggestion.id) }}>Edit</button><button type="button" className="btn" disabled={blocked || candidatesLoading} onClick={() => reviewApproval(suggestion)}>Approve</button><button type="button" className="btn btn-secondary" disabled={blocked} onClick={() => void decide(suggestion, 'reject')}>Reject</button><button type="button" className="btn btn-secondary" disabled={blocked} onClick={() => void decide(suggestion, 'dismiss')}>Dismiss</button></div>
      </li>
    })}</ul>
    {review ? <section className="card stack" aria-label="Review suggestion approval">
      <h3>Confirm the exact work record</h3>
      <dl className="work-metadata">
        <dt>Kind</dt><dd>{EXTRACTION_KIND_LABELS[review.kind]}</dd>
        <dt>Title</dt><dd>{review.payload.title}</dd>
        <dt>Description</dt><dd>{review.payload.description ?? 'None'}</dd>
        <dt>Priority</dt><dd>{review.payload.priority}</dd>
        <dt>Due date</dt><dd>{review.payload.due_at ?? 'None'}</dd>
        <dt>{review.kind === 'task' ? 'Assigned to' : 'Responsible owner'}</dt><dd>{review.kind === 'task' ? review.payload.assigned_to ?? 'Unassigned' : review.payload.owner_id}</dd>
        {review.kind === 'commitment' ? <><dt>Committed to</dt><dd>{review.payload.committed_to ?? 'None'}</dd></> : null}
        <dt>Expected version</dt><dd>{review.payload.expected_version}</dd>
      </dl>
      <p className="meta">Approval creates only this reviewed record. No email is sent, calendar event changed, or related lifecycle completed.</p>
      {!reviewPermitted ? <p className="alert" role="alert">Workspace responsibility access changed. Refresh and review before approving.</p> : null}
      <div className="inline-actions">
        <button type="button" className="btn" disabled={busyIds.size > 0 || !reviewPermitted} onClick={() => { const suggestion = suggestions.find((item) => item.id === review.id); if (suggestion) void decide(suggestion, 'approve') }}>Confirm suggestion approval</button>
        <button type="button" className="btn btn-secondary" disabled={busyIds.size > 0} onClick={() => setReview(null)}>Back to suggestion</button>
      </div>
    </section> : null}
    {suggestions.some((item) => item.status !== 'pending') ? <><h3>Decided suggestions</h3><ul className="list" aria-label="Decided extraction suggestions">{suggestions.filter((item) => item.status !== 'pending').map((item) => <li className="list-item" key={item.id}><strong>{item.proposed_title}</strong><span>{EXTRACTION_STATUS_LABELS[item.status]}</span></li>)}</ul></> : null}
    <p className="meta">Organization: {organizationName}. Workspace: {workspaceName}. Approved records can be inspected in Tasks and commitments.</p>
  </section>
}
