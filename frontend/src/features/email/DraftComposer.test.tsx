import { beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'

import { ApiRequestError } from '../../services/api'
import { emailClient } from '../../services/emailClient'
import { categorizedEmailFixture } from '../../test/dailyFixtures'
import type { ActionProposal } from '../../types/actions'
import type { DraftResponse } from '../../types/email'
import { DraftComposer } from './DraftComposer'

vi.mock('../../services/emailClient', () => ({ emailClient: { generateDraft: vi.fn(), proposeSend: vi.fn() } }))

const sourceEmail = categorizedEmailFixture()
const draft: DraftResponse = {
  reply_to_message_id: sourceEmail.id,
  subject: 'Re: Please review the proposal',
  body: 'Thanks, I will review it.',
  purpose: 'answer',
  tone: 'professional',
  generated_at: '2026-11-07T11:00:00Z',
  model_used: null,
  metadata: {},
}
const proposal: ActionProposal = {
  id: 'proposal-123', organization_id: 'o1', workspace_id: 'w1', user_id: 'u1',
  action_type: 'gmail.send_email', action_parameters: {}, status: 'pending', approval_required: true,
  approved_by: null, approved_at: null, approval_parameters: null, approval_binding_hash: null,
  execution_result: null, executed_at: null, error_message: null, expires_at: null,
  created_at: '2026-11-07T11:01:00Z', updated_at: '2026-11-07T11:01:00Z', version_number: 1,
}

function renderComposer(email = sourceEmail) {
  const onClose = vi.fn()
  const view = render(<MemoryRouter><DraftComposer sourceEmail={email} organizationId="o1" workspaceId="w1" onClose={onClose} /></MemoryRouter>)
  return { ...view, onClose }
}

async function generate() {
  await userEvent.click(screen.getByRole('button', { name: 'Generate draft' }))
  return screen.findByRole('region', { name: 'Review generated draft' })
}

describe('DraftComposer', () => {
  beforeEach(() => {
    cleanup()
    vi.restoreAllMocks()
    vi.resetAllMocks()
    vi.mocked(emailClient.generateDraft).mockResolvedValue(draft)
    vi.mocked(emailClient.proposeSend).mockResolvedValue(proposal)
  })

  it('sends the exact supported generation fields and renders an editable generated body without proposing', async () => {
    renderComposer()
    await userEvent.selectOptions(screen.getByLabelText('Purpose'), 'answer')
    await userEvent.type(screen.getByLabelText(/Purpose details/), 'Confirm receipt\nShare next steps')
    const review = await generate()

    expect(emailClient.generateDraft).toHaveBeenCalledWith({
      original_email: {
        message_id: sourceEmail.id,
        sender: sourceEmail.sender,
        subject: sourceEmail.subject,
        body_preview: sourceEmail.snippet,
        received_at: sourceEmail.received_at,
      },
      purpose: 'answer', tone: 'professional', key_points: ['Confirm receipt', 'Share next steps'], max_length: 500,
    }, expect.any(AbortSignal))
    expect(within(review).getByLabelText('Draft body')).toHaveValue(draft.body)
    expect(screen.getByLabelText('To')).toHaveValue('sender@example.test')
    expect(screen.getByLabelText('Subject')).toHaveValue('Re: Please review the proposal')
    expect(emailClient.proposeSend).not.toHaveBeenCalled()
    expect(review).toHaveTextContent('Your edits are used in the proposal')
  })

  it('does not fabricate recipient or optional identifiers when source metadata is missing', async () => {
    const minimal = categorizedEmailFixture({ id: 'source-minimal', thread_id: null, sender: 'Finance Team', subject: null, received_at: null, snippet: null })
    renderComposer(minimal)
    expect(screen.getByLabelText('To')).toHaveValue('')
    expect(screen.getByLabelText('Subject')).toHaveValue('')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.getByText(/No reliable sender address was available/)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('To'), 'leader@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Generate draft' }))
    expect(emailClient.generateDraft).toHaveBeenCalledWith({
      original_email: { message_id: 'source-minimal', sender: 'Finance Team', body_preview: '' },
      purpose: 'acknowledge', tone: 'professional', key_points: [], max_length: 500,
    }, expect.any(AbortSignal))
  })

  it('uses the returned subject unless the user has already edited it', async () => {
    vi.mocked(emailClient.generateDraft).mockResolvedValueOnce({ ...draft, subject: 'Re: Suggested generated subject' })
    renderComposer()
    await generate()
    expect(screen.getByLabelText('Subject')).toHaveValue('Re: Suggested generated subject')
    cleanup()

    vi.resetAllMocks()
    vi.mocked(emailClient.generateDraft).mockResolvedValueOnce({ ...draft, subject: 'Re: Must not replace edit' })
    renderComposer()
    await userEvent.clear(screen.getByLabelText('Subject'))
    await userEvent.type(screen.getByLabelText('Subject'), 'My subject')
    await userEvent.click(screen.getByRole('button', { name: 'Generate draft' }))
    await screen.findByLabelText('Draft body')
    expect(screen.getByLabelText('Subject')).toHaveValue('My subject')
  })

  it.each([502, 503])('retains inputs on generation HTTP %i errors and permits a retry', async (status) => {
    vi.mocked(emailClient.generateDraft)
      .mockRejectedValueOnce(new ApiRequestError(status, 'private upstream diagnostics must not appear'))
      .mockResolvedValueOnce(draft)
    renderComposer()
    await userEvent.type(screen.getByLabelText(/Purpose details/), 'Keep the date')
    await userEvent.click(screen.getByRole('button', { name: 'Generate draft' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Draft generation is temporarily unavailable')
    expect(screen.getByRole('alert')).not.toHaveTextContent('private upstream')
    expect(screen.getByLabelText(/Purpose details/)).toHaveValue('Keep the date')
    await userEvent.click(screen.getByRole('button', { name: 'Generate draft' }))
    expect(await screen.findByLabelText('Draft body')).toHaveValue(draft.body)
    expect(emailClient.generateDraft).toHaveBeenCalledTimes(2)
    expect(emailClient.proposeSend).not.toHaveBeenCalled()
  })

  it('blocks duplicate generation submissions while a request is pending', async () => {
    let resolve!: (value: DraftResponse) => void
    vi.mocked(emailClient.generateDraft).mockReturnValueOnce(new Promise((done) => { resolve = done }))
    renderComposer()
    const button = screen.getByRole('button', { name: 'Generate draft' })
    await userEvent.click(button)
    expect(button).toBeDisabled()
    fireEvent.click(button)
    expect(emailClient.generateDraft).toHaveBeenCalledTimes(1)
    resolve(draft)
    expect(await screen.findByLabelText('Draft body')).toHaveValue(draft.body)
  })

  it('requires explicit confirmation before replacement generation can overwrite edits', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    renderComposer()
    await generate()
    await userEvent.clear(screen.getByLabelText('Draft body'))
    await userEvent.type(screen.getByLabelText('Draft body'), 'My reviewed version')
    await userEvent.click(screen.getByRole('button', { name: 'Generate draft again' }))
    expect(confirm).toHaveBeenCalled()
    expect(screen.getByLabelText('Draft body')).toHaveValue('My reviewed version')
    expect(emailClient.generateDraft).toHaveBeenCalledTimes(1)
  })

  it('creates a pending proposal from final edited values and displays safe approval status and caveat', async () => {
    renderComposer()
    await generate()
    await userEvent.clear(screen.getByLabelText('To'))
    await userEvent.type(screen.getByLabelText('To'), 'reviewer@example.com')
    await userEvent.type(screen.getByLabelText(/CC/), 'copy@example.com, second@example.com')
    await userEvent.clear(screen.getByLabelText('Subject'))
    await userEvent.type(screen.getByLabelText('Subject'), 'Reviewed subject')
    await userEvent.clear(screen.getByLabelText('Draft body'))
    await userEvent.type(screen.getByLabelText('Draft body'), 'Human-reviewed body; no send yet.')
    await userEvent.click(screen.getByRole('button', { name: 'Request send approval' }))

    expect(emailClient.proposeSend).toHaveBeenCalledWith({
      organization_id: 'o1', workspace_id: 'w1', to: ['reviewer@example.com'],
      cc: ['copy@example.com', 'second@example.com'], bcc: [], subject: 'Reviewed subject',
      body: 'Human-reviewed body; no send yet.', reply_to_message_id: sourceEmail.id,
      thread_id: sourceEmail.thread_id,
    }, expect.any(AbortSignal))
    const success = await screen.findByRole('region', { name: 'Approval proposal created' })
    expect(success).toHaveTextContent('proposal-123')
    expect(within(success).getByRole('link', { name: 'Review proposal in Approvals' })).toHaveAttribute('href', '/approvals')
    expect(success).toHaveTextContent('Review and approve in Approvals — the email is not sent until you approve it there.')
    expect(success).toHaveTextContent('connected account with Gmail send permission')
    expect(success).toHaveTextContent('insufficient_permission')
    expect(success).not.toHaveTextContent(/email has been sent/i)
    expect(emailClient.generateDraft).toHaveBeenCalledTimes(1)
  })

  it('validates final recipients, CC, subject, and edited body before proposal submission', async () => {
    renderComposer()
    await generate()
    await userEvent.clear(screen.getByLabelText('CC (optional; separate addresses with commas or new lines)'))
    await userEvent.type(screen.getByLabelText('CC (optional; separate addresses with commas or new lines)'), 'not-an-email')
    await userEvent.click(screen.getByRole('button', { name: 'Request send approval' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Enter valid email addresses in CC')
    expect(emailClient.proposeSend).not.toHaveBeenCalled()

    await userEvent.clear(screen.getByLabelText('CC (optional; separate addresses with commas or new lines)'))
    await userEvent.clear(screen.getByLabelText('Draft body'))
    await userEvent.click(screen.getByRole('button', { name: 'Request send approval' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Body must contain 1 to 50000 characters')
    expect(emailClient.proposeSend).not.toHaveBeenCalled()
  })

  it('shows proposal validation and temporary failures without showing false success, while retaining edits', async () => {
    vi.mocked(emailClient.proposeSend)
      .mockRejectedValueOnce(new ApiRequestError(422, 'internal schema details'))
      .mockRejectedValueOnce(new ApiRequestError(502, 'private backend trace'))
    renderComposer()
    await generate()
    await userEvent.clear(screen.getByLabelText('Draft body'))
    await userEvent.type(screen.getByLabelText('Draft body'), 'Reviewed, still not sent')
    await userEvent.click(screen.getByRole('button', { name: 'Request send approval' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The proposal values were not accepted')
    expect(screen.getByRole('alert')).not.toHaveTextContent('internal schema')
    expect(screen.getByLabelText('Draft body')).toHaveValue('Reviewed, still not sent')
    expect(screen.queryByRole('region', { name: 'Approval proposal created' })).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Request send approval' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The approval service is temporarily unavailable')
    expect(screen.getByRole('alert')).not.toHaveTextContent('private backend')
    expect(screen.queryByRole('region', { name: 'Approval proposal created' })).not.toBeInTheDocument()
    expect(emailClient.proposeSend).toHaveBeenCalledTimes(2)
  })

  it('does not blindly invite a duplicate proposal retry when the proposal request outcome is uncertain', async () => {
    vi.mocked(emailClient.proposeSend).mockRejectedValueOnce(new ApiRequestError(0, 'Network error with private details'))
    renderComposer()
    await generate()
    await userEvent.click(screen.getByRole('button', { name: 'Request send approval' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('proposal request could not be confirmed')
    expect(screen.getByRole('alert')).toHaveTextContent('check Approvals before retrying')
    expect(screen.queryByRole('region', { name: 'Approval proposal created' })).not.toBeInTheDocument()
    expect(screen.getByRole('alert')).not.toHaveTextContent('private details')
  })

  it('blocks duplicate proposal submissions and exposes no send, execute, or approval API', async () => {
    let resolve!: (value: ActionProposal) => void
    vi.mocked(emailClient.proposeSend).mockReturnValueOnce(new Promise((done) => { resolve = done }))
    renderComposer()
    await generate()
    const button = screen.getByRole('button', { name: 'Request send approval' })
    await userEvent.click(button)
    expect(button).toBeDisabled()
    fireEvent.click(button)
    expect(emailClient.proposeSend).toHaveBeenCalledTimes(1)
    expect(emailClient.generateDraft).toHaveBeenCalledTimes(1)
    expect(Object.keys(emailClient)).toEqual(['generateDraft', 'proposeSend'])
    resolve(proposal)
    expect(await screen.findByText(/Pending approval proposal created/)).toBeInTheDocument()
  })

  it('does not claim proposal success if the response is not a matching pending email proposal', async () => {
    vi.mocked(emailClient.proposeSend).mockResolvedValueOnce({ ...proposal, status: 'approved' })
    renderComposer()
    await generate()
    await userEvent.click(screen.getByRole('button', { name: 'Request send approval' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('unexpected proposal')
    expect(screen.queryByRole('region', { name: 'Approval proposal created' })).not.toBeInTheDocument()
  })

  it('closes the composer without affecting its caller', async () => {
    const { onClose } = renderComposer()
    await userEvent.click(screen.getByRole('button', { name: 'Close composer' }))
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1))
    expect(emailClient.generateDraft).not.toHaveBeenCalled()
    expect(emailClient.proposeSend).not.toHaveBeenCalled()
  })
})
