import { beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from './api'
import { emailClient } from './emailClient'
import type {
  ActionProposal,
  CategorizedEmail,
  DraftResponse,
  EmailListResponse,
  GenerateDraftPayload,
  ProposeSendPayload,
} from '../types/email'

const categorizedEmail: CategorizedEmail = {
  id: 'message-1',
  thread_id: 'thread-1',
  sender: 'sender@example.com',
  subject: 'Please review',
  date: 'Mon, 05 Jan 2027 10:00:00 +0000',
  received_at: '2027-01-05T10:00:00Z',
  snippet: 'A short message preview',
  label_ids: ['INBOX', 'IMPORTANT'],
  internal_date: '1799143200000',
  category: 'awaiting_founders_action',
  classification: {
    message_id: 'message-1',
    category: 'awaiting_founders_action',
    confidence: 0.85,
    reasoning: 'Email contains explicit founder-action language.',
    requires_action: true,
    action_owner: 'founder',
    metadata: {},
  },
}

const emailList: EmailListResponse = { emails: [categorizedEmail], count: 1 }

const draftPayload: GenerateDraftPayload = {
  original_email: {
    message_id: 'message-1',
    sender: 'sender@example.com',
    subject: 'Please review',
    body_preview: 'Could you review this?',
    received_at: '2027-01-05T10:00:00Z',
  },
  purpose: 'answer',
  tone: 'professional',
  key_points: ['I will review it today'],
  max_length: 250,
}

const draftResponse: DraftResponse = {
  reply_to_message_id: 'message-1',
  subject: 'Re: Please review',
  body: 'Thanks, I will review it today.',
  purpose: 'answer',
  tone: 'professional',
  generated_at: '2027-01-05T10:05:00Z',
  model_used: 'configured-model',
  metadata: {},
}

const proposeSendPayload: ProposeSendPayload = {
  organization_id: 'org-1',
  workspace_id: 'workspace-1',
  to: ['sender@example.com'],
  cc: [],
  bcc: [],
  subject: 'Re: Please review',
  body: 'Thanks, I will review it today.',
  reply_to_message_id: 'message-1',
  thread_id: 'thread-1',
  expires_in_minutes: 60,
}

const proposalResponse: ActionProposal = {
  id: 'proposal-1',
  organization_id: 'org-1',
  workspace_id: 'workspace-1',
  user_id: 'user-1',
  action_type: 'gmail.send_email',
  action_parameters: {
    to: ['sender@example.com'],
    cc: [],
    bcc: [],
    subject: 'Re: Please review',
    body: 'Thanks, I will review it today.',
    reply_to_message_id: 'message-1',
    thread_id: 'thread-1',
  },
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
  created_at: '2027-01-05T10:06:00Z',
  updated_at: '2027-01-05T10:06:00Z',
  version_number: 1,
}

function jsonResponse(value: unknown, status = 200): Response {
  return new Response(JSON.stringify(value), { status })
}

describe('emailClient', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.clear()
    localStorage.setItem('actflow_token', 'email-client-test-token')
  })

  it('lists categorized emails with organization and optional query parameters', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(emailList))
    const signal = new AbortController().signal

    await expect(
      emailClient.list(
        'org /1',
        { start_at: '2027-01-05T00:00:00Z', end_at: '2027-01-06T00:00:00Z', limit: 25 },
        signal
      )
    ).resolves.toEqual(emailList)

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/emails')
    expect(Object.fromEntries(url.searchParams)).toEqual({
      organization_id: 'org /1',
      start_at: '2027-01-05T00:00:00Z',
      end_at: '2027-01-06T00:00:00Z',
      limit: '25',
    })
    expect(fetchSpy.mock.calls[0][1]?.method).toBeUndefined()
    expect(fetchSpy.mock.calls[0][1]?.signal).toBe(signal)
    expect(emailList.emails[0].classification.reasoning).toContain('founder-action')
  })

  it('omits optional list query parameters when they are not provided', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse({ emails: [], count: 0 }))

    await expect(emailClient.list('org-1')).resolves.toEqual({ emails: [], count: 0 })

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(Object.fromEntries(url.searchParams)).toEqual({ organization_id: 'org-1' })
    expect(fetchSpy.mock.calls[0][1]?.method).toBeUndefined()
  })

  it('generates a draft with POST and the exact backend request body', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(draftResponse))
    const signal = new AbortController().signal

    await expect(emailClient.generateDraft(draftPayload, signal)).resolves.toEqual(draftResponse)

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/emails/drafts')
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({
      method: 'POST',
      body: JSON.stringify(draftPayload),
      signal,
    })
  })

  it('creates a send proposal with POST and the exact backend request body', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(jsonResponse(proposalResponse, 201))
    const signal = new AbortController().signal

    await expect(emailClient.proposeSend(proposeSendPayload, signal)).resolves.toEqual(proposalResponse)

    const url = new URL(String(fetchSpy.mock.calls[0][0]), 'http://localhost')
    expect(url.pathname).toBe('/api/v1/emails/drafts/propose-send')
    expect(fetchSpy.mock.calls[0][1]).toMatchObject({
      method: 'POST',
      body: JSON.stringify(proposeSendPayload),
      signal,
    })
    expect(proposalResponse.status).toBe('pending')
  })

  it('maps email-list errors using the shared ApiRequestError convention', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({ detail: { message: 'Gmail is temporarily unavailable.', code: 'gmail_unavailable' } }, 503)
    )

    const result = emailClient.list('org-1')
    await expect(result).rejects.toMatchObject({
      status: 503,
      detail: 'Gmail is temporarily unavailable. (gmail_unavailable)',
    } satisfies Partial<ApiRequestError>)
    await expect(result).rejects.toBeInstanceOf(ApiRequestError)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it('maps draft-generation errors without exposing provider details', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({
        detail: {
          message: 'The assistant could not generate a draft right now.',
          code: 'draft_generation_unavailable',
          provider_error: 'private upstream diagnostic',
        },
      }, 503)
    )

    const result = emailClient.generateDraft(draftPayload)
    await expect(result).rejects.toMatchObject({
      status: 503,
      detail: 'The assistant could not generate a draft right now. (draft_generation_unavailable)',
    } satisfies Partial<ApiRequestError>)
    await expect(result).rejects.toBeInstanceOf(ApiRequestError)
    await expect(result).rejects.not.toHaveProperty('detail', expect.stringContaining('private upstream'))
  })

  it('maps proposal errors through ApiRequestError without exposing internal diagnostics', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      jsonResponse({ detail: 'Email parameters do not match the registered send contract.' }, 422)
    )

    const result = emailClient.proposeSend(proposeSendPayload)
    await expect(result).rejects.toMatchObject({
      status: 422,
      detail: 'Email parameters do not match the registered send contract.',
    } satisfies Partial<ApiRequestError>)
    await expect(result).rejects.toBeInstanceOf(ApiRequestError)
  })

  it('propagates AbortSignal through all three methods', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = new URL(String(input), 'http://localhost')
      return url.pathname.endsWith('/propose-send')
        ? jsonResponse(proposalResponse, 201)
        : url.pathname.endsWith('/drafts')
          ? jsonResponse(draftResponse)
          : jsonResponse(emailList)
    })
    const signal = new AbortController().signal

    await emailClient.list('org-1', {}, signal)
    await emailClient.generateDraft(draftPayload, signal)
    await emailClient.proposeSend(proposeSendPayload, signal)

    expect(fetchSpy).toHaveBeenCalledTimes(3)
    expect(fetchSpy.mock.calls.every(([, init]) => init?.signal === signal)).toBe(true)
  })
})
