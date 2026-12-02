import { StrictMode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { extractionClient } from '../../services/extractionClient'
import { ApiRequestError } from '../../services/api'
import { deferred } from '../../test/memoryFixtures'
import type { ApproveResponse, ExtractionSuggestion } from '../../types/extraction'
import { ExtractionReview } from './ExtractionReview'
import { workDateTimeToIso } from '../work/presentation'

vi.mock('../../services/extractionClient')
const suggestion: ExtractionSuggestion = {
  id: 's1', organization_id: 'o1', workspace_id: 'w1', conversation_id: 'c1', message_id: 'm1', kind: 'task', status: 'pending',
  proposed_title: 'Review proposal', proposed_description: 'Review the draft Q3 proposal', proposed_priority: 'high', proposed_due_at: '2026-12-01T09:00:22.123+00:00',
  proposed_assigned_to: null, proposed_owner_id: null, proposed_committed_to: null, evidence_quote: 'Please review the Q3 proposal by Friday',
  decided_at: null, decided_by: null, version_number: 1, created_at: '2026-11-07T08:00:00+00:00', updated_at: '2026-11-07T08:00:00+00:00',
}
const props = { conversationId: 'c1', userId: 'u1', organizationId: 'o1', workspaceId: 'w1', organizationName: 'Acme', workspaceName: 'Planning', timezone: 'UTC', candidateIds: ['u1', 'u2'], onWorkCreated: vi.fn() }

function renderReview(items = [suggestion], strict = false) {
  vi.mocked(extractionClient.list).mockResolvedValue(items)
  const view = <ExtractionReview {...props} />
  return render(strict ? <StrictMode>{view}</StrictMode> : view)
}
async function approve() {
  await userEvent.click(await screen.findByRole('button', { name: 'Approve' }))
  expect(extractionClient.approve).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: 'Confirm suggestion approval' }))
}

describe('ExtractionReview', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(extractionClient.approve).mockResolvedValue({ kind: 'task', record_id: 't1', suggestion_id: 's1' })
    vi.mocked(extractionClient.reject).mockResolvedValue({ ...suggestion, status: 'rejected' })
    vi.mocked(extractionClient.dismiss).mockResolvedValue({ ...suggestion, status: 'dismissed' })
    vi.mocked(extractionClient.extract).mockResolvedValue({ suggestions: [suggestion], extracted_at: '2026-11-07T09:00:00+00:00' })
  })

  it('shows exact kind, priority, aware due timestamp, responsible identity and evidence without auto-creating work', async () => {
    renderReview()
    await screen.findByText('Review proposal')
    expect(screen.getByText('Task: actionable work')).toBeInTheDocument()
    expect(screen.getByText(suggestion.evidence_quote!)).toBeInTheDocument()
    expect(screen.getByText(suggestion.proposed_due_at!)).toBeInTheDocument()
    expect(screen.getByText('Unassigned')).toBeInTheDocument()
    expect(extractionClient.approve).not.toHaveBeenCalled(); expect(extractionClient.extract).not.toHaveBeenCalled()
  })

  it('approves only after reviewing every field, preserving an unchanged exact timestamp and expected version', async () => {
    renderReview()
    await approve()
    await waitFor(() => expect(props.onWorkCreated).toHaveBeenCalledWith({ kind: 'task', id: 't1' }))
    expect(extractionClient.approve).toHaveBeenCalledWith('s1', 'w1', { expected_version: 1, title: suggestion.proposed_title, description: suggestion.proposed_description, priority: 'high', due_at: suggestion.proposed_due_at, assigned_to: null }, expect.any(AbortSignal))
  })

  it.each(['reject', 'dismiss'] as const)('%s uses the current version and creates no work record', async (action) => {
    renderReview()
    await userEvent.click(await screen.findByRole('button', { name: action === 'reject' ? 'Reject' : 'Dismiss' }))
    expect(extractionClient[action]).toHaveBeenCalledWith('s1', 'w1', 1, expect.any(AbortSignal))
    expect(extractionClient.approve).not.toHaveBeenCalled(); expect(props.onWorkCreated).not.toHaveBeenCalled()
  })

  it('clears description, due date and assignment explicitly with null after edit/review', async () => {
    renderReview([{ ...suggestion, proposed_assigned_to: 'u2' }])
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    await userEvent.clear(screen.getByLabelText('Description'))
    fireEvent.change(screen.getByLabelText('Due date (optional, browser timezone)'), { target: { value: '' } })
    await userEvent.selectOptions(screen.getByLabelText('Assigned to'), '')
    await approve()
    expect(extractionClient.approve).toHaveBeenCalledWith('s1', 'w1', expect.objectContaining({ description: null, due_at: null, assigned_to: null }), expect.any(AbortSignal))
  })

  it('edits a date explicitly and reviews the converted aware value without parsing evidence text', async () => {
    renderReview()
    await userEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    fireEvent.change(screen.getByLabelText('Due date (optional, browser timezone)'), { target: { value: '2026-12-02T12:30' } })
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    expect(screen.getByRole('region', { name: 'Review suggestion approval' })).toHaveTextContent(workDateTimeToIso('2026-12-02T12:30')!)
    await userEvent.click(screen.getByRole('button', { name: 'Confirm suggestion approval' }))
    expect(extractionClient.approve).toHaveBeenCalledWith('s1', 'w1', expect.objectContaining({ due_at: workDateTimeToIso('2026-12-02T12:30') }), expect.any(AbortSignal))
  })

  it('exposes an unauthorized inferred owner and requires an authorized explicit replacement', async () => {
    renderReview([{ ...suggestion, kind: 'commitment', proposed_owner_id: 'organization-admin', proposed_committed_to: 'Client' }])
    await userEvent.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('authorized active employee')
    expect(screen.queryByRole('region', { name: 'Review suggestion approval' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Edit' }))
    const owner = screen.getByLabelText('Responsible owner')
    expect(within(owner).getByRole('option', { name: /not authorized/ })).toBeDisabled()
    await userEvent.selectOptions(owner, 'u2')
    await userEvent.clear(screen.getByLabelText('Committed to (optional)'))
    await approve()
    expect(extractionClient.approve).toHaveBeenCalledWith('s1', 'w1', expect.objectContaining({ owner_id: 'u2', committed_to: null }), expect.any(AbortSignal))
  })

  it('has one extraction trigger owner under StrictMode, not a parent auto-trigger plus child extraction', async () => {
    renderReview([], true)
    await userEvent.click(await screen.findByRole('button', { name: 'Extract suggestions from conversation' }))
    await screen.findByText('Review proposal')
    expect(extractionClient.extract).toHaveBeenCalledTimes(1)
  })

  it('blocks approval retries after409 until explicit refresh discards drafts and review', async () => {
    vi.mocked(extractionClient.approve).mockRejectedValueOnce(new ApiRequestError(409, 'Stale suggestion version'))
    renderReview()
    await approve()
    expect(await screen.findByRole('alert')).toHaveTextContent('Refresh')
    expect(screen.getByRole('button', { name: 'Approve' })).toBeDisabled()
    expect(extractionClient.approve).toHaveBeenCalledTimes(1)
    vi.mocked(extractionClient.list).mockResolvedValue([{ ...suggestion, version_number: 2 }])
    await userEvent.click(screen.getByRole('button', { name: 'Refresh suggestions and discard drafts' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Approve' })).toBeEnabled())
    expect(screen.queryByRole('region', { name: 'Review suggestion approval' })).not.toBeInTheDocument()
    expect(extractionClient.approve).toHaveBeenCalledTimes(1)
  })

  it('surfaces retrieval errors and never reports synthetic empty success', async () => {
    vi.mocked(extractionClient.list).mockRejectedValueOnce(new Error('Extraction failed'))
    renderReview([])
    expect(await screen.findByRole('alert')).toHaveTextContent('Extraction failed')
    expect(props.onWorkCreated).not.toHaveBeenCalled()
  })

  it('aborts approval and ignores a late result when its conversation context changes', async () => {
    const pending = deferred<ApproveResponse>()
    vi.mocked(extractionClient.approve).mockReturnValueOnce(pending.promise)
    const { rerender } = renderReview()
    await approve()
    const signal = vi.mocked(extractionClient.approve).mock.calls[0][3]!
    rerender(<ExtractionReview {...props} conversationId="c2" />)
    await act(async () => pending.resolve({ kind: 'task', record_id: 't1', suggestion_id: 's1' }))
    expect(signal.aborted).toBe(true); expect(props.onWorkCreated).not.toHaveBeenCalled()
    expect(screen.queryByText('Approved')).not.toBeInTheDocument()
  })

  it('invalidates approval when the reviewed responsible employee loses workspace eligibility', async () => {
    const { rerender } = renderReview([{ ...suggestion, kind: 'commitment', proposed_owner_id: 'u2' }])
    await userEvent.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(screen.getByRole('button', { name: 'Confirm suggestion approval' })).toBeEnabled()
    rerender(<ExtractionReview {...props} candidateIds={['u1']} />)
    expect(screen.getByRole('button', { name: 'Confirm suggestion approval' })).toBeDisabled()
    expect(screen.getByRole('alert')).toHaveTextContent('Workspace responsibility access changed')
    expect(extractionClient.approve).not.toHaveBeenCalled()
  })
})
