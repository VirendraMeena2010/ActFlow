import { beforeEach, describe, expect, it, vi } from 'vitest'

import { dailyCockpitFixture, dailyDayFixture } from '../test/dailyFixtures'
import { ApiRequestError } from './api'
import { dailyClient } from './dailyClient'

describe('daily client', () => {
  beforeEach(() => { vi.restoreAllMocks(); localStorage.clear(); localStorage.setItem('actflow_token', 'daily-test-token') })

  it('initializes server-resolved today with an authorized workspace, no body and cancellation', async () => {
    const day = dailyDayFixture('2026-11-08', { configured_timezone: 'Pacific/Auckland', current_operational_date: '2026-11-08' })
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(day), { status: 200 }))
    const signal = new AbortController().signal
    await expect(dailyClient.initialize('today', 'w /1', signal)).resolves.toEqual(day)
    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toMatch(/\/daily-workspaces\/today\/initialize$/)
    expect(Object.fromEntries(url.searchParams)).toEqual({ workspace_id: 'w /1' })
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({ method: 'POST', signal, headers: { Authorization: 'Bearer daily-test-token' } })
    expect(fetchSpy.mock.calls[0][1]?.body).toBeUndefined()
    expect(localStorage.length).toBe(1)
  })

  it('retrieves the resolved strict date with a bounded limit and keeps backend counts unchanged', async () => {
    const day = dailyDayFixture('2026-11-06')
    const cockpit = dailyCockpitFixture(day, { tasks: { items: [], total: 47, limit: 20, offset: 0, active_total: 43, overdue_total: 8, completed_total: 4 } })
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(cockpit)))
    const signal = new AbortController().signal
    await expect(dailyClient.cockpit(day.operational_date, 'w1', signal)).resolves.toEqual(cockpit)
    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toMatch(/\/daily-workspaces\/2026-11-06\/cockpit$/)
    expect(Object.fromEntries(url.searchParams)).toEqual({ workspace_id: 'w1', limit: '20' })
    expect(fetchSpy.mock.calls[0][1]?.signal).toBe(signal)
    expect(fetchSpy.mock.calls[0][1]?.body).toBeUndefined()
  })

  it('creates a meeting-preparation conversation with only the selected event and workspace and supports cancellation', async () => {
    const conversation = { id: 'c1', organization_id: 'o1', workspace_id: 'w1', daily_workspace_id: 'day-1', created_by: null, title: 'Meeting prep', conversation_type: 'daily_system', origin: 'system', status: 'active', created_at: '2026-11-07T12:00:00Z', updated_at: '2026-11-07T12:00:00Z' }
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(conversation), { status: 201 }))
    const signal = new AbortController().signal
    await expect(dailyClient.prepareMeeting('2026-11-07', 'w1', 'event/1', signal)).resolves.toEqual(conversation)
    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toMatch(/\/daily-workspaces\/2026-11-07\/meeting-prep$/)
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({ method: 'POST', signal })
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ workspace_id: 'w1', event_id: 'event/1' })
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it('encodes the date path and workspace query without changing caller parameters', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify(dailyDayFixture())))
    await dailyClient.initialize('2026/11/07', 'w?&=1')
    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toMatch(/\/daily-workspaces\/2026%2F11%2F07\/initialize$/)
    expect(url.searchParams.get('workspace_id')).toBe('w?&=1')
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it.each([401, 403, 404, 409, 422, 503])('surfaces %s initialization failures without automatic retries or synthetic data', async (status) => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Daily request denied' }), { status }))
    await expect(dailyClient.initialize('today', 'w1')).rejects.toMatchObject({ status, detail: 'Daily request denied' })
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it('propagates cockpit network errors rather than returning an empty successful overview', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(dailyClient.cockpit('2026-11-07', 'w1')).rejects.toBeInstanceOf(ApiRequestError)
  })
})
