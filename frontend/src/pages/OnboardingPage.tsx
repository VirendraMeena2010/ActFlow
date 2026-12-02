import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'

export function OnboardingPage() {
  const auth = useAuth()
  const org = useOrg()
  if (!auth.user || org.access?.environment === 'employee') return null
  return <Onboarding key={`${auth.user.id}:${auth.sessionId}`} />
}

function Onboarding() {
  const auth = useAuth()
  const org = useOrg()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const mounted = useRef(false)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (busy) return
    setBusy(true); setError(null)
    try {
      await org.createOrganization({ name: name.trim(), slug: slug.trim() })
      if (mounted.current) { navigate('/start', { replace: true }) }
    } catch (err) { if (mounted.current) setError(err instanceof Error ? err.message : 'Onboarding failed.') }
    finally { if (mounted.current) setBusy(false) }
  }
  return <section className="page-section stack"><div className="af-page-header"><p className="eyebrow">Organization onboarding</p><h1>Create your organization</h1><p className="muted">Signed in as {auth.user?.email}. Your new identity becomes the organization Admin and receives no employee workspace. Employees are created by the Admin through the Admin Portal.</p></div>{error || org.error ? <p className="alert" role="alert">{error || org.error}</p> : null}<section className="card stack"><h2>Create organization as Admin</h2><p className="meta">A fresh identity can become an Admin through organization creation. It receives no employee workspace. An identity retained as an employee is rejected by the server, even after leaving an organization.</p><form className="form-row" onSubmit={submit}><label>Organization name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={255} required /></label><label>Organization slug<input value={slug} onChange={(event) => setSlug(event.target.value)} pattern="[a-z0-9]+(?:-[a-z0-9]+)*" maxLength={100} required /></label><button type="submit" disabled={busy || !name.trim() || !slug.trim()}>{busy ? 'Creating organization...' : 'Create organization'}</button></form></section>{org.access ? <div><Link className="btn btn-secondary" to="/start">Continue to Admin Portal</Link></div> : null}</section>
}
