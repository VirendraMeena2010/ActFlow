import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from './api'
import { notificationClient } from './notificationClient'
import type { NotificationListResponse } from '../types/notifications'

const page: NotificationListResponse = {
  items: [
    {
      id: 'approval:1',
      type: 'pending_approval',
      title: 'An action proposal is awaiting your approval',
      detail: 'Review the exact parameters before approving.',
      created_at: '2027-01-02T10:00:00Z',
      target: '/approvals',
    },
  ],
  count: 1,
  mark_as_seen_supported: false,
}

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), { status })
}

describe('notificationClient', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    localStorage.setItem('actflow_token', 'notification-client-test-token')
  })

  it('requests the organization-scoped notification list', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(page))

    const result = await notificationClient.list('org-1')

    expect(result).toEqual(page)
    const [url, init] = fetchSpy.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/notifications?')
    expect(url).toContain('organization_id=org-1')
    expect(url).not.toContain('limit=')
    expect(init.method ?? 'GET').toBe('GET')
  })

  it('serializes an explicit limit', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(page))

    await notificationClient.list('org-1', undefined, 5)

    const [url] = fetchSpy.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('limit=5')
  })

  it('propagates an abort signal', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(page))
    const controller = new AbortController()

    await notificationClient.list('org-1', controller.signal)

    const [, init] = fetchSpy.mock.calls[0] as [string, RequestInit]
    expect(init.signal).toBe(controller.signal)
  })

  it('maps backend errors to ApiRequestError', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({ detail: { message: 'No access to this organization.' } }, 403)
    )

    await expect(notificationClient.list('org-1')).rejects.toBeInstanceOf(ApiRequestError)
  })
})
