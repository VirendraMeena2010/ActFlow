import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from './api'
import { actionClient } from './actionClient'
import type {
  ActionApproveResponse,
  ActionExecuteResponse,
  ActionProposal,
} from '../types/actions'

const proposal: ActionProposal = {
  id: 'proposal-1',
  organization_id: 'org-1',
  workspace_id: 'workspace-1',
  user_id: 'user-1',
  action_type: 'gmail.send_email',
  action_parameters: { to: ['founder@example.com'], subject: 'Hello', body: 'Message' },
  status: 'pending',
  approval_required: true,
  approved_by: null,
  approved_at: null,
  approval_parameters: null,
  approval_binding_hash: null,
  execution_result: null,
  executed_at: null,
  error_message: null,
  expires_at: null,
  created_at: '2027-01-02T10:00:00Z',
  updated_at: '2027-01-02T10:00:00Z',
  version_number: 4,
}

const page = { items: [proposal], total: 1, limit: 20, offset: 5 }

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), { status })
}

describe('actionClient', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    localStorage.setItem('actflow_token', 'action-client-test-token')
  })

  it('lists proposals with exact organization, status, and paging query parameters', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(page))
    const signal = new AbortController().signal

    await expect(
      actionClient.list('org /1', { status: 'pending', limit: 20, offset: 5 }, signal)
    ).resolves.toEqual(page)

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/actions')
    expect(Object.fromEntries(url.searchParams)).toEqual({
      organization_id: 'org /1',
      status: 'pending',
      limit: '20',
      offset: '5',
    })
    expect(fetchSpy.mock.calls[0][1]?.method).toBeUndefined()
    expect(fetchSpy.mock.calls[0][1]?.signal).toBe(signal)
    expect(page.items[0].version_number).toBe(4)
  })

  it('retrieves a proposal with organization scope and encoded id, parsing version_number', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(proposal))
    const signal = new AbortController().signal

    await expect(actionClient.get('org-1', 'proposal/1', signal)).resolves.toMatchObject({
      id: 'proposal-1',
      organization_id: 'org-1',
      version_number: 4,
    })

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/actions/proposal%2F1')
    expect(url.searchParams.get('organization_id')).toBe('org-1')
    expect(fetchSpy.mock.calls[0][1]?.signal).toBe(signal)
  })

  it('approves with PATCH, organization query, exact JSON body, and distinct response type', async () => {
    const response: ActionApproveResponse = {
      id: proposal.id,
      status: 'approved',
      approved_at: '2027-01-02T10:01:00Z',
      approved_by: 'user-1',
      approval_parameters: proposal.action_parameters,
      version_number: 5,
    }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(response))
    const signal = new AbortController().signal
    const request = { expected_version: proposal.version_number }

    await expect(actionClient.approve('org-1', proposal.id, request, signal)).resolves.toEqual(response)

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/actions/proposal-1/approve')
    expect(url.searchParams.get('organization_id')).toBe('org-1')
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({
      method: 'PATCH',
      body: JSON.stringify(request),
      signal,
    })
    expect(response.version_number).toBe(5)
  })

  it('rejects with PATCH and expected_version in the query string, not a body', async () => {
    const response = { ...proposal, status: 'rejected' as const, version_number: 5 }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(response))
    const signal = new AbortController().signal

    await expect(actionClient.reject('org-1', proposal.id, proposal.version_number, signal)).resolves.toEqual(response)

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/actions/proposal-1/reject')
    expect(Object.fromEntries(url.searchParams)).toEqual({ organization_id: 'org-1', expected_version: '4' })
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({ method: 'PATCH', signal })
    expect(fetchSpy.mock.calls[0][1]?.body).toBeUndefined()
  })

  it('executes with POST, expected_version JSON body, and distinct response type', async () => {
    const response: ActionExecuteResponse = {
      id: proposal.id,
      status: 'completed',
      execution_result: { provider_reference: 'provider-message-1' },
      executed_at: '2027-01-02T10:02:00Z',
      error_message: null,
      version_number: 7,
    }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(response))
    const signal = new AbortController().signal

    await expect(actionClient.execute('org-1', proposal.id, 5, signal)).resolves.toEqual(response)

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/actions/proposal-1/execute')
    expect(url.searchParams.get('organization_id')).toBe('org-1')
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({
      method: 'POST',
      body: JSON.stringify({ expected_version: 5 }),
      signal,
    })
    expect(response.version_number).toBe(7)
  })

  it('validates parameters with organization and optional workspace query parameters', async () => {
    const response = {
      valid: true,
      violation_category: null,
      reason: null,
      metadata: { requires_approval: true },
    }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(response))
    const signal = new AbortController().signal
    const request = { action_type: 'gmail.send_email', action_parameters: proposal.action_parameters }

    await expect(actionClient.validateParameters('org-1', request, 'workspace-1', signal)).resolves.toEqual(response)

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/actions/validate-parameters')
    expect(Object.fromEntries(url.searchParams)).toEqual({ organization_id: 'org-1', workspace_id: 'workspace-1' })
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({
      method: 'POST',
      body: JSON.stringify(request),
      signal,
    })
  })

  it.each([401, 403, 404, 409])('%s errors preserve backend detail as ApiRequestError', async (status) => {
    const detail = `Action request denied (${status})`
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse({ detail }, status))

    const result = actionClient.get('org-1', proposal.id)
    await expect(result).rejects.toMatchObject({ status, detail })
    await expect(result).rejects.toBeInstanceOf(ApiRequestError)
  })

  it.each([
    ['list', () => actionClient.list('org-1')],
    ['get', () => actionClient.get('org-1', proposal.id)],
    ['approve', () => actionClient.approve('org-1', proposal.id, { expected_version: 4 })],
    ['reject', () => actionClient.reject('org-1', proposal.id, 4)],
    ['execute', () => actionClient.execute('org-1', proposal.id, 4)],
    [
      'validateParameters',
      () => actionClient.validateParameters('org-1', { action_type: 'gmail.send_email', action_parameters: {} }),
    ],
  ])('%s propagates backend error status and detail as ApiRequestError', async (_method, request) => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({ detail: 'Proposal version mismatch. Refresh before approving.' }, 409)
    )

    const result = request()
    await expect(result).rejects.toMatchObject({
      status: 409,
      detail: 'Proposal version mismatch. Refresh before approving.',
    } satisfies Partial<ApiRequestError>)
    await expect(result).rejects.toBeInstanceOf(ApiRequestError)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it('propagates AbortSignal through each request without altering expected versions', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => jsonResponse(proposal))
    const signal = new AbortController().signal

    await actionClient.list('org-1', {}, signal)
    await actionClient.get('org-1', proposal.id, signal)
    await actionClient.approve('org-1', proposal.id, { expected_version: 4 }, signal)
    await actionClient.reject('org-1', proposal.id, 4, signal)
    await actionClient.execute('org-1', proposal.id, 4, signal)
    await actionClient.validateParameters('org-1', { action_type: 'x', action_parameters: {} }, undefined, signal)

    expect(fetchSpy).toHaveBeenCalledTimes(6)
    expect(fetchSpy.mock.calls.every(([, init]) => init?.signal === signal)).toBe(true)
    expect(JSON.parse(String(fetchSpy.mock.calls[2][1]?.body))).toEqual({ expected_version: 4 })
    expect(new URL(String(fetchSpy.mock.calls[3][0]), 'http://localhost').searchParams.get('expected_version')).toBe('4')
    expect(JSON.parse(String(fetchSpy.mock.calls[4][1]?.body))).toEqual({ expected_version: 4 })
  })
})
