import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { ApiRequestError } from '../../services/api'
import { commitmentClient, taskClient } from '../../services/workClient'
import { OrgContext } from '../../state/orgContext'
import { commitmentFixture, deferred, taskFixture, workOrgState } from '../../test/workFixtures'
import { WorkForm, type WorkFormProps } from './WorkForm'
import { workDateTimeToIso, workLocalDateTime } from './presentation'

vi.mock('../../services/workClient', () => ({ taskClient: { create: vi.fn(), update: vi.fn() }, commitmentClient: { create: vi.fn(), update: vi.fn() } }))

const context = { userId: 'u1', organizationId: 'o1', workspaceId: 'w1', organizationName: 'One', workspaceName: 'Planning' }

describe('WorkForm', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    vi.mocked(taskClient.create).mockResolvedValue(taskFixture())
    vi.mocked(commitmentClient.create).mockResolvedValue(commitmentFixture())
    vi.mocked(taskClient.update).mockResolvedValue(taskFixture({ version_number: 2 }))
    vi.mocked(commitmentClient.update).mockResolvedValue(commitmentFixture({ version_number: 2 }))
  })

  function renderForm(extra: Partial<WorkFormProps> = {}) {
    const onSaved = vi.fn()
    const onCancel = vi.fn()
    const org = workOrgState()
    const view = render(<OrgContext.Provider value={org}><WorkForm {...context} kind="task" onSaved={onSaved} onCancel={onCancel} {...extra} /></OrgContext.Provider>)
    return { ...view, onSaved, onCancel, org }
  }

  it('creates a medium-priority unassigned pending task only after explicit review and confirmation', async () => {
    const { onSaved } = renderForm()
    expect(screen.getByLabelText('Priority')).toHaveValue('medium')
    expect(screen.getByLabelText('Assigned to')).toHaveValue('')
    expect(screen.getByLabelText('Due date (optional, browser timezone)')).toHaveValue('')
    expect(screen.getByLabelText('Scheduled date (optional, browser timezone)')).toHaveValue('')
    expect(taskClient.create).not.toHaveBeenCalled()
    await userEvent.type(screen.getByLabelText('Title'), '  Prepare approved proposal  ')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    expect(taskClient.create).not.toHaveBeenCalled()
    expect(screen.getByRole('region', { name: 'Review task' })).toHaveTextContent('Initial statePending')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create task' }))
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1))
    expect(taskClient.create).toHaveBeenCalledWith({ workspace_id: 'w1', title: 'Prepare approved proposal', description: null, priority: 'medium', assigned_to: null, due_at: null, scheduled_at: null }, expect.any(AbortSignal))
    expect(localStorage.length).toBe(0)
  })

  it('defaults commitment ownership to the current user and keeps optional stakeholder/deadline blank', async () => {
    renderForm({ kind: 'commitment' })
    expect(screen.getByLabelText('Responsible owner')).toHaveValue('u1')
    expect(screen.getByLabelText('Committed to (optional)')).toHaveValue('')
    expect(screen.queryByLabelText('Assigned to')).not.toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Title'), 'Explicit commitment')
    await userEvent.click(screen.getByRole('button', { name: 'Review commitment' }))
    expect(commitmentClient.create).not.toHaveBeenCalled()
    expect(screen.getByRole('region', { name: 'Review commitment' })).toHaveTextContent('Creating a commitment explicitly confirms this obligation')
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create commitment' }))
    expect(commitmentClient.create).toHaveBeenCalledWith({ workspace_id: 'w1', title: 'Explicit commitment', description: null, priority: 'medium', owner_id: 'u1', due_at: null, committed_to: null }, expect.any(AbortSignal))
  })

  it('offers only authorized active workspace members, not the organization/Admin roster, for assignment', async () => {
    renderForm()
    const assignment = screen.getByLabelText('Assigned to')
    const options = within(assignment).getAllByRole('option')
    expect(options.map((option) => option.getAttribute('value'))).toEqual(['', 'u1', 'u2'])
    expect(within(assignment).queryByText('u3')).not.toBeInTheDocument()
    expect(within(assignment).queryByText('foreign-user')).not.toBeInTheDocument()
    await userEvent.selectOptions(assignment, 'u2')
    await userEvent.type(screen.getByLabelText('Title'), 'Assigned task')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create task' }))
    expect(taskClient.create).toHaveBeenCalledWith(expect.objectContaining({ assigned_to: 'u2' }), expect.any(AbortSignal))
  })

  it('converts user-entered local due/scheduled dates to ISO without inventing or restricting historical deadlines', async () => {
    renderForm()
    await userEvent.type(screen.getByLabelText('Title'), 'Historical work')
    const due = '2026-01-02T12:30'
    const scheduled = '2026-01-03T08:45'
    fireEvent.change(screen.getByLabelText('Due date (optional, browser timezone)'), { target: { value: due } })
    fireEvent.change(screen.getByLabelText('Scheduled date (optional, browser timezone)'), { target: { value: scheduled } })
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    expect(screen.getByRole('region', { name: 'Review task' })).toHaveTextContent(workDateTimeToIso(due)!)
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create task' }))
    expect(taskClient.create).toHaveBeenCalledWith(expect.objectContaining({ due_at: workDateTimeToIso(due), scheduled_at: workDateTimeToIso(scheduled) }), expect.any(AbortSignal))
  })

  it('does not infer title, deadline, stakeholder, or obligation from tentative conversation language', async () => {
    renderForm({ kind: 'commitment', sourceMessage: { id: 'message-1', content: 'Maybe I could send a proposal to someone tomorrow.' } })
    expect(screen.getByLabelText('Title')).toHaveValue('')
    expect(screen.getByLabelText('Description (optional)')).toHaveValue('Maybe I could send a proposal to someone tomorrow.')
    expect(screen.getByLabelText('Due date (optional, browser timezone)')).toHaveValue('')
    expect(screen.getByLabelText('Committed to (optional)')).toHaveValue('')
    expect(screen.getByText(/Tentative language is not automatically a promise/)).toBeInTheDocument()
    expect(commitmentClient.create).not.toHaveBeenCalled()
    await userEvent.type(screen.getByLabelText('Title'), 'Reviewed obligation')
    await userEvent.click(screen.getByRole('button', { name: 'Review commitment' }))
    expect(commitmentClient.create).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create commitment' }))
    expect(commitmentClient.create).toHaveBeenCalledWith(expect.objectContaining({ source_message_id: 'message-1', title: 'Reviewed obligation', due_at: null, committed_to: null }), expect.any(AbortSignal))
  })

  it('validates title and description bounds before any API call', async () => {
    renderForm()
    await userEvent.type(screen.getByLabelText('Title'), '   ')
    fireEvent.submit(screen.getByRole('form', { name: 'Create task' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Title must contain 1 to 255')
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'a'.repeat(256) } })
    fireEvent.submit(screen.getByRole('form', { name: 'Create task' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Title must contain 1 to 255')
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'Valid title' } })
    fireEvent.change(screen.getByLabelText('Description (optional)'), { target: { value: 'a'.repeat(4001) } })
    fireEvent.submit(screen.getByRole('form', { name: 'Create task' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Description must be 4000')
    expect(taskClient.create).not.toHaveBeenCalled()
  })

  it('updates only changed task fields with expected_version and explicit null clearing, never status', async () => {
    renderForm({ record: taskFixture({ version_number: 4, assigned_to: 'u2', due_at: '2027-01-02T12:30:22.123Z', scheduled_at: '2027-01-01T12:30:22.123Z' }) })
    await userEvent.clear(screen.getByLabelText('Description (optional)'))
    await userEvent.selectOptions(screen.getByLabelText('Assigned to'), '')
    fireEvent.change(screen.getByLabelText('Due date (optional, browser timezone)'), { target: { value: '' } })
    fireEvent.change(screen.getByLabelText('Scheduled date (optional, browser timezone)'), { target: { value: '' } })
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task update' }))
    expect(taskClient.update).toHaveBeenCalledWith('task-1', 'w1', { expected_version: 4, description: null, assigned_to: null, due_at: null, scheduled_at: null }, expect.any(AbortSignal))
  })

  it('preserves exact unchanged timestamps during terminal record field corrections without reopening status', async () => {
    const dueAt = '2020-01-02T12:30:22.123Z'
    renderForm({ record: taskFixture({ status: 'completed', due_at: dueAt, version_number: 5 }) })
    expect(screen.getByLabelText('Due date (optional, browser timezone)')).toHaveValue(workLocalDateTime(dueAt))
    await userEvent.selectOptions(screen.getByLabelText('Priority'), 'urgent')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    expect(screen.getByRole('region', { name: 'Review task' })).toHaveTextContent(dueAt)
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task update' }))
    expect(taskClient.update).toHaveBeenCalledWith('task-1', 'w1', { expected_version: 5, priority: 'urgent' }, expect.any(AbortSignal))
  })

  it('updates commitment owner/stakeholder independently and never sends task-only fields', async () => {
    renderForm({ kind: 'commitment', record: commitmentFixture({ version_number: 6 }) })
    await userEvent.selectOptions(screen.getByLabelText('Responsible owner'), 'u2')
    await userEvent.clear(screen.getByLabelText('Committed to (optional)'))
    await userEvent.click(screen.getByRole('button', { name: 'Review commitment' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm commitment update' }))
    expect(commitmentClient.update).toHaveBeenCalledWith('commitment-1', 'w1', { expected_version: 6, owner_id: 'u2', committed_to: null }, expect.any(AbortSignal))
  })

  it('rejects an unchanged field-only update locally', async () => {
    renderForm({ record: taskFixture() })
    fireEvent.submit(screen.getByRole('form', { name: 'Update task' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Change a supported field')
    expect(taskClient.update).not.toHaveBeenCalled()
  })

  it('blocks stale updates after409 until an explicit refresh rather than automatically overwriting', async () => {
    vi.mocked(taskClient.update).mockRejectedValueOnce(new ApiRequestError(409, 'Stale version'))
    const onRefresh = vi.fn()
    const { onSaved } = renderForm({ record: taskFixture(), onRefresh })
    await userEvent.clear(screen.getByLabelText('Title'))
    await userEvent.type(screen.getByLabelText('Title'), 'Changed title')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task update' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('review the latest versions')
    expect(screen.getByRole('button', { name: 'Confirm task update' })).toBeDisabled()
    expect(taskClient.update).toHaveBeenCalledTimes(1)
    expect(onSaved).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Refresh record and discard this draft' }))
    expect(onRefresh).toHaveBeenCalledTimes(1)
  })

  it('shows creation failure without automatic retry, false success, or loss of the review', async () => {
    vi.mocked(taskClient.create).mockRejectedValueOnce(new ApiRequestError(503, 'Work unavailable'))
    const { onSaved, onCancel } = renderForm()
    await userEvent.type(screen.getByLabelText('Title'), 'Reviewed task')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create task' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Work unavailable')
    expect(screen.getByRole('region', { name: 'Review task' })).toBeInTheDocument()
    expect(taskClient.create).toHaveBeenCalledTimes(1)
    expect(onSaved).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onCancel).toHaveBeenCalledTimes(1)
  })

  it.each(['workspaceId', 'organizationId', 'userId'] as const)('clears draft/review and cancels stale saves when %s changes', async (field) => {
    const pending = deferred<ReturnType<typeof taskFixture>>()
    vi.mocked(taskClient.create).mockReturnValueOnce(pending.promise)
    const { rerender, onSaved, onCancel, org } = renderForm()
    await userEvent.type(screen.getByLabelText('Title'), 'Scope-specific work')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create task' }))
    const signal = vi.mocked(taskClient.create).mock.calls[0][1]!
    rerender(<OrgContext.Provider value={org}><WorkForm {...context} {...{ [field]: 'new-context' }} kind="task" onSaved={onSaved} onCancel={onCancel} /></OrgContext.Provider>)
    expect(signal.aborted).toBe(true)
    expect(screen.getByLabelText('Title')).toHaveValue('')
    expect(screen.queryByRole('region', { name: 'Review task' })).not.toBeInTheDocument()
    await act(async () => pending.resolve(taskFixture()))
    expect(onSaved).not.toHaveBeenCalled()
    expect(localStorage.length).toBe(0)
  })

  it('rejects invalid calendar/local times without changing them silently', () => {
    expect(() => workDateTimeToIso('2027-02-31T12:00')).toThrow('valid date')
    expect(() => workDateTimeToIso('tomorrow')).toThrow('valid date')
    expect(workDateTimeToIso('')).toBeNull()
  })

  it('immediately closes editable state and cancels stale updates if management permission is revoked', async () => {
    const pending = deferred<ReturnType<typeof taskFixture>>()
    vi.mocked(taskClient.update).mockReturnValueOnce(pending.promise)
    const { rerender, onSaved, onCancel, org } = renderForm({ record: taskFixture() })
    await userEvent.clear(screen.getByLabelText('Title'))
    await userEvent.type(screen.getByLabelText('Title'), 'Reviewed change before permission revocation')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task update' }))
    const signal = vi.mocked(taskClient.update).mock.calls[0][3]!
    rerender(<OrgContext.Provider value={org}><WorkForm {...context} kind="task" record={taskFixture({ can_edit: false, can_change_status: true })} onSaved={onSaved} onCancel={onCancel} /></OrgContext.Provider>)
    expect(signal.aborted).toBe(true)
    expect(screen.queryByLabelText('Title')).not.toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Read-only task' })).toBeInTheDocument()
    await act(async () => pending.resolve(taskFixture({ version_number: 2 })))
    expect(onSaved).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Close work form' }))
    expect(onCancel).toHaveBeenCalledTimes(1)
  })
})
