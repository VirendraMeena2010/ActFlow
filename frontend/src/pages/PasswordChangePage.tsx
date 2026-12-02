import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { AuthPageLayout, PasswordField } from '../components/AuthPageLayout'
import { useAuth } from '../state/authContext'

export function PasswordChangePage() {
  const auth = useAuth()
  const { changePassword } = auth
  const location = useLocation()
  const destination = typeof location.state?.returnTo === 'string' ? location.state.returnTo : '/start'
  const navigate = useNavigate()
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const busy = loading || auth.loading

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (busy) return
    setError('')
    setLoading(true)
    try {
      if (newPassword !== confirmPassword) throw new Error('New password and confirmation do not match.')
      if (newPassword.length < 12 || new TextEncoder().encode(newPassword).length > 72) {
        throw new Error('Use a password of at least 12 characters and at most 72 UTF-8 bytes.')
      }
      await changePassword(currentPassword, newPassword)
      navigate(destination, { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Password change failed')
    } finally {
      setLoading(false)
    }
  }

  if (!auth.user) return <Navigate to="/login" replace />
  return (
    <AuthPageLayout>
      <form className="af-auth-form" onSubmit={handleSubmit} aria-label="Change password" aria-busy={busy} aria-describedby={error ? 'password-change-error' : undefined}>
        <h1>Change your password</h1>
        <p className="af-auth-description">Your temporary password must be replaced before you can access your workspace.</p>
        {error ? <div className="af-auth-error" id="password-change-error" role="alert"><p>{error}</p></div> : null}
        <fieldset className="af-auth-fields" disabled={busy} aria-label="Password change details">
          <div className="af-auth-field"><label htmlFor="password-change-current">Current password</label><PasswordField id="password-change-current" name="current_password" autoComplete="current-password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} placeholder="Enter your current password" disabled={busy} required /></div>
          <div className="af-auth-field"><label htmlFor="password-change-new">New password</label><PasswordField id="password-change-new" name="new_password" autoComplete="new-password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} placeholder="Create a new password" disabled={busy} required minLength={12} aria-describedby="password-change-help" /></div>
          <div className="af-auth-field"><label htmlFor="password-change-confirm">Confirm new password</label><PasswordField id="password-change-confirm" name="confirm_password" autoComplete="new-password" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} placeholder="Confirm your new password" disabled={busy} required minLength={12} /></div>
        </fieldset>
        <p className="af-auth-help" id="password-change-help">At least 12 characters, at most 72 UTF-8 bytes.</p>
        <button className="lp-button af-auth-submit" type="submit" disabled={busy}>{busy ? <span className="af-auth-spinner" aria-hidden="true" /> : null}{loading ? 'Changing password...' : 'Change password'}</button>
        <p className="af-auth-switch">Already know your password? <Link to="/login">Sign In</Link></p>
      </form>
    </AuthPageLayout>
  )
}
