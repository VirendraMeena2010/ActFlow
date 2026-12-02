import { StrictMode } from 'react'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { clearToken, getSessionId, setToken } from '../services/api'
import { integrationClient } from '../services/integrationClient'
import { completeGoogleAuthorization, storeGoogleAuthorization } from '../services/oauthSession'
import { AuthContext } from '../state/authContext'
import { OrgContext } from '../state/orgContext'
import { deferred, memoryAuthState, memoryOrgState } from '../test/memoryFixtures'
import { OAuthCallbackPage } from './OAuthCallbackPage'

vi.mock('../services/integrationClient', () => ({ integrationClient: { callback: vi.fn(), status: vi.fn() } }))
const callbackResult = { status: 'connected', integration_id: 'integration-1', google_email: 'connected@example.test' }
const redirectUri = `${window.location.origin}/integrations/google/callback`
function context() { return { userId: 'u1', organizationId: 'o1', sessionId: getSessionId()! } }
function authorize() { storeGoogleAuthorization(context(), redirectUri, { authorization_url: 'https://accounts.google.com/o/oauth2/v2/auth?state=server-state', state: 'server-state' }) }
function renderCallback(strict = false, path = '/integrations/google/callback?code=synthetic-code&state=server-state') {
  const auth = memoryAuthState({ sessionId: getSessionId() })
  const org = memoryOrgState()
  const tree = (scope = org, identity = auth) => {
    const page = <MemoryRouter initialEntries={[path]}><AuthContext.Provider value={identity}><OrgContext.Provider value={scope}><OAuthCallbackPage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
    return strict ? <StrictMode>{page}</StrictMode> : page
  }
  const view = render(tree())
  return { ...view, changeContext: (scope: ReturnType<typeof memoryOrgState>, identity = auth) => view.rerender(tree(scope, identity)) }
}

describe('Server-bound Google OAuth callback', () => {
  beforeEach(() => { vi.resetAllMocks(); localStorage.clear(); sessionStorage.clear(); setToken('synthetic-session-token'); vi.mocked(integrationClient.callback).mockResolvedValue(callbackResult) })

  it('exchanges the server state once under StrictMode and preserves org/redirect/session binding', async () => {
    authorize()
    renderCallback(true)
    await screen.findByRole('heading', { name: 'Google account connected' })
    expect(integrationClient.callback).toHaveBeenCalledTimes(1)
    expect(integrationClient.callback).toHaveBeenCalledWith('synthetic-code', 'server-state', redirectUri, 'o1')
    expect(sessionStorage.getItem('actflow_oauth_pending')).toBeNull()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it.each(['state', 'organization', 'user', 'session'] as const)('rejects mismatched %s without sending a code to the API', (changed) => {
    authorize()
    const original = context()
    const args = changed === 'organization' ? { ...original, organizationId: 'o2' } : changed === 'user' ? { ...original, userId: 'u2' } : changed === 'session' ? { ...original, sessionId: 'another-session' } : original
    expect(() => completeGoogleAuthorization('synthetic-code', changed === 'state' ? 'client-made-state' : 'server-state', args)).toThrow('does not match')
    expect(integrationClient.callback).not.toHaveBeenCalled()
  })

  it('does not reconnect by replaying a consumed callback after remount', async () => {
    authorize()
    const { unmount } = renderCallback()
    await screen.findByRole('heading', { name: 'Google account connected' })
    unmount(); renderCallback()
    expect(await screen.findByRole('alert')).toHaveTextContent('does not match')
    expect(integrationClient.callback).toHaveBeenCalledTimes(1)
  })

  it('invalidates stored state on logout and rejects expired authorization', () => {
    authorize()
    const original = context()
    clearToken()
    expect(() => completeGoogleAuthorization('synthetic-code', 'server-state', original)).toThrow('does not match')
    setToken('synthetic-session-token'); authorize()
    const pending = JSON.parse(sessionStorage.getItem('actflow_oauth_pending')!)
    sessionStorage.setItem('actflow_oauth_pending', JSON.stringify({ ...pending, startedAt: Date.now() - 16 * 60 * 1000 }))
    expect(() => completeGoogleAuthorization('synthetic-code', 'server-state', context())).toThrow('does not match')
    expect(integrationClient.callback).not.toHaveBeenCalled()
  })

  it('does not store mismatched server URL state or redirect to a non-Google URL', () => {
    expect(() => storeGoogleAuthorization(context(), redirectUri, { authorization_url: 'https://accounts.google.com/o/oauth2/v2/auth?state=other', state: 'server-state' })).toThrow('invalid')
    expect(() => storeGoogleAuthorization(context(), redirectUri, { authorization_url: 'https://example.test/steal?state=server-state', state: 'server-state' })).toThrow('invalid')
    expect(sessionStorage.getItem('actflow_oauth_pending')).toBeNull()
  })

  it('does not expose an old callback success after an organization switch', async () => {
    const pending = deferred<typeof callbackResult>()
    vi.mocked(integrationClient.callback).mockReturnValueOnce(pending.promise)
    authorize()
    const { changeContext } = renderCallback()
    await waitFor(() => expect(integrationClient.callback).toHaveBeenCalledTimes(1))
    changeContext(memoryOrgState({ currentOrgId: 'o2', currentOrg: { ...memoryOrgState().currentOrg!, id: 'o2' }, access: { ...memoryOrgState().access!, organization_id: 'o2' } }))
    await act(async () => pending.resolve(callbackResult))
    expect(screen.queryByText('Connected as connected@example.test.')).not.toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('does not match')
  })

  it('reconciles a failed code exchange using confirmed status without replaying the exchange', async () => {
    authorize()
    vi.mocked(integrationClient.callback).mockRejectedValueOnce(new Error('Connection response unavailable'))
    vi.mocked(integrationClient.status).mockResolvedValueOnce({ connected: true, provider: 'google', google_email: 'confirmed@example.test', last_synced_at: null, services: { gmail: { connected: true }, calendar: { connected: true } } })
    renderCallback()
    await screen.findByRole('alert')
    await userEvent.click(screen.getByRole('button', { name: 'Check confirmed connection status' }))
    await screen.findByRole('heading', { name: 'Google account connected' })
    expect(integrationClient.callback).toHaveBeenCalledTimes(1)
    expect(integrationClient.status).toHaveBeenCalledWith('o1', expect.any(AbortSignal))
  })
})
