import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { AuthPageLayout, PasswordField } from '../components/AuthPageLayout'
import { useAuth } from '../state/authContext'

export function LoginPage() {
  const auth = useAuth()
  const { login } = auth
  const location = useLocation()
  const destination = typeof location.state?.returnTo === 'string' && location.state.returnTo.startsWith('/invitations/accept?') ? location.state.returnTo : '/start'
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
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
      if (new TextEncoder().encode(password).length > 72) throw new Error('Password must be at most 72 UTF-8 bytes.')
      await login(email.trim(), password)
      if (auth.user?.must_change_password) {
        navigate('/change-password', { replace: true, state: { returnTo: destination } })
      } else {
        navigate(destination, { replace: true })
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Login failed'
      setError(msg)
    } finally {
      setLoading(false)
    }
  }

  if (auth.user) return <Navigate to={destination} replace />
  return (
    <AuthPageLayout>
      <form className="af-auth-form" onSubmit={handleSubmit} aria-label="Sign in" aria-busy={busy} aria-describedby={error || auth.error ? 'login-error' : undefined}>
        <h1>Welcome back</h1>
        <p className="af-auth-description">Sign in to your executive workspace.<br />Pick up the thread and keep work moving.</p>
        {error || auth.error ? <div className="af-auth-error" id="login-error" role="alert"><p>{error || auth.error}</p>{error && auth.error && error !== auth.error ? <p>{auth.error}</p> : null}</div> : null}
        {canRestoreSession ? <div className="af-auth-recovery"><button type="button" disabled={busy} onClick={auth.retryRestore}>Retry session restoration</button><button type="button" disabled={busy} onClick={auth.logout}>Sign out locally</button></div> : null}
        <fieldset className="af-auth-fields" disabled={busy} aria-label="Sign-in details">
          <div className="af-auth-field"><label htmlFor="login-email">Email</label><input className="af-auth-input" id="login-email" name="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" required /></div>
          <PasswordField id="login-password" name="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Enter your password" disabled={busy} required />
        </fieldset>
        <button className="lp-button af-auth-submit" type="submit" disabled={busy}>{busy ? <span className="af-auth-spinner" aria-hidden="true" /> : null}{loading ? 'Signing in...' : auth.loading ? 'Restoring session...' : 'Sign In'}</button>
        <p className="af-auth-switch">New to ActFlow? <Link to="/register" state={{ returnTo: destination }}>Create Admin account</Link></p>
      </form>
    </AuthPageLayout>
  )
}
