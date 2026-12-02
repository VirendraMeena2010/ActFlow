import { getSessionId } from './api'
import { integrationClient } from './integrationClient'

const STORAGE_KEY = 'actflow_oauth_pending'
export interface OAuthContext { userId: string; organizationId: string; sessionId: string }
interface PendingOAuth extends OAuthContext { state: string; redirectUri: string; startedAt: number }
let callbackFlight: { key: string; promise: ReturnType<typeof integrationClient.callback> } | null = null

export function storeGoogleAuthorization(context: OAuthContext, redirectUri: string, result: { authorization_url: string; state: string }) {
  const url = new URL(result.authorization_url)
  if (!result.state || url.protocol !== 'https:' || url.hostname !== 'accounts.google.com' || url.searchParams.get('state') !== result.state) throw new Error('The server returned an invalid Google authorization response.')
  if (getSessionId() !== context.sessionId) throw new Error('Your login session changed. Restart the connection flow.')
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...context, state: result.state, redirectUri, startedAt: Date.now() } satisfies PendingOAuth))
}

export function redirectToGoogle(url: string) { window.location.assign(url) }

export function completeGoogleAuthorization(code: string, state: string, context: OAuthContext) {
  let pending: PendingOAuth | null = null
  try { pending = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null') as PendingOAuth | null } catch { /* Invalid browser state is never trusted. */ }
  if (!pending || pending.state !== state || pending.userId !== context.userId || pending.organizationId !== context.organizationId || pending.sessionId !== context.sessionId || getSessionId() !== context.sessionId || pending.redirectUri !== `${window.location.origin}/integrations/google/callback` || !Number.isFinite(pending.startedAt) || Date.now() - pending.startedAt > 15 * 60 * 1000 || pending.startedAt > Date.now()) throw new Error('OAuth state, organization, or login session does not match. Restart the connection from this organization.')
  const key = JSON.stringify([code, state, context.userId, context.organizationId, context.sessionId])
  if (callbackFlight?.key === key) return callbackFlight.promise
  // StrictMode setups share one exchange; cleanup never resubmits a consumed OAuth code.
  const promise = integrationClient.callback(code, state, pending.redirectUri, context.organizationId).finally(() => {
    try {
      const current = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? 'null') as PendingOAuth | null
      if (current?.state === state && current.sessionId === context.sessionId) sessionStorage.removeItem(STORAGE_KEY)
    } catch { sessionStorage.removeItem(STORAGE_KEY) }
  })
  callbackFlight = { key, promise }
  return promise
}
