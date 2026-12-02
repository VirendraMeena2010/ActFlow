import { useEffect, useRef, useState } from 'react'
import { useOrg } from '../state/orgContext'
import type { EmployeeCreateInput } from '../types/api'
// Fixed: Importing the correct named function 'apiRequest' from your api utility file
import { apiRequest } from '../services/api' 

const errMsg = (err: unknown) => err instanceof Error ? err.message : 'Operation failed.'

export function EmployeeCreateForm({ orgId }: { orgId: string }) {
  const org = useOrg()
  const [displayName, setDisplayName] = useState('')
  const [position, setPosition] = useState('')
  const [email, setEmail] = useState('')
  const [temporaryPassword, setTemporaryPassword] = useState('')
  const [workspaceId, setWorkspaceId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const mounted = useRef(false)
  
  useEffect(() => { 
    mounted.current = true; 
    return () => { mounted.current = false } 
  }, [])
  
  const workspaces = org.workspaces.filter((ws) => ws.organization_id === orgId && ws.status === 'active')

  async function create(event: React.FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true); setError(null); setSuccess(null)
    try {
      const payload: EmployeeCreateInput = {
        email: email.trim(),
        display_name: displayName.trim(),
        position: position.trim() || null,
        temporary_password: temporaryPassword,
        workspace_id: workspaceId,
      }
      
      // Fixed: Using apiRequest with method POST and body mapping.
      // Note: We use `/organizations/...` because `API_BASE_URL` already includes `/api/v1`
      await apiRequest<void>(`/organizations/${orgId}/employees`, {
        method: 'POST',
        body: JSON.stringify(payload)
      })
      
      if (!mounted.current) return
      setSuccess(`Employee account created for ${payload.email}. Temporary password must be changed at first login. Share credentials manually with the employee.`)
      setDisplayName(''); setPosition(''); setEmail(''); setTemporaryPassword(''); setWorkspaceId('')
    } catch (err) { 
      if (mounted.current) setError(errMsg(err)) 
    } finally { 
      if (mounted.current) setBusy(false) 
    }
  }

  if (!org.currentOrg || org.access?.environment !== 'admin') return null
  
  return (
    <section className="card stack" aria-label="Create employee">
      <h2>Create employee</h2>
      <p className="meta">Creates a new employee account in this organization. The employee receives a temporary password and must change it at first login. Admin manually shares credentials; no invitation email is sent.</p>
      {error ? <p className="alert" role="alert">{error}</p> : null}
      {success ? <p className="success" role="status">{success}</p> : null}
      <form className="form-row" onSubmit={create}>
        <label>
          Full name
          <input value={displayName} onChange={(event) => setDisplayName(event.target.value)} placeholder="Alex Morgan" maxLength={255} required />
        </label>
        <label>
          Position
          <input value={position} onChange={(event) => setPosition(event.target.value)} placeholder="e.g. Head of Product" maxLength={255} />
        </label>
        <label>
          Email
          <input value={email} onChange={(event) => setEmail(event.target.value)} type="email" placeholder="employee@example.com" required autoComplete="off" />
        </label>
        <label>
          Temporary password
          <input value={temporaryPassword} onChange={(event) => setTemporaryPassword(event.target.value)} type="password" placeholder="At least 12 characters" required minLength={12} maxLength={72} />
        </label>
        <label>
          Workspace assignment
          <select value={workspaceId} onChange={(event) => setWorkspaceId(event.target.value)} required>
            <option value="">Assign to a workspace</option>
            {workspaces.map((ws) => <option key={ws.id} value={ws.id}>{ws.name || ws.id}</option>)}
          </select>
        </label>
        <button type="submit" disabled={busy || !displayName.trim() || !email.trim() || !temporaryPassword || !workspaceId || workspaces.length === 0}>
          {busy ? 'Creating employee...' : 'Create employee'}
        </button>
      </form>
      <p className="muted">The employee cannot sign up, join another organization, or switch workspaces. Workspace assignment is managed exclusively by the Admin.</p>
    </section>
  )
}
