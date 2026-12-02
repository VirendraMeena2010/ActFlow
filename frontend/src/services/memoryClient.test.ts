import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from './api'
import { memoryClient } from './memoryClient'
import { memoryFixture } from '../test/memoryFixtures'

describe('memoryClient', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    localStorage.setItem('actflow_token', 'memory-test-token')
  })

  it('lists with authorized workspace, bounded paging, and no implicit status filter', async () => {
    const page = { items: [memoryFixture()], total: 1, limit: 50, offset: 0 }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(page)))
    await expect(memoryClient.list('w /1')).resolves.toEqual(page)
    const [input, init] = fetchSpy.mock.calls[0]
    const params = new URL(String(input), 'http://localhost').searchParams
    expect(params.get('workspace_id')).toBe('w /1')
    expect(params.get('limit')).toBe('50')
    expect(params.get('offset')).toBe('0')
    expect(params.has('status')).toBe(false)
    expect(init?.headers).toMatchObject({ Authorization: 'Bearer memory-test-token' })
  })

  it('passes category, scope, status filters and clamps paging inputs', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 })))
    await memoryClient.list('w1', { memory_type: 'founder_profile', scope: 'private', status: 'excluded', limit: 1000, offset: -10 })
    const params = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost').searchParams
    expect(Object.fromEntries(params)).toEqual({ workspace_id: 'w1', limit: '50', offset: '0', memory_type: 'founder_profile', scope: 'private', status: 'excluded' })
  })

  it('creates private by default and sends only explicit manual creation parameters', async () => {
    const memory = memoryFixture()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(memory), { status: 201 }))
    const payload = { workspace_id: 'w1', memory_type: 'business_knowledge' as const, content: 'Approved fact', source_message_id: 'message-1' }
    await expect(memoryClient.create(payload)).resolves.toEqual(memory)
    expect(fetchSpy.mock.calls[0][1]?.method).toBe('POST')
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ ...payload, scope: 'private' })
    expect(localStorage.length).toBe(1)
    expect(localStorage.getItem('actflow_token')).toBe('memory-test-token')
  })

  it('preserves an explicitly chosen shared scope', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(memoryFixture({ scope: 'organization' })), { status: 201 }))
    await memoryClient.create({ workspace_id: 'w1', scope: 'organization', memory_type: 'founder_profile', content: 'Explicit shared preference' })
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body)).scope).toBe('organization')
  })

  it('fetches versions and sends expected versions for correction, supersession, and hard deletion', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => init?.method === 'DELETE'
      ? new Response(null, { status: 204 })
      : new Response(JSON.stringify(memoryFixture())))
    const signal = new AbortController().signal
    await memoryClient.get('memory/1', 'w 1', signal)
    const correction = { expected_version: 7, content: 'Corrected fact', summary: null, valid_until: null, change_reason: 'Correct an inaccurate fact' }
    await memoryClient.update('memory/1', 'w 1', correction, signal)
    const supersession = { expected_version: 8, content: 'New direction', change_reason: 'Direction changed' }
    await memoryClient.supersede('memory/1', 'w 1', supersession, signal)
    await expect(memoryClient.delete('memory/1', 'w 1', 9, signal)).resolves.toBeUndefined()
    expect(String(fetchSpy.mock.calls[0][0])).toContain('/memories/memory%2F1?workspace_id=w+1')
    expect(JSON.parse(String(fetchSpy.mock.calls[1][1]?.body))).toEqual(correction)
    expect(String(fetchSpy.mock.calls[2][0])).toContain('/memories/memory%2F1/supersede?workspace_id=w+1')
    expect(JSON.parse(String(fetchSpy.mock.calls[2][1]?.body))).toEqual(supersession)
    expect(String(fetchSpy.mock.calls[3][0])).toContain('workspace_id=w+1&expected_version=9')
    expect(fetchSpy.mock.calls[3][1]?.method).toBe('DELETE')
    expect(fetchSpy.mock.calls.every(([, init]) => init?.signal === signal)).toBe(true)
  })

  it('searches lexically with bounded results and supplied metadata only', async () => {
    const result = { items: [{ memory: memoryFixture(), score: 2 }], method: 'lexical' }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(result)))
    const signal = new AbortController().signal
    const payload = { workspace_id: 'w1', query: 'target market', memory_type: 'business_knowledge' as const, scope: 'private' as const, source_type: 'conversation' as const, updated_since: '2026-11-01T00:00:00Z', limit: 400 }
    await expect(memoryClient.search(payload, signal)).resolves.toEqual(result)
    expect(String(fetchSpy.mock.calls[0][0])).toMatch(/\/memories\/search$/)
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ ...payload, limit: 20 })
    expect(fetchSpy.mock.calls[0][1]?.signal).toBe(signal)
  })

  it('surfaces 409 without automatic retry or overwrite', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Stale memory version' }), { status: 409 }))
    await expect(memoryClient.update('memory-1', 'w1', { expected_version: 1, status: 'excluded' })).rejects.toMatchObject({ status: 409, detail: 'Stale memory version' })
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it('does not turn denied or network failures into success', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Not allowed' }), { status: 403 }))
    await expect(memoryClient.delete('memory-1', 'w1', 1)).rejects.toBeInstanceOf(ApiRequestError)
    fetchSpy.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(memoryClient.list('w1')).rejects.toMatchObject({ status: 0 })
  })

  it('preserves org-only Admin context and explicit org+workspace management on every memory query', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => init?.method === 'DELETE' ? new Response(null, { status: 204 }) : new Response(JSON.stringify(memoryFixture())))
    await memoryClient.get('m1', { organization_id: 'o1' })
    await memoryClient.update('m1', { organization_id: 'o1' }, { expected_version: 1, summary: null })
    await memoryClient.supersede('m1', { organization_id: 'o1', workspace_id: 'w1' }, { expected_version: 2, content: 'Reviewed replacement', change_reason: 'Updated fact' })
    await memoryClient.delete('m1', { organization_id: 'o1' }, 3)
    expect(Object.fromEntries(new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost').searchParams)).toEqual({ organization_id: 'o1' })
    expect(Object.fromEntries(new URL(String(fetchSpy.mock.calls[2][0]), 'http://localhost').searchParams)).toEqual({ organization_id: 'o1', workspace_id: 'w1' })
    expect(String(fetchSpy.mock.calls[3][0])).toContain('organization_id=o1&expected_version=3')
  })
})
