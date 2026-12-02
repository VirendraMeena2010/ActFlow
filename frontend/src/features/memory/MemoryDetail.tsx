import { useEffect, useRef, useState } from 'react'

import { ApiRequestError } from '../../services/api'
import { memoryClient } from '../../services/memoryClient'
import type { Memory, MemoryDetail as MemoryDetailRecord } from '../../types/memory'
import { MemoryForm } from './MemoryForm'
import { formatMemoryTime, localDateTimeToIso, MEMORY_SCOPE_LABELS, MEMORY_TYPE_LABELS, memoryErrorMessage, scopeDescription } from './presentation'

interface MemoryDetailProps {
  memoryId: string
  userId: string
  organizationId: string
  workspaceId?: string | null
  environment?: 'admin' | 'employee'
  organizationName: string
  workspaceName: string
  workspaceActive: boolean
  onChanged: (memory: Memory | null, message: string) => void
}

export function MemoryDetail(props: MemoryDetailProps) {
  const { memoryId, workspaceId, organizationId, environment = 'employee', userId, organizationName, workspaceName, workspaceActive, onChanged } = props
  const accessContext = environment === 'admin' ? { organization_id: organizationId, ...(workspaceId ? { workspace_id: workspaceId } : {}) } : { workspace_id: workspaceId! }
  const queryContext = environment === 'admin' ? accessContext : workspaceId!
  const [result, setResult] = useState<{ key: string; memory: MemoryDetailRecord | null; error: string | null } | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [editor, setEditor] = useState<'correct' | 'supersede' | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleteAcknowledged, setDeleteAcknowledged] = useState(false)
  const [busy, setBusy] = useState(false)
  const [conflicted, setConflicted] = useState(false)
  const [restoreExpiry, setRestoreExpiry] = useState('')
  const actionRequest = useRef<AbortController | null>(null)
  const mounted = useRef(false)
  const requestKey = `${memoryId}:${organizationId}:${workspaceId}:${environment}:${refresh}`
  const loading = result?.key !== requestKey
  const memory = loading ? null : result.memory
  const error = actionError ?? (loading ? null : result.error)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      actionRequest.current?.abort()
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    memoryClient.get(memoryId, queryContext, controller.signal)
      .then((record) => { if (!controller.signal.aborted) setResult({ key: requestKey, memory: record, error: null }) })
      .catch((err) => { if (!controller.signal.aborted) setResult({ key: requestKey, memory: null, error: memoryErrorMessage(err) }) })
    return () => controller.abort()
  }, [memoryId, workspaceId, requestKey])

  function refreshMemory() {
    setEditor(null)
    setConfirmDelete(false)
    setDeleteAcknowledged(false)
    setConflicted(false)
    setRestoreExpiry('')
    setActionError(null)
    setRefresh((value) => value + 1)
  }

  async function handleAction(action: 'exclude' | 'restore' | 'delete') {
    if (!memory?.can_edit || conflicted || actionRequest.current || (action === 'delete' && (!confirmDelete || !deleteAcknowledged))) return
    if (action !== 'delete' && memory.status === 'superseded') return
    if (action === 'restore' && !workspaceActive) return
    let validUntil: string | null = null
    if (action === 'restore' && memory.memory_type === 'recent_operations') {
      try {
        validUntil = localDateTimeToIso(restoreExpiry)
        const remaining = validUntil ? new Date(validUntil).getTime() - Date.now() : 0
        if (!validUntil || remaining <= 0 || remaining > 14 * 24 * 60 * 60 * 1000) {
          throw new Error('Choose a future expiry within 14 days before restoring recent operations.')
        }
      } catch (err) {
        setActionError(memoryErrorMessage(err))
        return
      }
    }
    const controller = new AbortController()
    actionRequest.current = controller
    setBusy(true)
    setActionError(null)
    try {
      if (action === 'delete') {
        await memoryClient.delete(memory.id, queryContext, memory.version_number, controller.signal)
        if (mounted.current && !controller.signal.aborted) onChanged(null, 'Memory and all its versions permanently deleted. Conversation histories were not changed.')
      } else {
        const updated = await memoryClient.update(memory.id, queryContext, {
          expected_version: memory.version_number,
          status: action === 'exclude' ? 'excluded' : 'active',
          ...(validUntil ? { valid_until: validUntil } : {}),
        }, controller.signal)
        if (!mounted.current || controller.signal.aborted) return
        refreshMemory()
        onChanged(updated, action === 'exclude' ? 'Memory excluded from retrieval. Its history is preserved.' : 'Memory restored to active. Its expiry still determines whether it is current.')
      }
    } catch (err) {
      if (!mounted.current || controller.signal.aborted) return
      setActionError(memoryErrorMessage(err))
      if (err instanceof ApiRequestError && err.status === 409) setConflicted(true)
    } finally {
      if (actionRequest.current === controller) actionRequest.current = null
      if (mounted.current && !controller.signal.aborted) setBusy(false)
    }
  }

  return (
    <section className="stack memory-controls" aria-label="Memory details">
      <div className="card stack">
        <div className="inline-actions">
          <h2>Memory details</h2>
          <button type="button" className="btn btn-secondary" onClick={refreshMemory} disabled={busy || loading}>
            Refresh memory
          </button>
        </div>
        {loading ? <p className="muted" role="status">Loading memory details...</p> : null}
        {error ? <p className="alert" role="alert">{error}</p> : null}
        {memory ? (
          <>
            <p className="memory-content">{memory.content}</p>
            <p className="muted">{scopeDescription(memory.scope, organizationName, workspaceName)}</p>
            {!memory.is_current ? <p className="alert">Not current. Excluded, superseded or expired records are not used in normal retrieval.</p> : null}
            <dl className="memory-metadata">
              <dt>Category</dt><dd>{MEMORY_TYPE_LABELS[memory.memory_type]}</dd>
              <dt>Visibility</dt><dd>{MEMORY_SCOPE_LABELS[memory.scope]}</dd>
              <dt>Status</dt><dd>{memory.status}</dd>
              <dt>Current</dt><dd>{memory.is_current ? 'Yes' : 'No'}</dd>
              <dt>Summary</dt><dd>{memory.summary ?? 'None'}</dd>
              <dt>Topic key</dt><dd><code>{memory.fact_key ?? 'None'}</code></dd>
              <dt>Version</dt><dd>{memory.version_number}</dd>
              <dt>Expiry</dt><dd>{memory.valid_until ? formatMemoryTime(memory.valid_until) : 'No expiry'}</dd>
              <dt>Created</dt><dd>{formatMemoryTime(memory.created_at)}</dd>
              <dt>Updated</dt><dd>{formatMemoryTime(memory.updated_at)}</dd>
              <dt>Source</dt><dd>{memory.source_type === 'conversation' ? 'Conversation message' : 'Manual user input'}</dd>
              <dt>Source reference</dt><dd><code>{memory.source_reference ?? 'None'}</code></dd>
              <dt>Created by</dt><dd>{memory.created_by === userId ? 'You' : memory.created_by ?? 'Unavailable'}</dd>
              <dt>Private owner</dt><dd>{memory.owner_user_id === userId ? 'You' : memory.owner_user_id ?? 'Not a private record'}</dd>
              <dt>Organization</dt><dd><code>{memory.organization_id}</code></dd>
              <dt>Workspace</dt><dd><code>{memory.workspace_id ?? 'Portable within the organization'}</code></dd>
              {memory.supersedes_id ? <><dt>Supersedes</dt><dd><code>{memory.supersedes_id}</code></dd></> : null}
            </dl>
            <details>
              <summary>Version history ({memory.versions_total})</summary>
              {memory.versions_total > memory.versions.length ? <p className="meta">Showing the latest {memory.versions.length} of {memory.versions_total} versions. This view returns at most 100 versions.</p> : null}
              <ol className="list stack" aria-label="Memory version history">
                {[...memory.versions].sort((a, b) => b.version_number - a.version_number).map((version) => (
                  <li className="card stack" key={version.version_number}>
                    <strong>Version {version.version_number}: {version.change_type}</strong>
                    <p className="meta">{formatMemoryTime(version.created_at)}. Changed by {version.changed_by === userId ? 'you' : version.changed_by ?? 'unavailable'}.</p>
                    <p className="memory-content">{version.content_snapshot}</p>
                    {version.change_reason ? <p>Reason: {version.change_reason}</p> : null}
                  </li>
                ))}
              </ol>
            </details>
            {memory.can_edit ? (
              <>
                <p className="meta">Exclusion keeps history but removes this memory from retrieval. Deletion permanently removes the record and every version, not conversation histories.</p>
                <div className="inline-actions">
                  {memory.status !== 'superseded' ? (
                    <>
                      <button type="button" className="btn btn-secondary" disabled={!workspaceActive || busy || conflicted || !!editor || confirmDelete} onClick={() => setEditor('correct')}>Correct memory</button>
                      <button type="button" className="btn btn-secondary" disabled={!workspaceActive || busy || conflicted || !!editor || confirmDelete} onClick={() => setEditor('supersede')}>Supersede memory</button>
                      {(memory.status !== 'excluded' || workspaceActive) && !(memory.status === 'excluded' && memory.memory_type === 'recent_operations') ? <button type="button" className="btn btn-secondary" disabled={busy || conflicted || !!editor || confirmDelete} onClick={() => void handleAction(memory.status === 'excluded' ? 'restore' : 'exclude')}>
                        {busy ? 'Updating memory...' : memory.status === 'excluded' ? 'Restore to active' : 'Exclude from retrieval'}
                      </button> : null}
                    </>
                  ) : <p className="meta">Superseded memories cannot be reactivated.</p>}
                  <button type="button" className="btn btn-danger" disabled={busy || conflicted || !!editor || confirmDelete} onClick={() => { setConfirmDelete(true); setDeleteAcknowledged(false); setActionError(null) }}>Delete memory</button>
                </div>
                {workspaceActive && memory.status === 'excluded' && memory.memory_type === 'recent_operations' ? (
                  <form className="form-row" aria-label="Restore recent memory" onSubmit={(event) => { event.preventDefault(); void handleAction('restore') }}>
                    <label>
                      Expiry for restored recent memory
                      <input type="datetime-local" value={restoreExpiry} onChange={(event) => setRestoreExpiry(event.target.value)} step={60} required disabled={busy || conflicted || !!editor || confirmDelete} />
                    </label>
                    <p className="meta">Choose a future expiry within 14 days in your device's local time. No retention period is reused automatically.</p>
                    <button type="submit" disabled={busy || conflicted || !!editor || confirmDelete}>{busy ? 'Restoring memory...' : 'Restore to active'}</button>
                  </form>
                ) : null}
              </>
            ) : <p className="meta">This memory is read-only for you. Workspace-shared records are Admin-managed; other scopes use server-confirmed ownership and creator permissions.</p>}
            {confirmDelete ? (
              <section className="alert stack" aria-label="Confirm memory deletion">
                <h3>Permanently delete this memory?</h3>
                <p>This deletes the memory above and all its versions. It cannot be undone. Conversation histories will not be deleted.</p>
                <label className="checkbox-label">
                  <input type="checkbox" checked={deleteAcknowledged} onChange={(event) => setDeleteAcknowledged(event.target.checked)} disabled={busy || conflicted} />
                  I understand this deletes this memory and all its versions.
                </label>
                <div className="inline-actions">
                  <button type="button" className="btn btn-danger" onClick={() => void handleAction('delete')} disabled={!deleteAcknowledged || busy || conflicted}>
                    {busy ? 'Deleting memory...' : 'Permanently delete memory'}
                  </button>
                  <button type="button" className="btn btn-secondary" onClick={() => { setConfirmDelete(false); setDeleteAcknowledged(false) }} disabled={busy}>Cancel deletion</button>
                </div>
              </section>
            ) : null}
          </>
        ) : null}
      </div>
      {editor && memory && workspaceActive && memory.can_edit ? (
        <MemoryForm
          {...props}
          memory={memory}
          mode={editor}
          onCancel={() => setEditor(null)}
          onRefresh={refreshMemory}
          onSaved={(updated) => {
            refreshMemory()
            onChanged(updated, editor === 'correct' ? 'Memory corrected. Version history preserved.' : 'Memory superseded. The replacement is selected; the old record remains in history.')
          }}
        />
      ) : null}
    </section>
  )
}
