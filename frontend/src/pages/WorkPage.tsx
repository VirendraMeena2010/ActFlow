import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'

import { WorkDetail } from '../features/work/WorkDetail'
import { WorkForm } from '../features/work/WorkForm'
import { WorkList } from '../features/work/WorkList'
import { isTask } from '../features/work/presentation'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'
import type { Organization, Workspace } from '../types/api'
import type { WorkKind, WorkRecord } from '../types/work'

type WorkSelection = { kind: WorkKind; id: string }

export function WorkPage() {
  const auth = useAuth()
  const org = useOrg()
  const workspace = org.currentWorkspace
  const [searchParams] = useSearchParams()
  const taskIds = searchParams.getAll('task_id')
  const commitmentIds = searchParams.getAll('commitment_id')
  const queryKey = JSON.stringify([taskIds, commitmentIds])
  const hasLink = taskIds.length + commitmentIds.length > 0
  const linkedKind = taskIds.length === 1 && commitmentIds.length === 0 ? 'task' : commitmentIds.length === 1 && taskIds.length === 0 ? 'commitment' : null
  const linkedId = linkedKind === 'task' ? taskIds[0] : linkedKind === 'commitment' ? commitmentIds[0] : null
  const linkError = hasLink && (!linkedId || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(linkedId)) ? 'The work link must contain exactly one valid task_id or commitment_id. Open a record from the Daily Cockpit or inspect one below.' : null
  const contextKey = !auth.loading && !org.orgsLoading && !org.workspacesLoading && auth.user && org.currentOrg?.status === 'active' && workspace?.status === 'active' && workspace.organization_id === org.currentOrg.id ? `${auth.user.id}:${org.currentOrg.id}:${workspace.id}` : null
  const [linkContext, setLinkContext] = useState<{ queryKey: string; contextKey: string | null } | null>(null)
  useEffect(() => {
    if (!contextKey) return
    setLinkContext((previous) => {
      if (!previous || previous.queryKey !== queryKey) return { queryKey, contextKey }
      // A URL selection is bound to the account/workspace where it was opened.
      if (previous.contextKey && previous.contextKey !== contextKey) return { queryKey, contextKey: null }
      return previous
    })
  }, [contextKey, queryKey])
  if (auth.loading || org.orgsLoading || org.workspacesLoading) return <section className="page-section"><h1>Tasks and commitments</h1><p className="muted" role="status">Loading work context...</p></section>
   if (!auth.user || !org.currentOrg || !workspace || org.currentOrg.status !== 'active' || workspace.status !== 'active' || workspace.organization_id !== org.currentOrg.id) return <section className="page-section stack"><h1>Tasks and commitments</h1><p className="muted">Work requires an active organization and your assigned active workspace.</p><Link className="btn" to="/employee">View assignment</Link></section>
  const linkedSelection: WorkSelection | null = !linkError && linkedId && linkedKind && linkContext?.queryKey === queryKey && linkContext.contextKey === contextKey ? { kind: linkedKind, id: linkedId } : null
  const linkCleared = hasLink && !linkError && linkContext?.queryKey === queryKey && linkContext.contextKey !== contextKey
  return <WorkWorkspace key={`${auth.user.id}:${org.currentOrg.id}:${workspace.id}`} userId={auth.user.id} organization={org.currentOrg} workspace={workspace} queryKey={queryKey} linkedSelection={linkedSelection} linkError={linkError} linkCleared={linkCleared} />
}

function WorkWorkspace({ userId, organization, workspace, queryKey, linkedSelection, linkError, linkCleared }: { userId: string; organization: Organization; workspace: Workspace; queryKey: string; linkedSelection: WorkSelection | null; linkError: string | null; linkCleared: boolean }) {
  const org = useOrg()
  const [creating, setCreating] = useState<WorkKind | null>(null)
  const [inspection, setInspection] = useState<{ key: string; selection: WorkSelection | null } | null>(null)
  const [refresh, setRefresh] = useState(0)
  const [success, setSuccess] = useState<{ key: string; message: string } | null>(null)
  const selection = inspection?.key === queryKey ? inspection.selection : linkedSelection
  const successMessage = success?.key === queryKey ? success.message : null
  const context = { userId, organizationId: organization.id, workspaceId: workspace.id, organizationName: organization.name, workspaceName: workspace.name || workspace.id }

  function changed(record: WorkRecord | null, message: string) {
    setSuccess({ key: queryKey, message })
    setInspection({ key: queryKey, selection: record ? { kind: isTask(record) ? 'task' : 'commitment', id: record.id } : null })
    setRefresh((value) => value + 1)
  }

  function inspect(kind: WorkKind, id: string) {
    setInspection({ key: queryKey, selection: { kind, id } })
    setSuccess(null)
  }

  return (
    <section className="page-section stack work-controls" aria-labelledby="work-heading">
      <div className="af-page-header">
        <p className="eyebrow">Manual work controls</p>
        <h1 id="work-heading">Tasks and commitments</h1>
        <p className="muted">Tasks are actions. Commitments are obligations or expected outcomes. Completing a task never fulfills a commitment; fulfillment is a separate explicit action.</p>
      </div>
      <div className="card grid-2">
        <div><h2>Work stays in this workspace</h2><p className="meta">Organization: {organization.name}. Records are visible to authorized workspace members; no cross-workspace moves or links are made silently.</p></div>
         <p className="meta">Assigned work workspace: {workspace.name || workspace.id}. Assignment changes require your Admin.</p>
      </div>
      {linkError ? <p className="alert" role="alert">{linkError}</p> : null}
      {linkCleared ? <p className="meta" role="status">The linked work item was cleared after your workspace or account changed. Open it again from the Daily Cockpit in this workspace, or inspect a record below.</p> : null}
      {successMessage ? <p className="success" role="status">{successMessage}</p> : null}
      <div className="inline-actions">
        <button type="button" className="btn" disabled={!!creating} onClick={() => { setCreating('task'); setSuccess(null) }}>Create task</button>
        <button type="button" className="btn" disabled={!!creating} onClick={() => { setCreating('commitment'); setSuccess(null) }}>Create commitment</button>
        <button type="button" className="btn btn-secondary" onClick={() => { setSuccess(null); setRefresh((value) => value + 1) }}>Refresh work records</button>
         <button type="button" className="btn btn-secondary" disabled={org.workspaceMembersLoading} onClick={() => void org.refreshAccess()}>Refresh workspace members</button>
      </div>
      {creating ? <WorkForm key={creating} {...context} kind={creating} onCancel={() => setCreating(null)} onSaved={(record) => { setCreating(null); changed(record, `${isTask(record) ? 'Task' : 'Commitment'} created pending after your explicit confirmation. No related lifecycle was changed.`) }} /> : null}
      <div className="grid-2">
        <WorkList {...context} kind="task" refresh={refresh} selectedId={selection?.kind === 'task' ? selection.id : null} onInspect={(record) => inspect('task', record.id)} />
        <WorkList {...context} kind="commitment" refresh={refresh} selectedId={selection?.kind === 'commitment' ? selection.id : null} onInspect={(record) => inspect('commitment', record.id)} />
      </div>
      {selection ? <WorkDetail key={`${selection.kind}:${selection.id}`} {...context} kind={selection.kind} recordId={selection.id} refresh={refresh} onChanged={changed} onInspect={inspect} onActionStart={() => setSuccess(null)} /> : <div className="card"><p className="muted">Inspect a task or commitment to review details, status controls, provenance, and explicit relationships. Open a commitment to link or unlink supporting tasks.</p></div>}
    </section>
  )
}
