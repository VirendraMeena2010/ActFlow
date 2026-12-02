import { beforeEach, describe, expect, it, vi } from 'vitest'

import { conversationClient } from './conversationClient'

describe('conversationClient', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('actflow_token', 'tok')
    vi.restoreAllMocks()
  })

  it('lists and sends workspace conversations', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input)
      const method = init?.method ?? 'GET'
      if (url.includes('/conversations?workspace_id=w1') && method === 'GET') {
        return new Response(JSON.stringify([]), { status: 200 })
      }
      if (url.endsWith('/conversations') && method === 'POST') {
        return new Response(JSON.stringify({ id: 'c1', workspace_id: 'w1' }), { status: 201 })
      }
      if (url.endsWith('/conversations/c1/messages') && method === 'POST') {
        return new Response(
          JSON.stringify({
            conversation_id: 'c1',
            user_message: { id: 'm1' },
            assistant_message: { id: 'm2' },
            generation_error: null,
          }),
          { status: 201 },
        )
      }
      return new Response(JSON.stringify({ detail: url }), { status: 404 })
    })

    await expect(conversationClient.list('w1')).resolves.toEqual([])
    await expect(
      conversationClient.create({ workspace_id: 'w1', conversation_type: 'general' }),
    ).resolves.toMatchObject({ id: 'c1' })
    await expect(conversationClient.sendMessage('c1', 'Hi')).resolves.toMatchObject({
      generation_error: null,
    })
    expect(fetchSpy).toHaveBeenCalled()
  })

  it('lists General and date-bound histories separately in the same assigned workspace', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('[]'))
    const signal = new AbortController().signal
    await conversationClient.list('w1', 'general', undefined, signal)
    await conversationClient.list('w1', undefined, 'day-1', signal)
    const general = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    const daily = new URL(String(fetchSpy.mock.calls[1][0]), 'http://localhost')
    expect(Object.fromEntries(general.searchParams)).toEqual({ workspace_id: 'w1', conversation_type: 'general' })
    expect(Object.fromEntries(daily.searchParams)).toEqual({ workspace_id: 'w1', daily_workspace_id: 'day-1' })
    expect(fetchSpy.mock.calls.every(([, init]) => init?.signal === signal)).toBe(true)
  })

  it('creates Daily with its initialized day and General with no day ID', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response(JSON.stringify({ id: 'c1' }), { status: 201 }))
    await conversationClient.create({ workspace_id: 'w1', conversation_type: 'daily_user', daily_workspace_id: 'day-1' })
    await conversationClient.create({ workspace_id: 'w1', conversation_type: 'general' })
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ workspace_id: 'w1', conversation_type: 'daily_user', daily_workspace_id: 'day-1' })
    expect(JSON.parse(String(fetchSpy.mock.calls[1][1]?.body))).toEqual({ workspace_id: 'w1', conversation_type: 'general' })
  })
})
