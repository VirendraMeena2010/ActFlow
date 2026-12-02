import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { AuthPageLayout, PasswordField } from '../components/AuthPageLayout'
import { useAuth } from '../state/authContext'

export function RegisterPage() {
  const auth = useAuth()
  const { register } = auth
  const location = useLocation()
  const destination = typeof location.state?.returnTo === 'string' && location.state.returnTo.startsWith('/invitations/accept?') ? location.state.returnTo : '/start'
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const busy = loading || auth.loading
  const canRestoreSession = !!(auth.error && localStorage.getItem('actflow_token'))

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (busy) return
    setError('')
    setLoading(true)
    try {
      if (password.length < 12 || new TextEncoder().encode(password).length > 72) throw new Error('Use a password of at least 12 characters and at most 72 UTF-8 bytes.')
      await register(email.trim(), password, displayName.trim())
      navigate(destination, { replace: true })
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Registration failed'
      setError(msg)
    } finally {
      setLoading(false)
    }
  }

  if (auth.user) return <Navigate to={destination} replace />
  return (
    <AuthPageLayout>
      <form className="af-auth-form" onSubmit={handleSubmit} aria-label="Register account" aria-busy={busy} aria-describedby={error || auth.error ? 'register-error' : undefined}>
        <h1>Create your Admin account</h1>
        <p className="af-auth-description">Start with your Admin identity.<br />Your organization and workspace come next.</p>
        {error || auth.error ? <div className="af-auth-error" id="register-error" role="alert"><p>{error || auth.error}</p>{error && auth.error && error !== auth.error ? <p>{auth.error}</p> : null}</div> : null}
        {canRestoreSession ? <div className="af-auth-recovery"><button type="button" disabled={busy} onClick={auth.retryRestore}>Retry session restoration</button><button type="button" disabled={busy} onClick={auth.logout}>Sign out locally</button></div> : null}
        <fieldset className="af-auth-fields" disabled={busy} aria-label="Account details">
          <div className="af-auth-field"><label htmlFor="register-email">Email</label><input className="af-auth-input" id="register-email" name="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" required /></div>
          <div className="af-auth-field"><label htmlFor="register-name">Display name</label><input className="af-auth-input" id="register-name" name="display_name" autoComplete="name" value={displayName} onChange={(e) => setDisplayName(e.target.value)} placeholder="Your name" required maxLength={255} /></div>
          <PasswordField id="register-password" name="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Create a strong password" disabled={busy} required minLength={12} aria-describedby="password-help" />
        </fieldset>
        <p className="af-auth-help" id="password-help">At least 12 characters, at most 72 UTF-8 bytes.</p>
        <button className="lp-button af-auth-submit" type="submit" disabled={busy}>{busy ? <span className="af-auth-spinner" aria-hidden="true" /> : null}{loading ? 'Creating account...' : auth.loading ? 'Restoring session...' : 'Create Account'}</button>
        <p className="af-auth-enrollment-note">Your organization and workspace are created during Admin onboarding, not account creation.</p>
        <p className="af-auth-switch">Already have an Admin account? <Link to="/login" state={{ returnTo: destination }}>Sign In</Link></p>
      </form>
    </AuthPageLayout>
  )
}
