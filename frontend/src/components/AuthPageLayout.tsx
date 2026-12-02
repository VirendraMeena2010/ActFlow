import { useState, type InputHTMLAttributes, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

import '../pages/landing.css'
import '../pages/auth.css'

export function AuthPageLayout({ children }: { children: ReactNode }) {
  return (
    <div className="landing-page af-auth-page">
      <a className="lp-skip-link" href="#auth-main">Skip to main content</a>
      <header className="af-auth-header">
        <div className="lp-container af-auth-header-inner">
          <Link className="lp-brand" to="/" aria-label="ActFlow home"><img src="/favicon.svg" width="32" height="32" alt="" />ActFlow</Link>
          <Link className="af-auth-back" to="/">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M19 12H5m6-6-6 6 6 6" /></svg>
            Back to ActFlow
          </Link>
        </div>
      </header>
      <main className="lp-container af-auth-stage" id="auth-main" tabIndex={-1}>
        <aside className="af-auth-story" aria-labelledby="auth-story-heading">
          <div>
            <p className="lp-eyebrow">YOUR BUSINESS, IN SYNC</p>
            <h2 id="auth-story-heading">Your business,<br />in context.<span>Your next move,<br />in focus.</span></h2>
            <p className="af-auth-story-copy">A clearer thread through your conversations, commitments and working day.</p>
          </div>
          <ul className="af-auth-principles"><li>Connected context</li><li>Thoughtful assistance</li><li>You stay in control</li></ul>
        </aside>
        <div className="af-auth-form-column">{children}</div>
      </main>
      <footer className="lp-container af-auth-footer"><p>AI Executive Assistant &amp; Organizational Workspace</p><span>Your business, in sync.</span></footer>
    </div>
  )
}

export function PasswordField({ id, disabled, ...props }: Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> & { id: string }) {
  const [visible, setVisible] = useState(false)
  return (
    <div className="af-auth-field">
      <label htmlFor={id}>Password</label>
      <div className="af-auth-password">
        <input {...props} className="af-auth-input" id={id} disabled={disabled} type={visible ? 'text' : 'password'} autoCapitalize="none" autoCorrect="off" spellCheck={false} />
        <button className="af-password-toggle" type="button" aria-label={visible ? 'Hide password' : 'Show password'} aria-controls={id} aria-pressed={visible} disabled={disabled} onClick={() => setVisible(!visible)}>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z" /><circle cx="12" cy="12" r="2.5" />{visible ? <path d="m3 3 18 18" /> : null}</svg>
        </button>
      </div>
    </div>
  )
}
