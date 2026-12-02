import { apiRequest } from './api'
import type { IntegrationStatus } from '../types/integration'

export const integrationClient = {
  authorize: (redirectUri: string, organizationId: string, signal?: AbortSignal) =>
    apiRequest<{ authorization_url: string; state: string }>(
      `/integrations/google/authorize?${new URLSearchParams({ redirect_uri: redirectUri, organization_id: organizationId })}`,
      { method: 'GET', signal }
    ),
  callback: (code: string, state: string, redirectUri: string, organizationId: string) =>
    apiRequest<{ status: string; integration_id: string; google_email: string }>(
      `/integrations/google/callback?${new URLSearchParams({ code, state, redirect_uri: redirectUri, organization_id: organizationId })}`,
      { method: 'GET' }
    ),
  status: (organizationId: string, signal?: AbortSignal) => apiRequest<IntegrationStatus>(`/integrations/google/status?${new URLSearchParams({ organization_id: organizationId })}`, { method: 'GET', signal }),
  disconnect: (organizationId: string, signal?: AbortSignal) =>
    apiRequest<void>(`/integrations/google/disconnect?${new URLSearchParams({ organization_id: organizationId })}`, { method: 'POST', signal }),
}
