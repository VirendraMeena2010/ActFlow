import { useEffect, useRef, useState } from 'react'
import { useOrg } from '../state/orgContext'

export function WorkspaceCreateForm() {
  const org = useOrg()
  const [name, setName] = useState('')
  const [timezone, setTimezone] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const mounted = useRef(false)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  if (!org.currentOrg || !org.access?.can_create_workspaces) return null
  const organization = org.currentOrg
  async function create(event: React.FormEvent) {
    event.preventDefault()
    if (busy || !org.access?.can_create_workspaces) return
    setBusy(true); setError(null); setSuccess(null)
    try {
      const workspace = await org.createWorkspace(organization.id, { workspace_type: 'general', name: name.trim(), timezone: timezone.trim() || organization.timezone })
      if (!mounted.current) return
      setName(''); setTimezone('')
      setSuccess(`Workspace ${workspace.name || workspace.id} created. Creation does not assign you, select the workspace, or move any employee. An Admin must explicitly assign employees.`)
    } catch (err) { if (mounted.current) setError(err instanceof Error ? err.message : 'Workspace creation failed.') }
    finally { if (mounted.current) setBusy(false) }
  }
  return <section className="card stack" aria-label="Create workspace"><h2>Create workspace</h2><p className="meta">A workspace contains both Daily and General environments. Your current assignment remains unchanged.</p>{error ? <p className="alert" role="alert">{error}</p> : null}{success ? <p className="success" role="status">{success}</p> : null}<form className="form-row" onSubmit={create}><label>New workspace name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={255} required /></label><label>Workspace timezone<input value={timezone} onChange={(event) => setTimezone(event.target.value)} placeholder={organization.timezone} maxLength={64} /></label><button type="submit" disabled={busy || org.loading}>{busy ? 'Creating workspace...' : 'Create workspace'}</button></form></section>
}
