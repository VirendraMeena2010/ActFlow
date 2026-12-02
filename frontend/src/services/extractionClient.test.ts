import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from './api'
import { extractionClient } from './extractionClient'
import type { ApproveResponse, ExtractionSuggestion } from '../types/extraction'

const suggestion: ExtractionSuggestion = {
  id: 's1',
  organization_id: 'o1',
  workspace_id: 'w1',
  conversation_id: 'c1',
  message_id: 'm1',
  kind: 'task',
  status: 'pending',
  proposed_title: 'Review proposal',
  proposed_description: 'Review the draft',
  proposed_priority: 'high',
  proposed_due_at: '2026-12-01T09:00:00+00:00',
  proposed_assigned_to: null,
  proposed_owner_id: null,
  proposed_committed_to: null,
  evidence_quote: 'Please review the proposal',
  decided_at: null,
  decided_by: null,
  version_number: 1,
  created_at: '2026-11-07T08:00:00+00:00',
  updated_at: '2026-11-07T08:00:00+00:00',
}

describe('extraction client', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    localStorage.setItem('actflow_token', 'extraction-test-token')
  })

  it('extracts suggestions from a conversation with an authorized workspace', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify({ suggestions: [suggestion], extracted_at: '2026-11-07T09:00:00+00:00' }), { status: 201 }))
    const signal = new AbortController().signal
    await expect(extractionClient.extract('c1', signal)).resolves.toMatchObject({
      suggestions: [suggestion],
      extracted_at: '2026-11-07T09:00:00+00:00',
    })
    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/extractions')
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({
      method: 'POST',
      body: JSON.stringify({ conversation_id: 'c1' }),
      signal,
      headers: { Authorization: 'Bearer extraction-test-token' },
    })
  })

  it('lists pending suggestions scoped to a conversation and workspace', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify([suggestion])))
    await expect(extractionClient.list('c1')).resolves.toEqual([suggestion])
    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/extractions')
    expect(url.searchParams.get('conversation_id')).toBe('c1')
  })

  it('approves with edited fields, expected version and workspace, returning the created record', async () => {
    const created: ApproveResponse = { kind: 'task', record_id: 't1', suggestion_id: 's1' }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(created), { status: 200 }))
    await expect(
      extractionClient.approve('s1', 'w1', { expected_version: 1, title: 'Edited', priority: 'urgent', due_at: null })
    ).resolves.toEqual(created)
    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/extractions/s1/approve')
    expect(url.searchParams.get('workspace_id')).toBe('w1')
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({
      method: 'PATCH',
      body: JSON.stringify({ expected_version: 1, title: 'Edited', priority: 'urgent', due_at: null }),
    })
  })

  it('rejects with expected version and workspace', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ ...suggestion, status: 'rejected' })))
    await expect(extractionClient.reject('s1', 'w1', 2)).resolves.toMatchObject({ status: 'rejected' })
    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/extractions/s1/reject')
    expect(url.searchParams.get('expected_version')).toBe('2')
    expect(url.searchParams.get('workspace_id')).toBe('w1')
    expect(fetchSpy.mock.calls[0][1]?.method).toBe('PATCH')
  })

  it('dismisses with expected version and workspace', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ ...suggestion, status: 'dismissed' })))
    await expect(extractionClient.dismiss('s1', 'w1', 3)).resolves.toMatchObject({ status: 'dismissed' })
    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/extractions/s1/dismiss')
    expect(url.searchParams.get('expected_version')).toBe('3')
    expect(fetchSpy.mock.calls[0][1]?.method).toBe('PATCH')
  })

  it.each([401, 403, 404, 409, 422, 502, 503])('surfaces %s failures without synthetic data', async (status) => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Extraction denied' }), { status }))
    await expect(extractionClient.extract('c1')).rejects.toMatchObject({ status, detail: 'Extraction denied' })
  })

  it('propagates network errors rather than returning empty suggestions', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(extractionClient.list('c1')).rejects.toBeInstanceOf(ApiRequestError)
  })
})

