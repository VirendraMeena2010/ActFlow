import { useEffect, useId, useRef, useState } from 'react'

import { ApiRequestError } from '../../services/api'
import { memoryClient } from '../../services/memoryClient'
import type { Memory, MemoryScope, MemoryType, MemoryUpdateInput } from '../../types/memory'
import {
  formatMemoryTime,
  localDateTime,
  localDateTimeToIso,
  MEMORY_SCOPE_LABELS,
  MEMORY_TYPE_LABELS,
  memoryErrorMessage,
  scopeDescription,
} from './presentation'

interface MemoryFormProps {
  userId: string
  organizationId: string
  workspaceId?: string | null
  environment?: 'admin' | 'employee'
  workspaceActive?: boolean
  organizationName: string
  workspaceName: string
  memory?: Memory
  mode?: 'create' | 'correct' | 'supersede'
  sourceMessage?: { id: string; content: string }
  onSaved: (memory: Memory) => void
  onCancel: () => void
  onRefresh?: () => void
}

interface ReviewedMemory {
  content: string
  summary: string | null
  factKey: string | null
  validUntil: string | null
  expiryChanged: boolean
  expiredAtReview: boolean
  changeReason: string
  memoryType: MemoryType
  scope: MemoryScope
}

export function MemoryForm(props: MemoryFormProps) {
  // A new identity or workspace never inherits another context's draft or pending save.
  if (props.workspaceActive === false || props.memory && !props.memory.can_edit) return <section className="card stack"><p className="alert" role="alert">This memory form is unavailable in the current access context. Refresh before reopening a reviewed write.</p><button type="button" className="btn btn-secondary" onClick={props.onCancel}>Close memory form</button></section>
  const key = `${props.userId}:${props.organizationId}:${props.workspaceId}:${props.environment}:${props.workspaceActive}:${props.memory?.id}:${props.memory?.version_number}:${props.mode}:${props.sourceMessage?.id}`
  return <MemoryFormSession key={key} {...props} />
}

function MemoryFormSession({
  workspaceId, organizationId, organizationName, workspaceName, environment = 'employee', memory, mode = 'create', sourceMessage,
  onSaved, onCancel, onRefresh,
}: MemoryFormProps) {
  const [content, setContent] = useState(memory?.content ?? sourceMessage?.content ?? '')
  const [summary, setSummary] = useState(memory?.summary ?? '')
  const [factKey, setFactKey] = useState(memory?.fact_key ?? '')
  const [memoryType, setMemoryType] = useState<MemoryType>(memory?.memory_type ?? 'business_knowledge')
  const [scope, setScope] = useState<MemoryScope>(memory?.scope ?? (environment === 'admin' ? 'admin_private' : 'private'))
  const allowedScopes: MemoryScope[] = environment === 'admin' ? ['admin_private', 'organization', ...(workspaceId ? ['workspace' as const] : [])] : ['private', 'organization']
  const accessContext = environment === 'admin' ? { organization_id: organizationId, ...(workspaceId ? { workspace_id: workspaceId } : {}) } : { workspace_id: workspaceId! }
  const queryContext = environment === 'admin' ? accessContext : workspaceId!
  const [expires, setExpires] = useState(localDateTime(memory?.valid_until ?? null))
  const [changeReason, setChangeReason] = useState('')
  const [sharingConfirmed, setSharingConfirmed] = useState(false)
  const [review, setReview] = useState<ReviewedMemory | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [conflicted, setConflicted] = useState(false)
  const saveRequest = useRef<AbortController | null>(null)
  const mounted = useRef(false)
  const helpId = useId()

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      saveRequest.current?.abort()
    }
  }, [])

  const title = mode === 'create' ? 'Create memory' : mode === 'correct' ? 'Correct memory' : 'Supersede memory'

  function handleReview(event: React.FormEvent) {
    event.preventDefault()
    setError(null)
    try {
      const trimmedContent = content.trim()
      const trimmedSummary = summary.trim() || null
      const trimmedKey = factKey.trim() || null
      const reason = changeReason.trim()
      if (!trimmedContent || trimmedContent.length > 4000) throw new Error('Content must contain 1 to 4000 characters.')
      if (summary.length > 240) throw new Error('Summary must be 240 characters or fewer.')
      if (trimmedKey && (trimmedKey.length > 100 || !/^[a-z0-9][a-z0-9._/-]*$/.test(trimmedKey))) {
        throw new Error('Topic key must be at most 100 characters, start with a lowercase letter or digit, and use only a-z, 0-9, dot, underscore, slash, or hyphen.')
      }
      if (mode !== 'create' && (!reason || reason.length > 500)) {
        throw new Error('Explain this change in 1 to 500 characters.')
      }
      if (mode === 'create' && !allowedScopes.includes(scope)) throw new Error('This memory scope is not available for creation in your environment.')
      if (['workspace', 'organization'].includes(scope) && !sharingConfirmed) throw new Error('Confirm the sharing audience before reviewing.')
      const expiryChanged = mode !== 'correct' || expires !== localDateTime(memory?.valid_until ?? null)
      const validUntil = !expiryChanged && memory ? memory.valid_until : localDateTimeToIso(expires)
      if (memoryType === 'recent_operations' && !validUntil) throw new Error('Recent operations require an expiry you choose, within the next 14 days.')
      if (validUntil && expiryChanged) {
        const remaining = new Date(validUntil).getTime() - Date.now()
        if (remaining <= 0) throw new Error('Expiry must be in the future.')
        if (memoryType === 'recent_operations' && remaining > 14 * 24 * 60 * 60 * 1000) {
          throw new Error('Recent operations must expire within the next 14 days.')
        }
      }
      if (mode === 'correct' && memory && trimmedContent === memory.content && trimmedSummary === memory.summary && expires === localDateTime(memory.valid_until)) {
        throw new Error('Change the content, summary, or expiry before reviewing a correction.')
      }
      setReview({ content: trimmedContent, summary: trimmedSummary, factKey: trimmedKey, validUntil, expiryChanged, expiredAtReview: !!validUntil && new Date(validUntil).getTime() <= Date.now(), changeReason: reason, memoryType, scope })
    } catch (err) {
      setError(memoryErrorMessage(err))
    }
  }

  async function handleSave() {
    if (!review || conflicted || saveRequest.current || (mode !== 'create' && (!memory?.can_edit || memory.status === 'superseded'))) return
    const controller = new AbortController()
    saveRequest.current = controller
    setBusy(true)
    setError(null)
    try {
      // Recheck a changed expiry at confirmation without renewing unchanged retention.
      if (review.expiryChanged && review.validUntil && new Date(review.validUntil).getTime() <= Date.now()) {
        throw new Error('The reviewed expiry is no longer in the future. Go back and choose a new expiry.')
      }
      let saved: Memory
      if (mode === 'create') {
        saved = await memoryClient.create({
          ...accessContext,
          scope: review.scope,
          memory_type: review.memoryType,
          content: review.content,
          summary: review.summary,
          fact_key: review.factKey,
          valid_until: review.validUntil,
          ...(sourceMessage ? { source_message_id: sourceMessage.id } : {}),
        }, controller.signal)
      } else if (mode === 'supersede' && memory) {
        saved = await memoryClient.supersede(memory.id, queryContext, {
          expected_version: memory.version_number,
          content: review.content,
          summary: review.summary,
          valid_until: review.validUntil,
          change_reason: review.changeReason,
        }, controller.signal)
      } else if (memory) {
        const payload: MemoryUpdateInput = { expected_version: memory.version_number, change_reason: review.changeReason }
        if (review.content !== memory.content) payload.content = review.content
        if (review.summary !== memory.summary) payload.summary = review.summary
        if (review.expiryChanged) payload.valid_until = review.validUntil
        saved = await memoryClient.update(memory.id, queryContext, payload, controller.signal)
      } else {
        throw new Error('Refresh this memory before changing it.')
      }
      if (mounted.current && !controller.signal.aborted) onSaved(saved)
    } catch (err) {
      if (!mounted.current || controller.signal.aborted) return
      setError(memoryErrorMessage(err, mode === 'create'))
      if (mode !== 'create' && err instanceof ApiRequestError && err.status === 409) setConflicted(true)
    } finally {
      if (saveRequest.current === controller) saveRequest.current = null
      if (mounted.current && !controller.signal.aborted) setBusy(false)
    }
  }

  return (
    <section className="card stack memory-controls" aria-label={title}>
      <h2>{title}</h2>
      <p className="muted">
        {mode === 'supersede'
          ? 'Create a replacement with the same category, visibility, and topic key. The old record stays inspectable as superseded.'
          : mode === 'correct'
            ? 'Correct this record with a reason. Its version history is preserved; category, visibility, and topic key cannot change.'
            : 'Only information you explicitly review and confirm is saved. Ephemeral context and assistant-inferred facts are not automatically captured.'}
      </p>
      {sourceMessage ? <p className="meta">Source: your completed conversation message. Review the content below; nothing has been saved yet.</p> : null}
      {error ? <p className="alert" role="alert">{error}</p> : null}
      {conflicted && onRefresh ? <button type="button" className="btn btn-secondary" onClick={onRefresh}>Refresh memory and discard this draft</button> : null}
      {!review ? (
        <form className="form-row" onSubmit={handleReview} aria-label={title}>
          <fieldset className="stack" disabled={busy || conflicted}>
            <div className="grid-2">
              <label>
                Category
                <select value={memoryType} disabled={mode !== 'create'} onChange={(event) => setMemoryType(event.target.value as MemoryType)}>
                  {Object.entries(MEMORY_TYPE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>
              <label>
                Visibility
                <select value={scope} disabled={mode !== 'create'} onChange={(event) => { setScope(event.target.value as MemoryScope); setSharingConfirmed(false) }}>
                  {(mode === 'create' ? allowedScopes : [scope]).map((value) => <option key={value} value={value}>{MEMORY_SCOPE_LABELS[value]}</option>)}
                </select>
              </label>
            </div>
            <p className="muted">{scopeDescription(scope, organizationName, workspaceName)}</p>
            {['workspace', 'organization'].includes(scope) ? (
              <label className="checkbox-label">
                <input type="checkbox" checked={sharingConfirmed} onChange={(event) => setSharingConfirmed(event.target.checked)} required />
                I understand and explicitly choose this shared audience.
              </label>
            ) : null}
            <label>
              Content
              <textarea value={content} onChange={(event) => setContent(event.target.value)} rows={5} maxLength={4000} required />
            </label>
            <label>
              Summary (optional)
              <input value={summary} onChange={(event) => setSummary(event.target.value)} maxLength={240} />
            </label>
            {mode === 'create' ? (
              <div>
                <label>
                  Topic key (optional, immutable)
                  <input value={factKey} onChange={(event) => setFactKey(event.target.value)} maxLength={100} aria-describedby={`${helpId}-topic`} />
                </label>
                <p className="meta" id={`${helpId}-topic`}>A stable lowercase key such as business.target-market. Reuse requires correction or supersession.</p>
              </div>
            ) : <p className="meta">Immutable topic key: <code>{memory?.fact_key ?? 'None'}</code></p>}
            <div>
              <label>
                {memoryType === 'recent_operations' ? 'Expiry (required)' : 'Expiry (optional)'}
                <input type="datetime-local" value={expires} onChange={(event) => setExpires(event.target.value)} required={memoryType === 'recent_operations'} step={60} aria-describedby={`${helpId}-expiry`} />
              </label>
              <p className="meta" id={`${helpId}-expiry`}>Your device's local time. {mode === 'correct' ? 'Leaving this unchanged preserves its expiry, even if expired. ' : ''}{memoryType === 'recent_operations' ? 'New expiry must be within 14 days; no retention period is preselected.' : 'Any new expiry must be in the future.'}</p>
            </div>
            {mode !== 'create' ? (
              <label>
                Reason for change
                <textarea value={changeReason} onChange={(event) => setChangeReason(event.target.value)} rows={2} maxLength={500} required />
              </label>
            ) : null}
            <div className="inline-actions">
              <button type="submit">Review memory</button>
              <button type="button" className="btn btn-secondary" onClick={onCancel}>Cancel</button>
            </div>
          </fieldset>
        </form>
      ) : (
        <section className="stack" aria-label="Review memory">
          <h3>Review before saving</h3>
          <p className="muted">{scopeDescription(review.scope, organizationName, workspaceName)}</p>
          <dl className="memory-metadata">
            <dt>Category</dt><dd>{MEMORY_TYPE_LABELS[review.memoryType]}</dd>
            <dt>Visibility</dt><dd>{MEMORY_SCOPE_LABELS[review.scope]}</dd>
            <dt>Summary</dt><dd>{review.summary ?? 'None'}</dd>
            <dt>Topic key</dt><dd><code>{review.factKey ?? 'None'}</code></dd>
            <dt>Expiry</dt><dd>{review.validUntil ? `${formatMemoryTime(review.validUntil)} (${review.validUntil})` : 'No expiry'}</dd>
            {memory ? <><dt>Expected version</dt><dd>{memory.version_number}</dd></> : null}
            {review.changeReason ? <><dt>Change reason</dt><dd>{review.changeReason}</dd></> : null}
          </dl>
          <p className="memory-content">{review.content}</p>
          {!review.expiryChanged && review.expiredAtReview ? <p className="alert">Expiry is unchanged. This memory remains expired and is not returned in current retrieval.</p> : null}
          <p className="meta">{mode === 'create' ? 'Confirming saves this as user-confirmed memory, not AI-inferred information.' : 'Confirming applies only the reviewed change to the expected version.'}</p>
          <div className="inline-actions">
            <button type="button" className="btn" onClick={() => void handleSave()} disabled={busy || conflicted}>
              {busy ? 'Saving memory...' : mode === 'create' ? 'Confirm and save memory' : mode === 'correct' ? 'Confirm correction' : 'Confirm supersession'}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => { setReview(null); setError(null) }} disabled={busy || conflicted}>Back to editing</button>
            <button type="button" className="btn btn-secondary" onClick={onCancel} disabled={busy}>Cancel</button>
          </div>
        </section>
      )}
    </section>
  )
}
