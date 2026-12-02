import { describe, expect, it, vi } from 'vitest'
import { integrationClient } from './integrationClient'

vi.mock('./api', () => ({
  apiRequest: vi.fn(),
}))

import { apiRequest } from './api'

describe('integrationClient', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('authorize calls apiRequest with correct URL', async () => {
    vi.mocked(apiRequest).mockResolvedValue({
      authorization_url: 'https://accounts.google.com/o/oauth2/v2/auth?state=test',
      state: 'test',
    })
    const result = await integrationClient.authorize('https://example.com/callback', 'org-1')
    expect(apiRequest).toHaveBeenCalledWith(
      '/integrations/google/authorize?redirect_uri=https%3A%2F%2Fexample.com%2Fcallback&organization_id=org-1',
      { method: 'GET', signal: undefined }
    )
    expect(result.state).toBe('test')
  })

  it('callback calls apiRequest with correct URL', async () => {
    vi.mocked(apiRequest).mockResolvedValue({
      status: 'connected',
      integration_id: 'abc-123',
      google_email: 'user@example.com',
    })
    const result = await integrationClient.callback('code-123', 'state-123', 'https://example.com/callback', 'org-1')
    expect(apiRequest).toHaveBeenCalledWith(
      '/integrations/google/callback?code=code-123&state=state-123&redirect_uri=https%3A%2F%2Fexample.com%2Fcallback&organization_id=org-1',
      { method: 'GET' }
    )
    expect(result.status).toBe('connected')
  })

  it('status calls apiRequest with GET', async () => {
    vi.mocked(apiRequest).mockResolvedValue({
      connected: true,
      provider: 'google',
      google_email: 'user@example.com',
      last_synced_at: null,
      services: { gmail: { connected: true }, calendar: { connected: true } },
    })
    const result = await integrationClient.status('org-1')
    expect(apiRequest).toHaveBeenCalledWith('/integrations/google/status?organization_id=org-1', { method: 'GET', signal: undefined })
    expect(result.connected).toBe(true)
  })

  it('disconnect calls apiRequest with POST', async () => {
    vi.mocked(apiRequest).mockResolvedValue(null)
    await integrationClient.disconnect('org-1')
    expect(apiRequest).toHaveBeenCalledWith('/integrations/google/disconnect?organization_id=org-1', { method: 'POST', signal: undefined })
  })
})
