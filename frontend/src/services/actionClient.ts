import { apiRequest } from './api'
import type {
  ActionApproveRequest,
  ActionApproveResponse,
  ActionExecuteRequest,
  ActionExecuteResponse,
  ActionListOptions,
  ActionListResponse,
  ActionParameterValidationRequest,
  ActionParameterValidationResponse,
  ActionProposal,
} from '../types/actions'

function actionPath(proposalId: string, organizationId: string): string {
  return `/actions/${encodeURIComponent(proposalId)}?${new URLSearchParams({ organization_id: organizationId })}`
}

export const actionClient = {
  list: (organizationId: string, options: ActionListOptions = {}, signal?: AbortSignal) => {
    const params = new URLSearchParams({ organization_id: organizationId })
    if (options.status !== undefined) params.set('status', options.status)
    if (options.limit !== undefined) params.set('limit', String(options.limit))
    if (options.offset !== undefined) params.set('offset', String(options.offset))
    return apiRequest<ActionListResponse>(`/actions?${params}`, { signal })
  },

  get: (organizationId: string, proposalId: string, signal?: AbortSignal) =>
    apiRequest<ActionProposal>(actionPath(proposalId, organizationId), { signal }),

  approve: (
    organizationId: string,
    proposalId: string,
    payload: ActionApproveRequest,
    signal?: AbortSignal
  ) =>
    apiRequest<ActionApproveResponse>(
      `/actions/${encodeURIComponent(proposalId)}/approve?${new URLSearchParams({ organization_id: organizationId })}`,
      { method: 'PATCH', body: JSON.stringify(payload), signal }
    ),

  reject: (
    organizationId: string,
    proposalId: string,
    expectedVersion: number,
    signal?: AbortSignal
  ) =>
    apiRequest<ActionProposal>(
      `/actions/${encodeURIComponent(proposalId)}/reject?${new URLSearchParams({
        organization_id: organizationId,
        expected_version: String(expectedVersion),
      })}`,
      { method: 'PATCH', signal }
    ),

  execute: (
    organizationId: string,
    proposalId: string,
    expectedVersion: number,
    signal?: AbortSignal
  ) => {
    const payload: ActionExecuteRequest = { expected_version: expectedVersion }
    return apiRequest<ActionExecuteResponse>(
      `/actions/${encodeURIComponent(proposalId)}/execute?${new URLSearchParams({ organization_id: organizationId })}`,
      { method: 'POST', body: JSON.stringify(payload), signal }
    )
  },

  validateParameters: (
    organizationId: string,
    payload: ActionParameterValidationRequest,
    workspaceId?: string | null,
    signal?: AbortSignal
  ) => {
    const params = new URLSearchParams({ organization_id: organizationId })
    if (workspaceId) params.set('workspace_id', workspaceId)
    return apiRequest<ActionParameterValidationResponse>(
      `/actions/validate-parameters?${params}`,
      { method: 'POST', body: JSON.stringify(payload), signal }
    )
  },
}
