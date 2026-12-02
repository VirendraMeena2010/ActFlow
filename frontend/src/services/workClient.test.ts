import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from './api'
import { commitmentClient, taskClient } from './workClient'
import { commitmentFixture, taskFixture } from '../test/workFixtures'

describe('work clients', () => {
  beforeEach(() => { vi.restoreAllMocks(); localStorage.clear(); localStorage.setItem('actflow_token', 'work-test-token') })

  it('creates tasks with medium priority and no assignment, never including inferred or backend-owned fields', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(taskFixture()), { status: 201 }))
    const signal = new AbortController().signal
    const payload = { workspace_id: 'w1', title: 'Approved task', description: null, due_at: null, source_message_id: 'message-1' }
    await taskClient.create(payload, signal)
    expect(String(fetchSpy.mock.calls[0][0])).toMatch(/\/tasks$/)
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ priority: 'medium', assigned_to: null, ...payload })
    expect(fetchSpy.mock.calls[0][1]?.headers).toMatchObject({ Authorization: 'Bearer work-test-token' })
    expect(fetchSpy.mock.calls[0][1]?.signal).toBe(signal)
    expect(localStorage.length).toBe(1)
  })

  it('creates commitments with caller-owned default semantics, not task-only fields or a status', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(commitmentFixture()), { status: 201 }))
    await commitmentClient.create({ workspace_id: 'w1', title: 'Explicit obligation', committed_to: 'Customer' })
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ priority: 'medium', workspace_id: 'w1', title: 'Explicit obligation', committed_to: 'Customer' })
  })

  it('lists separate record types with exact filters, authorized workspace and bounded paging', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 })))
    await taskClient.list('w /1', { status: 'completed', priority: 'urgent', due_before: '2027-01-02T00:00:00Z', due_after: '2026-11-01T00:00:00Z', assigned_to: 'u2', commitment_id: 'c1', limit: 1000, offset: -1 })
    const taskUrl = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(Object.fromEntries(taskUrl.searchParams)).toEqual({ workspace_id: 'w /1', limit: '100', offset: '0', status: 'completed', priority: 'urgent', due_before: '2027-01-02T00:00:00Z', due_after: '2026-11-01T00:00:00Z', assigned_to: 'u2', commitment_id: 'c1' })
    await commitmentClient.list('w1', { status: 'fulfilled', owner_id: 'u2', committed_to: 'A & B', task_id: 't1', source_type: 'conversation', offset: 50 })
    expect(Object.fromEntries(new URL(String(fetchSpy.mock.calls[1][0]), 'http://localhost').searchParams)).toEqual({ workspace_id: 'w1', limit: '50', offset: '50', status: 'fulfilled', owner_id: 'u2', committed_to: 'A & B', task_id: 't1', source_type: 'conversation' })
  })

  it('preserves expected versions and null clearing for updates while keeping status-only payloads separate', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response(JSON.stringify(taskFixture())))
    const patch = { expected_version: 3, description: null, assigned_to: null, due_at: null, scheduled_at: null }
    await taskClient.update('task/1', 'w 1', patch)
    expect(String(fetchSpy.mock.calls[0][0])).toContain('/tasks/task%2F1?workspace_id=w+1')
    expect(fetchSpy.mock.calls[0][1]?.method).toBe('PATCH')
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual(patch)
    await commitmentClient.update('commitment-1', 'w1', { expected_version: 4, status: 'fulfilled' })
    expect(JSON.parse(String(fetchSpy.mock.calls[1][1]?.body))).toEqual({ expected_version: 4, status: 'fulfilled' })
  })

  it('reads details and archives with workspace and expected_version, accepting204 only as success', async () => {
    const signal = new AbortController().signal
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => init?.method === 'DELETE' ? new Response(null, { status: 204 }) : new Response(JSON.stringify(String(input).includes('/tasks/') ? taskFixture() : commitmentFixture())))
    await taskClient.get('t1', 'w1', signal)
    await commitmentClient.get('c1', 'w1', signal)
    await expect(taskClient.archive('t1', 'w1', 5, signal)).resolves.toBeUndefined()
    await expect(commitmentClient.archive('c1', 'w1', 6, signal)).resolves.toBeUndefined()
    expect(String(fetchSpy.mock.calls[2][0])).toContain('/tasks/t1?workspace_id=w1&expected_version=5')
    expect(String(fetchSpy.mock.calls[3][0])).toContain('/commitments/c1?workspace_id=w1&expected_version=6')
    expect(fetchSpy.mock.calls.every(([, init]) => init?.signal === signal)).toBe(true)
  })

  it('lists supporting tasks and links/unlinks explicitly using both record versions', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => init?.method === 'DELETE' ? new Response(null, { status: 204 }) : new Response(JSON.stringify(taskFixture())))
    const signal = new AbortController().signal
    await commitmentClient.listTasks('c/1', 'w 1', { limit: 50, offset: 50 }, signal)
    expect(String(fetchSpy.mock.calls[0][0])).toContain('/commitments/c%2F1/tasks?workspace_id=w+1&limit=50&offset=50')
    await commitmentClient.linkTask('c/1', 'w 1', { task_id: 't1', expected_version: 2, expected_task_version: 7 }, signal)
    expect(JSON.parse(String(fetchSpy.mock.calls[1][1]?.body))).toEqual({ task_id: 't1', expected_version: 2, expected_task_version: 7 })
    await commitmentClient.unlinkTask('c/1', 't/1', 'w 1', 3, 8, signal)
    expect(String(fetchSpy.mock.calls[2][0])).toContain('/commitments/c%2F1/tasks/t%2F1?workspace_id=w+1&expected_version=3&expected_task_version=8')
    expect(fetchSpy.mock.calls.every(([, init]) => init?.signal === signal)).toBe(true)
  })

  it.each([400, 403, 404, 409, 422, 503])('surfaces %s failures without automatic creation retries or overwrites', async (status) => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Work request denied' }), { status }))
    await expect(taskClient.create({ workspace_id: 'w1', title: 'Approved task' })).rejects.toMatchObject({ status, detail: 'Work request denied' })
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it('propagates network failures as errors, not archived or created records', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(commitmentClient.archive('c1', 'w1', 1)).rejects.toBeInstanceOf(ApiRequestError)
  })
})
