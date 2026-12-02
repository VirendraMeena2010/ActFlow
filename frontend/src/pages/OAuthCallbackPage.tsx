import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'

import { integrationClient } from '../services/integrationClient'
import { completeGoogleAuthorization } from '../services/oauthSession'
import { ApiRequestError } from '../services/api'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'

export function OAuthCallbackPage() {
  const auth = useAuth()
  const org = useOrg()
  return <OAuthCallbackSession key={`${auth.user?.id}:${auth.sessionId}:${org.currentOrgId}`} />
}

function OAuthCallbackSession() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const auth = useAuth()
  const org = useOrg()
  const [error, setError] = useState<string | null>(null)
  const [connected, setConnected] = useState(false)
  const [googleEmail, setGoogleEmail] = useState<string | null>(null)
  const [checking, setChecking] = useState(false)
  const code = searchParams.get('code')
  const state = searchParams.get('state')
  const denied = searchParams.has('error')
  const mounted = useRef(false)
  const statusRequest = useRef<AbortController | null>(null)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; statusRequest.current?.abort() } }, [])

  useEffect(() => {
    let cancelled = false
    setConnected(false); setError(null); setGoogleEmail(null)
    if (!auth.user || !auth.sessionId || !org.currentOrgId) return
    if (denied) { setError('Google authorization was not granted. Restart the connection if you want to connect.'); return }
    if (!code || !state) {
      if (!cancelled) setError('Missing OAuth code or state parameter.')
      return
    }

    try {
      completeGoogleAuthorization(code, state, { userId: auth.user.id, sessionId: auth.sessionId, organizationId: org.currentOrgId })
       .then((result) => {
         if (result.status !== 'connected') throw new Error('The backend did not confirm a connected Google account.')
        if (!cancelled) {
          setConnected(true)
          setGoogleEmail(result.google_email ?? null)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          const message = err instanceof ApiRequestError ? err.detail : err instanceof Error ? err.message : 'Unable to complete Google connection.'
          setError(message)
        }
      })
    } catch (err) { setError(err instanceof Error ? err.message : 'Invalid OAuth callback context.') }

    return () => {
      cancelled = true
    }
  }, [code, state, denied, auth.user?.id, auth.sessionId, org.currentOrgId])

  async function reconcile() {
    if (!org.currentOrgId || statusRequest.current) return
    const orgId = org.currentOrgId
    setChecking(true)
    const controller = new AbortController()
    statusRequest.current = controller
    try {
      const status = await integrationClient.status(orgId, controller.signal)
      if (!mounted.current || controller.signal.aborted) return
      if (status.connected) { setConnected(true); setGoogleEmail(status.google_email); setError(null) }
      else setError('The backend confirms this organization is not connected. Restart from Daily Workspace.')
    } catch (err) { if (mounted.current && !controller.signal.aborted) setError(err instanceof Error ? err.message : 'Connection status is unavailable.') }
    finally { if (statusRequest.current === controller) statusRequest.current = null; if (mounted.current && !controller.signal.aborted) setChecking(false) }
  }

  if (error) {
    return (
      <section className="page-section stack">
        <p className="eyebrow">Google connection</p>
        <h1>Connection failed</h1>
        <p className="alert" role="alert">{error}</p>
        <p className="meta">The OAuth callback could not be completed. Try connecting again from the Daily Workspace.</p>
        <button type="button" className="btn btn-secondary" onClick={() => void reconcile()} disabled={checking}>{checking ? 'Checking...' : 'Check confirmed connection status'}</button>
        <button type="button" className="btn" onClick={() => navigate('/daily')}>
          Back to Daily Workspace
        </button>
      </section>
    )
  }

  if (connected) {
    return (
      <section className="page-section stack">
        <p className="eyebrow">Google connection</p>
        <h1>Google account connected</h1>
        {googleEmail ? <p className="meta">Connected as {googleEmail}.</p> : null}
        <p className="meta">Calendar events and email will appear in your Daily Cockpit.</p>
        <button type="button" className="btn" onClick={() => navigate('/daily')}>
          Back to Daily Workspace
        </button>
      </section>
    )
  }

  return (
    <section className="page-section stack">
      <p className="eyebrow">Google connection</p>
      <h1>Connecting...</h1>
      <p className="muted" role="status">Completing Google OAuth connection.</p>
    </section>
  )
}
