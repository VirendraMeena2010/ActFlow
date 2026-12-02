import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

import { MemoryDetail } from '../features/memory/MemoryDetail'
import { MemoryForm } from '../features/memory/MemoryForm'
import { localDateTimeToIso, MEMORY_SCOPE_LABELS, MEMORY_TYPE_LABELS, memoryErrorMessage, scopeDescription } from '../features/memory/presentation'
import { memoryClient } from '../services/memoryClient'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'
import type { Memory, MemoryScope, MemorySearchInput, MemorySourceType, MemoryStatus, MemoryType } from '../types/memory'
import type { Organization, Workspace } from '../types/api'

const PAGE_SIZE = 50

export function MemoryPage() {
  const auth = useAuth()
  const org = useOrg()
  const workspace = org.currentWorkspace
  const admin = org.access?.environment === 'admin'
  const managedWorkspace = admin ? org.workspaces.find((item) => item.id === org.managedWorkspaceId) ?? null : workspace
  if (auth.loading || org.accessLoading || org.orgsLoading || org.workspacesLoading) {
    return <section className="page-section"><h1>Memory</h1><p className="muted" role="status">Loading memory context...</p></section>
  }
  if (!auth.user || !org.currentOrg || (!admin && (!workspace || workspace.organization_id !== org.currentOrg.id))) {
    return (
      <section className="page-section stack">
        <h1>Memory</h1>
        <p className="muted">Memory requires an authorized organization and, for employees, an assigned workspace.</p>
        <Link className="btn" to="/employee">View assignment</Link>
      </section>
    )
  }
  return (
    <MemoryWorkspace
      key={`${auth.user.id}:${auth.sessionId}:${org.currentOrg.id}:${org.currentOrg.status}:${managedWorkspace?.id}:${managedWorkspace?.status}`}
      userId={auth.user.id}
      organization={org.currentOrg}
      workspace={managedWorkspace}
      environment={admin ? 'admin' : 'employee'}
    />
  )
}

function MemoryWorkspace({ userId, organization, workspace, environment }: { userId: string; organization: Organization; workspace: Workspace | null; environment: 'admin' | 'employee' }) {
  const org = useOrg()
  const [offset, setOffset] = useState(0)
  const [result, setResult] = useState<{ key: string; items: Memory[]; total: number; error: string | null } | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const [memoryType, setMemoryType] = useState<MemoryType | ''>('')
  const [scope, setScope] = useState<MemoryScope | ''>('')
  const [status, setStatus] = useState<MemoryStatus | ''>('')
  const [query, setQuery] = useState('')
  const [sourceType, setSourceType] = useState<MemorySourceType | ''>('')
  const [updatedSince, setUpdatedSince] = useState('')
  const [searchLimit, setSearchLimit] = useState(20)
  const [search, setSearch] = useState<MemorySearchInput | null>(null)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const workspaceName = workspace?.name || workspace?.id || 'Organization-only context'
  const accessContext = environment === 'admin' ? { organization_id: organization.id, ...(workspace ? { workspace_id: workspace.id } : {}) } : { workspace_id: workspace!.id }
  const queryContext = environment === 'admin' ? accessContext : workspace!.id
  const workspaceActive = organization.status === 'active' && (!workspace || workspace.status === 'active')
  const availableScopes: MemoryScope[] = environment === 'admin' ? ['admin_private', 'organization', ...(workspace ? ['workspace' as const] : [])] : ['private', 'workspace', 'organization']
  const requestKey = JSON.stringify([organization.id, workspace?.id, environment, memoryType, scope, status, offset, search, refresh])
  const loading = result?.key !== requestKey
  const items = loading ? [] : result.items
  const total = loading ? 0 : result.total
  const error = loading ? null : result.error

  useEffect(() => {
    const controller = new AbortController()
    const filters = { ...(memoryType ? { memory_type: memoryType } : {}), ...(scope ? { scope } : {}) }
    const request = search
      ? memoryClient.search({ ...search, ...filters }, controller.signal).then((result) => ({ items: result.items.map((hit) => hit.memory), total: result.items.length }))
      : memoryClient.list(queryContext, { ...filters, ...(status ? { status } : {}), limit: PAGE_SIZE, offset }, controller.signal)
    request
      .then((page) => {
        if (controller.signal.aborted) return
        // Removing the final record on a page returns to the preceding bounded page.
        if (!search && offset > 0 && page.total <= offset) {
          setOffset(Math.max(0, Math.ceil(page.total / PAGE_SIZE - 1) * PAGE_SIZE))
          return
        }
        setResult({ key: requestKey, items: page.items.filter((memory) => memory.organization_id === organization.id && availableScopes.includes(memory.scope) && (!['private', 'admin_private'].includes(memory.scope) || memory.owner_user_id === userId)), total: page.total, error: null })
      })
      .catch((err) => { if (!controller.signal.aborted) setResult({ key: requestKey, items: [], total: 0, error: memoryErrorMessage(err) }) })
    return () => controller.abort()
  }, [workspace?.id, memoryType, scope, status, offset, search, requestKey])

  function resetSelection() {
    setOffset(0)
    setSelectedId(null)
    setSuccess(null)
  }

  function handleSearch(event: React.FormEvent) {
    event.preventDefault()
    setSearchError(null)
    try {
      if (!query.trim()) throw new Error('Enter text to search for.')
      const since = localDateTimeToIso(updatedSince)
      resetSelection()
      setStatus('')
      setSearch({
        ...accessContext,
        query: query.trim(),
        ...(sourceType ? { source_type: sourceType } : {}),
        ...(since ? { updated_since: since } : {}),
        limit: searchLimit,
      })
    } catch (err) {
      setSearchError(memoryErrorMessage(err))
    }
  }

  function handleChanged(memory: Memory | null, message: string) {
    setSelectedId(memory?.id ?? null)
    setSuccess(message)
    setRefresh((value) => value + 1)
  }

  const formContext = {
    userId,
    organizationId: organization.id,
    workspaceId: workspace?.id ?? null,
    organizationName: organization.name,
    workspaceName,
    environment,
    workspaceActive,
  }

  return (
    <section className="page-section stack memory-controls" aria-labelledby="memory-heading">
      <div className="af-page-header">
        <p className="eyebrow">Explicit memory controls</p>
        <h1 id="memory-heading">{environment === 'admin' ? 'Organization memory' : 'Memory'}</h1>
        <p className="muted">Inspect and control confirmed business context independently of conversation history. Nothing is saved automatically.</p>
      </div>
      <div className="card stack">
        <div className="grid-2">
          <div><h2>Who can see your memory</h2><p className="meta">Organization: {organization.name}</p></div>
          {environment === 'admin' ? <label>
            Admin memory context
            <select value={workspace?.id ?? ''} onChange={(event) => org.selectManagedWorkspace(event.target.value || null)}>
              <option value="">Organization only (no workspace)</option>
              {org.workspaces.filter((item) => item.organization_id === organization.id).map((item) => <option key={item.id} value={item.id}>{item.name || item.id}</option>)}
            </select>
          </label> : <p className="meta">Assigned memory workspace: {workspaceName}. Only the Admin can change your assignment.</p>}
        </div>
        <p className="muted"><strong>{environment === 'admin' ? 'Admin private' : 'Employee private'}: </strong>{scopeDescription(environment === 'admin' ? 'admin_private' : 'private', organization.name, workspaceName)}</p>
        <p className="muted"><strong>Workspace shared: </strong>{scopeDescription('workspace', organization.name, workspaceName)}</p>
        <p className="muted"><strong>Organization shared: </strong>{scopeDescription('organization', organization.name, workspaceName)}</p>
        <p className="meta">Both private scopes stay out of shared generated context. Saving memory does not remove or change the source conversation; its history remains independently authorized and owner-bound. Workspace sharing is Admin-managed; organization sharing retains authorized creator permissions. Ephemeral context is never persisted here.{environment === 'admin' ? ' Admin conversational assistance has no API yet; this is real memory management, not a simulated assistant.' : ''}</p>
      </div>
      {success ? <p className="success" role="status">{success}</p> : null}
      {!workspaceActive ? <p className="alert">This workspace is archived. You can inspect, exclude or delete authorized memories, but cannot create, correct, restore or supersede them here.</p> : null}
      <div className="inline-actions">
        <button type="button" className="btn" disabled={creating || !workspaceActive} onClick={() => { setCreating(true); setSuccess(null) }}>Create memory</button>
        <button type="button" className="btn btn-secondary" disabled={loading} onClick={() => setRefresh((value) => value + 1)}>Refresh memories</button>
      </div>
      {creating && workspaceActive ? <MemoryForm {...formContext} onCancel={() => setCreating(false)} onSaved={(memory) => { setCreating(false); handleChanged(memory, 'Memory saved after your explicit confirmation.') }} /> : null}
      <section className="card stack" aria-label="Memory filters and search">
        <div className="grid-2">
          <label>
            Filter category
            <select value={memoryType} onChange={(event) => { setMemoryType(event.target.value as MemoryType | ''); resetSelection() }}>
              <option value="">All categories</option>
              {Object.entries(MEMORY_TYPE_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label>
            Filter visibility
            <select value={scope} onChange={(event) => { setScope(event.target.value as MemoryScope | ''); resetSelection() }}>
              <option value="">All accessible scopes</option>
              {availableScopes.map((value) => <option key={value} value={value}>{MEMORY_SCOPE_LABELS[value]}</option>)}
            </select>
          </label>
          <label>
            Filter status
            <select value={status} disabled={!!search} onChange={(event) => { setStatus(event.target.value as MemoryStatus | ''); resetSelection() }}>
              <option value="">All statuses (except deleted)</option>
              <option value="active">Active</option>
              <option value="excluded">Excluded</option>
              <option value="superseded">Superseded</option>
            </select>
          </label>
        </div>
        <form className="form-row" onSubmit={handleSearch} aria-label="Search memories">
          <label>
            Search text
            <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} maxLength={1000} required />
          </label>
          <div className="grid-2">
            <label>
              Search source
              <select value={sourceType} onChange={(event) => setSourceType(event.target.value as MemorySourceType | '')}>
                <option value="">All sources</option>
                <option value="user_input">Manual user input</option>
                <option value="conversation">Conversation message</option>
              </select>
            </label>
            <label>
              Search updated since (optional)
              <input type="datetime-local" value={updatedSince} onChange={(event) => setUpdatedSince(event.target.value)} step={60} />
            </label>
            <label>
              Maximum search results
              <select value={searchLimit} onChange={(event) => setSearchLimit(Number(event.target.value))}>
                <option value={10}>10</option><option value={20}>20</option>
              </select>
            </label>
          </div>
          <p className="meta">Text search is lexical, not semantic. It searches active, unexpired memories with the strongest matching term coverage. Excluded and superseded records remain inspectable in the listing.</p>
          {searchError ? <p className="alert" role="alert">{searchError}</p> : null}
          <div className="inline-actions">
            <button type="submit" disabled={loading || !query.trim()}>Search memories</button>
            {search ? <button type="button" className="btn btn-secondary" onClick={() => { setSearch(null); setQuery(''); resetSelection(); setSearchError(null) }}>Back to listing</button> : null}
          </div>
        </form>
      </section>
      <div className="split">
        <section className="card stack" aria-label="Memory records" aria-busy={loading}>
          <h2>{search ? 'Lexical search results' : 'Memory records'}</h2>
          {loading ? <p className="muted" role="status">{search ? 'Searching memory...' : 'Loading memories...'}</p> : null}
          {error ? <div className="stack"><p className="alert" role="alert">{error}</p><button type="button" className="btn btn-secondary" onClick={() => setRefresh((value) => value + 1)}>Retry loading memories</button></div> : null}
          {!loading && !error && items.length === 0 ? <p className="muted">{search ? 'No current memories match this text and these filters.' : 'No memories match these filters. Create a memory or change the filters.'}</p> : null}
          {!loading && !error ? <p className="meta">{search ? `${items.length} lexical matches, at most ${search.limit}.` : total ? `${offset + 1}-${Math.min(offset + items.length, total)} of ${total} records.` : '0 records.'}</p> : null}
          <ul className="list" aria-label="Memories">
            {items.map((memory) => (
              <li key={memory.id} className={`list-item ${selectedId === memory.id ? 'active' : ''}`}>
                <div>
                  <strong>{memory.summary || memory.content.slice(0, 100)}</strong>
                  <p className="meta">{MEMORY_TYPE_LABELS[memory.memory_type]} / {MEMORY_SCOPE_LABELS[memory.scope]} / {memory.status}{memory.is_current ? '' : ' / Not current'}</p>
                  <button type="button" className="btn btn-secondary" onClick={() => { setSelectedId(memory.id); setSuccess(null) }} aria-label={`Inspect memory ${memory.summary || memory.content.slice(0, 80)}`}>Inspect</button>
                </div>
              </li>
            ))}
          </ul>
          {!search ? (
            <div className="inline-actions" aria-label="Memory pagination">
              <button type="button" className="btn btn-secondary" disabled={loading || offset === 0} onClick={() => { setOffset(Math.max(0, offset - PAGE_SIZE)); setSelectedId(null) }}>Previous page</button>
              <button type="button" className="btn btn-secondary" disabled={loading || !!error || offset + PAGE_SIZE >= total} onClick={() => { setOffset(offset + PAGE_SIZE); setSelectedId(null) }}>Next page</button>
            </div>
          ) : null}
        </section>
        {selectedId ? <MemoryDetail key={`${selectedId}:${refresh}:${workspaceActive}`} {...formContext} memoryId={selectedId} onChanged={handleChanged} /> : <div className="card"><p className="muted">Inspect a memory to review its provenance, version history, and available controls.</p></div>}
      </div>
    </section>
  )
}
