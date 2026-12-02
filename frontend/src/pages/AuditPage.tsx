import { useEffect, useState } from 'react'
import { orgClient } from '../services/orgClient'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'
import type { AuditPage as AuditPageResult } from '../types/api'

export function AuditPage() {
  const auth = useAuth()
  const org = useOrg()
  if (!org.currentOrg || org.access?.environment !== 'admin') return null
  return <AuditHistory key={`${auth.user?.id}:${auth.sessionId}:${org.currentOrg.id}`} orgId={org.currentOrg.id} orgName={org.currentOrg.name} />
}

function AuditHistory({ orgId, orgName }: { orgId: string; orgName: string }) {
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ key: string; page: AuditPageResult | null; error: string | null } | null>(null)
  const key = `${orgId}:${offset}:${revision}`
  const current = result?.key === key ? result : null
  useEffect(() => {
    const controller = new AbortController()
    orgClient.auditEvents(orgId, offset, controller.signal).then((page) => {
      if (controller.signal.aborted) return
      if (offset > 0 && offset >= page.total) { setOffset(Math.max(0, offset - 50)); return }
      setResult({ key, page, error: null })
    }).catch((err) => { if (!controller.signal.aborted) setResult({ key, page: null, error: err instanceof Error ? err.message : 'Audit history unavailable.' }) })
    return () => controller.abort()
  }, [orgId, offset, key])
  return (
    <section className="page-section stack">
      <div className="af-page-header">
        <p className="eyebrow">Admin Portal / Governance</p>
        <h1>Audit history</h1>
        <p className="muted">Backend-recorded events for {orgName}. This view does not infer events from browser activity or expose private memory content.</p>
      </div>
      <button type="button" className="btn btn-secondary" onClick={() => setRevision((value) => value + 1)}>Refresh audit history</button>
      <section className="card stack" aria-label="Organization audit events" aria-busy={!current}>
        {!current ? <p role="status">Loading audit events...</p> : null}
        {current?.error ? <p className="alert" role="alert">{current.error}</p> : null}
        {current?.page ? <><p className="meta">{current.page.total} recorded events.</p>{!current.page.items.length ? <p className="muted">No audit events on this page.</p> : null}
          <ol className="list" role="list">
            {current.page.items.filter((event) => event.organization_id === orgId).map((event) => <li className="list-item stack" key={event.id}>
              <div>
                <strong>{event.event_type}</strong>
                <dl className="work-metadata"><dt>Recorded</dt><dd>{new Date(event.created_at).toLocaleString()}</dd><dt>Actor</dt><dd>{event.actor_user_id ?? 'System'}</dd><dt>Target</dt><dd>{event.target_type ?? 'Organization'}: {event.target_id ?? orgId}</dd></dl>
              </div>
            </li>)}
          </ol>
          <div className="inline-actions">
            <button type="button" className="btn btn-secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 50))}>Previous audit page</button>
            <button type="button" className="btn btn-secondary" disabled={offset + current.page.limit >= current.page.total} onClick={() => setOffset(offset + current.page!.limit)}>Next audit page</button>
          </div>
        </> : null}
      </section>
    </section>
  )
}
