import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { ApiRequestError } from '../../services/api'
import { memoryClient } from '../../services/memoryClient'
import { deferred, memoryFixture } from '../../test/memoryFixtures'
import { MemoryForm } from './MemoryForm'
import { localDateTime, localDateTimeToIso } from './presentation'

vi.mock('../../services/memoryClient', () => ({ memoryClient: { create: vi.fn(), update: vi.fn(), supersede: vi.fn() } }))

const context = { userId: 'u1', organizationId: 'o1', workspaceId: 'w1', organizationName: 'One', workspaceName: 'Planning' }

describe('MemoryForm', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    vi.mocked(memoryClient.create).mockResolvedValue(memoryFixture())
    vi.mocked(memoryClient.update).mockResolvedValue(memoryFixture({ version_number: 2 }))
    vi.mocked(memoryClient.supersede).mockResolvedValue(memoryFixture({ id: 'replacement-1' }))
  })

  function renderForm(extra: Partial<React.ComponentProps<typeof MemoryForm>> = {}) {
    const onSaved = vi.fn()
    const onCancel = vi.fn()
    return { onSaved, onCancel, ...render(<MemoryForm {...context} onSaved={onSaved} onCancel={onCancel} {...extra} />) }
  }

  async function reviewContent(content = '  Approved business fact  ') {
    await userEvent.type(screen.getByLabelText('Content'), content)
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
  }

  it('defaults to private, never captures automatically, and saves only after review and confirmation', async () => {
    const { onSaved } = renderForm()
    expect(screen.getByLabelText('Visibility')).toHaveValue('private')
    expect(within(screen.getByLabelText('Category')).getAllByRole('option')).toHaveLength(3)
    expect(screen.getByText(/Private memories are never included in shared generated context/)).toBeInTheDocument()
    expect(memoryClient.create).not.toHaveBeenCalled()
    await reviewContent()
    expect(memoryClient.create).not.toHaveBeenCalled()
    expect(screen.getByRole('region', { name: 'Review memory' })).toHaveTextContent('Approved business fact')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1))
    expect(memoryClient.create).toHaveBeenCalledWith({ workspace_id: 'w1', scope: 'private', memory_type: 'business_knowledge', content: 'Approved business fact', summary: null, fact_key: null, valid_until: null }, expect.any(AbortSignal))
    expect(localStorage.length).toBe(0)
  })

  it('requires an explicit shared audience and permits explicitly shared founder memory', async () => {
    renderForm()
    await userEvent.selectOptions(screen.getByLabelText('Category'), 'founder_profile')
    await userEvent.selectOptions(screen.getByLabelText('Visibility'), 'organization')
    await userEvent.type(screen.getByLabelText('Content'), 'Shared founder preference')
    fireEvent.submit(screen.getByRole('form', { name: 'Create memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Confirm the sharing audience')
    expect(screen.getByText(/Shared with active members of One in both Daily and General environments/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox', { name: /explicitly choose this shared audience/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    expect(memoryClient.create).toHaveBeenCalledWith(expect.objectContaining({ scope: 'organization', memory_type: 'founder_profile' }), expect.any(AbortSignal))
  })

  it('resets sharing acknowledgment when the audience changes', async () => {
    renderForm({ environment: 'admin' })
    await userEvent.selectOptions(screen.getByLabelText('Visibility'), 'workspace')
    const checkbox = screen.getByRole('checkbox', { name: /explicitly choose this shared audience/ })
    await userEvent.click(checkbox)
    await userEvent.selectOptions(screen.getByLabelText('Visibility'), 'organization')
    expect(checkbox).not.toBeChecked()
    expect(memoryClient.create).not.toHaveBeenCalled()
  })

  it('requires a user-chosen recent expiry, rejects expired or over-14-day dates, and converts local time safely', async () => {
    renderForm()
    await userEvent.selectOptions(screen.getByLabelText('Category'), 'recent_operations')
    await userEvent.type(screen.getByLabelText('Content'), 'Launch this week')
    const expiry = screen.getByLabelText('Expiry (required)')
    expect(expiry).toHaveValue('')
    expect(expiry).toBeRequired()
    fireEvent.submit(screen.getByRole('form', { name: 'Create memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('require an expiry you choose')
    fireEvent.change(expiry, { target: { value: localDateTime(new Date(Date.now() - 86400000).toISOString()) } })
    fireEvent.submit(screen.getByRole('form', { name: 'Create memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Expiry must be in the future')
    fireEvent.change(expiry, { target: { value: localDateTime(new Date(Date.now() + 15 * 86400000).toISOString()) } })
    fireEvent.submit(screen.getByRole('form', { name: 'Create memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('within the next 14 days')
    const chosen = localDateTime(new Date(Date.now() + 3 * 86400000).toISOString())
    fireEvent.change(expiry, { target: { value: chosen } })
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    expect(memoryClient.create).toHaveBeenCalledWith(expect.objectContaining({ memory_type: 'recent_operations', valid_until: localDateTimeToIso(chosen) }), expect.any(AbortSignal))
  })

  it('rejects invalid content and topic keys before any save', async () => {
    renderForm()
    await userEvent.type(screen.getByLabelText('Content'), '   ')
    fireEvent.submit(screen.getByRole('form', { name: 'Create memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('1 to 4000 characters')
    await userEvent.type(screen.getByLabelText('Content'), 'Fact')
    await userEvent.type(screen.getByLabelText('Topic key (optional, immutable)'), 'Bad topic')
    fireEvent.submit(screen.getByRole('form', { name: 'Create memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Topic key')
    expect(memoryClient.create).not.toHaveBeenCalled()
  })

  it('corrects only reviewed fields with a reason and expected version, including explicit null clearing', async () => {
    const memory = memoryFixture({ version_number: 4, valid_until: new Date(Date.now() + 86400000).toISOString() })
    renderForm({ memory, mode: 'correct' })
    expect(screen.getByLabelText('Category')).toBeDisabled()
    expect(screen.getByLabelText('Visibility')).toBeDisabled()
    expect(screen.queryByLabelText('Topic key (optional, immutable)')).not.toBeInTheDocument()
    await userEvent.clear(screen.getByLabelText('Summary (optional)'))
    fireEvent.change(screen.getByLabelText('Expiry (optional)'), { target: { value: '' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Correct memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Explain this change')
    await userEvent.type(screen.getByLabelText('Reason for change'), 'Remove obsolete metadata')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    expect(screen.getByRole('region', { name: 'Review memory' })).toHaveTextContent('Expected version4')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm correction' }))
    expect(memoryClient.update).toHaveBeenCalledWith('memory-1', 'w1', { expected_version: 4, summary: null, valid_until: null, change_reason: 'Remove obsolete metadata' }, expect.any(AbortSignal))
  })

  it('does not resubmit a stale correction or automatically overwrite after 409', async () => {
    vi.mocked(memoryClient.update).mockRejectedValueOnce(new ApiRequestError(409, 'Stale version'))
    const onRefresh = vi.fn()
    const { onSaved } = renderForm({ memory: memoryFixture(), mode: 'correct', onRefresh })
    await userEvent.clear(screen.getByLabelText('Content'))
    await userEvent.type(screen.getByLabelText('Content'), 'Corrected fact')
    await userEvent.type(screen.getByLabelText('Reason for change'), 'Fact was inaccurate')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm correction' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Refresh this memory')
    expect(screen.getByRole('button', { name: 'Confirm correction' })).toBeDisabled()
    expect(memoryClient.update).toHaveBeenCalledTimes(1)
    expect(onSaved).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Refresh memory and discard this draft' }))
    expect(onRefresh).toHaveBeenCalledTimes(1)
  })

  it('corrects expired historical content without renewing retention or presenting it as current', async () => {
    const expired = memoryFixture({ memory_type: 'recent_operations', valid_until: '2020-01-02T03:04:05.123Z', is_current: false })
    vi.mocked(memoryClient.update).mockResolvedValueOnce({ ...expired, version_number: 2 })
    const { onSaved } = renderForm({ memory: expired, mode: 'correct' })
    await userEvent.clear(screen.getByLabelText('Content'))
    await userEvent.type(screen.getByLabelText('Content'), 'Corrected historical operation')
    await userEvent.type(screen.getByLabelText('Reason for change'), 'Correct historical wording, not retention')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    expect(screen.getByRole('region', { name: 'Review memory' })).toHaveTextContent('2020-01-02T03:04:05.123Z')
    expect(screen.getByText(/This memory remains expired/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm correction' }))
    expect(memoryClient.update).toHaveBeenCalledWith('memory-1', 'w1', { expected_version: 1, content: 'Corrected historical operation', change_reason: 'Correct historical wording, not retention' }, expect.any(AbortSignal))
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ is_current: false })))
  })

  it('preserves the exact unchanged expiry timestamp in the review, without minute-rounding writes', async () => {
    const expiry = new Date(Date.now() + 86400000).toISOString()
    renderForm({ memory: memoryFixture({ valid_until: expiry }), mode: 'correct' })
    await userEvent.clear(screen.getByLabelText('Summary (optional)'))
    await userEvent.type(screen.getByLabelText('Summary (optional)'), 'Corrected summary')
    await userEvent.type(screen.getByLabelText('Reason for change'), 'Clarify summary')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    expect(screen.getByRole('region', { name: 'Review memory' })).toHaveTextContent(expiry)
    await userEvent.click(screen.getByRole('button', { name: 'Confirm correction' }))
    expect(memoryClient.update).toHaveBeenCalledWith('memory-1', 'w1', { expected_version: 1, summary: 'Corrected summary', change_reason: 'Clarify summary' }, expect.any(AbortSignal))
  })

  it('supersedes explicitly with inherited immutable attributes and an expected version', async () => {
    renderForm({ memory: memoryFixture({ version_number: 3 }), mode: 'supersede' })
    await userEvent.clear(screen.getByLabelText('Content'))
    await userEvent.type(screen.getByLabelText('Content'), 'Our target is now mid-market')
    await userEvent.type(screen.getByLabelText('Reason for change'), 'Strategy changed')
    await userEvent.click(screen.getByRole('button', { name: 'Review memory' }))
    expect(memoryClient.supersede).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm supersession' }))
    expect(memoryClient.supersede).toHaveBeenCalledWith('memory-1', 'w1', { expected_version: 3, content: 'Our target is now mid-market', summary: 'Target market', valid_until: null, change_reason: 'Strategy changed' }, expect.any(AbortSignal))
  })

  it('keeps a failed creation review visible and explains duplicate conflicts without success', async () => {
    vi.mocked(memoryClient.create).mockRejectedValueOnce(new ApiRequestError(503, 'Memory unavailable'))
    vi.mocked(memoryClient.create).mockRejectedValueOnce(new ApiRequestError(409, 'Duplicate memory'))
    const { onSaved } = renderForm()
    await reviewContent()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Memory unavailable')
    expect(screen.getByRole('region', { name: 'Review memory' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Duplicate text or an active topic requires an explicit correction or supersession')
    expect(onSaved).not.toHaveBeenCalled()
    expect(memoryClient.create).toHaveBeenCalledTimes(2)
  })

  it.each(['workspaceId', 'userId', 'organizationId'] as const)('clears the review and aborts stale saves when %s changes', async (field) => {
    const pending = deferred<ReturnType<typeof memoryFixture>>()
    vi.mocked(memoryClient.create).mockReturnValueOnce(pending.promise)
    const { onSaved, onCancel, rerender } = renderForm()
    await reviewContent('Sensitive private fact')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    const signal = vi.mocked(memoryClient.create).mock.calls[0][1]!
    rerender(<MemoryForm {...context} {...{ [field]: 'new-context' }} onSaved={onSaved} onCancel={onCancel} />)
    expect(signal.aborted).toBe(true)
    expect(screen.getByLabelText('Content')).toHaveValue('')
    expect(screen.queryByRole('region', { name: 'Review memory' })).not.toBeInTheDocument()
    await act(async () => pending.resolve(memoryFixture({ content: 'Sensitive private fact' })))
    expect(onSaved).not.toHaveBeenCalled()
    expect(localStorage.length).toBe(0)
  })

  it('rejects invalid local calendar rollovers rather than changing reviewed dates', () => {
    expect(() => localDateTimeToIso('2027-02-31T12:00')).toThrow('valid local date')
    expect(() => localDateTimeToIso('not-a-date')).toThrow('valid local date')
    expect(localDateTimeToIso('')).toBeNull()
  })

  it('offers employee private and organization shared only, never Admin-private or workspace-shared creation', () => {
    renderForm()
    expect(within(screen.getByLabelText('Visibility')).getAllByRole('option').map((option) => option.getAttribute('value'))).toEqual(['private', 'organization'])
  })

  it('creates Admin-private memory with org-only context and no employee workspace', async () => {
    renderForm({ userId: 'admin-user', environment: 'admin', workspaceId: null })
    expect(screen.getByLabelText('Visibility')).toHaveValue('admin_private')
    expect(within(screen.getByLabelText('Visibility')).getAllByRole('option').map((option) => option.getAttribute('value'))).toEqual(['admin_private', 'organization'])
    await reviewContent('Only my Admin organizational context')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    expect(memoryClient.create).toHaveBeenCalledWith({ organization_id: 'o1', scope: 'admin_private', memory_type: 'business_knowledge', content: 'Only my Admin organizational context', summary: null, fact_key: null, valid_until: null }, expect.any(AbortSignal))
    expect(JSON.stringify(vi.mocked(memoryClient.create).mock.calls[0][0])).not.toContain('workspace_id')
  })

  it('invalidates a reviewed memory write and aborts its late save when this context is archived', async () => {
    const pending = deferred<ReturnType<typeof memoryFixture>>()
    vi.mocked(memoryClient.create).mockReturnValueOnce(pending.promise)
    const { rerender, onSaved, onCancel } = renderForm({ workspaceActive: true })
    await reviewContent('Reviewed before archive')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and save memory' }))
    const signal = vi.mocked(memoryClient.create).mock.calls[0][1]!
    rerender(<MemoryForm {...context} workspaceActive={false} onSaved={onSaved} onCancel={onCancel} />)
    expect(signal.aborted).toBe(true)
    expect(screen.queryByRole('region', { name: 'Review memory' })).not.toBeInTheDocument()
    await act(async () => pending.resolve(memoryFixture()))
    expect(onSaved).not.toHaveBeenCalled()
  })
})
