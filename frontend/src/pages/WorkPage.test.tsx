import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useNavigate } from 'react-router-dom'

import { workDateTimeToIso } from '../features/work/presentation'
import { ApiRequestError } from '../services/api'
import { commitmentClient, taskClient } from '../services/workClient'
import { AuthContext, type AuthState } from '../state/authContext'
import { OrgContext, type OrgState } from '../state/orgContext'
import { dailyCommitmentId, dailyTaskId } from '../test/dailyFixtures'
import { commitmentFixture, deferred, taskFixture, workAuthState, workOrgState, workWorkspace } from '../test/workFixtures'
import type { Commitment, Task, WorkPageResult } from '../types/work'
import { WorkPage } from './WorkPage'

vi.mock('../services/workClient', () => ({
  taskClient: { list: vi.fn(), get: vi.fn(), create: vi.fn(), update: vi.fn(), archive: vi.fn() },
  commitmentClient: { list: vi.fn(), get: vi.fn(), create: vi.fn(), update: vi.fn(), archive: vi.fn(), listTasks: vi.fn(), linkTask: vi.fn(), unlinkTask: vi.fn() },
}))

const secondWorkspace = { ...workWorkspace, id: 'w2', name: 'Operations' }

describe('WorkPage', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    localStorage.clear()
    vi.mocked(taskClient.list).mockResolvedValue({ items: [taskFixture()], total: 1, limit: 50, offset: 0 })
    vi.mocked(commitmentClient.list).mockResolvedValue({ items: [commitmentFixture()], total: 1, limit: 50, offset: 0 })
    vi.mocked(taskClient.get).mockResolvedValue(taskFixture())
    vi.mocked(commitmentClient.get).mockResolvedValue(commitmentFixture())
    vi.mocked(taskClient.create).mockResolvedValue(taskFixture({ id: 'created-task' }))
    vi.mocked(commitmentClient.create).mockResolvedValue(commitmentFixture({ id: 'created-commitment' }))
    vi.mocked(taskClient.update).mockResolvedValue(taskFixture({ version_number: 2 }))
    vi.mocked(commitmentClient.update).mockResolvedValue(commitmentFixture({ version_number: 2 }))
    vi.mocked(taskClient.archive).mockResolvedValue(undefined)
    vi.mocked(commitmentClient.archive).mockResolvedValue(undefined)
    vi.mocked(commitmentClient.listTasks).mockResolvedValue({ items: [], total: 0, limit: 50, offset: 0 })
    vi.mocked(commitmentClient.linkTask).mockResolvedValue(taskFixture({ commitment_id: 'commitment-1', version_number: 2 }))
    vi.mocked(commitmentClient.unlinkTask).mockResolvedValue(undefined)
  })

  function renderPage(org = workOrgState(), auth = workAuthState(), route = '/work') {
    let navigateTo: (path: string) => void
    function RouteControl() {
      const navigate = useNavigate()
      navigateTo = (path) => void navigate(path)
      return null
    }
    function tree(orgState: OrgState, authState: AuthState) {
      return <MemoryRouter initialEntries={[route]}><RouteControl /><AuthContext.Provider value={authState}><OrgContext.Provider value={orgState}><WorkPage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
    }
    const view = render(tree(org, auth))
    return { ...view, changeContext: (orgState: OrgState, authState = auth) => view.rerender(tree(orgState, authState)), changeRoute: (path: string) => act(() => navigateTo(path)) }
  }

  async function inspectTask() {
    await userEvent.click(await screen.findByRole('button', { name: 'Inspect task Prepare proposal' }))
    await screen.findByRole('button', { name: 'Update task' })
    return screen.getByRole('region', { name: 'Task details' })
  }

  async function inspectCommitment() {
    await userEvent.click(await screen.findByRole('button', { name: 'Inspect commitment Deliver proposal' }))
    await screen.findByRole('button', { name: 'Update commitment' })
    return screen.getByRole('region', { name: 'Commitment details' })
  }

  it('requires authorized context before any work API calls', () => {
    const { changeContext } = renderPage(workOrgState({ currentWorkspace: null }))
    expect(screen.getByRole('link', { name: 'View assignment' })).toHaveAttribute('href', '/employee')
    expect(taskClient.list).not.toHaveBeenCalled()
    expect(commitmentClient.list).not.toHaveBeenCalled()
    changeContext(workOrgState({ workspacesLoading: true }))
    expect(screen.getByRole('status')).toHaveTextContent('Loading work context')
  })

  it('lists tasks and commitments as distinct records without automatic creation or inferred state', async () => {
    vi.mocked(taskClient.list).mockResolvedValueOnce({ items: [taskFixture({ is_overdue: true, source_type: 'conversation', source_reference: 'message-1' })], total: 1, limit: 50, offset: 0 })
    renderPage()
    const tasks = screen.getByRole('region', { name: 'Tasks records' })
    const commitments = screen.getByRole('region', { name: 'Commitments records' })
    await within(tasks).findByText('Prepare proposal')
    await within(commitments).findByText('Deliver proposal')
    expect(tasks).toHaveTextContent('Pending / Medium priority / Overdue')
    expect(tasks).toHaveTextContent('Assigned: Unassigned')
    expect(tasks).toHaveTextContent('Source: Conversation message')
    expect(commitments).toHaveTextContent('Owner: You')
    expect(screen.getByText(/Completing a task never fulfills a commitment; fulfillment is a separate explicit action/)).toBeInTheDocument()
    expect(taskClient.create).not.toHaveBeenCalled()
    expect(commitmentClient.create).not.toHaveBeenCalled()
    expect(localStorage.length).toBe(0)
  })

  it('handles independently loading/failed/empty work lists and retries without false success', async () => {
    const pending = deferred<WorkPageResult<Task>>()
    vi.mocked(taskClient.list).mockReturnValueOnce(pending.promise)
    vi.mocked(commitmentClient.list).mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    renderPage()
    expect(screen.getByText('Loading tasks...')).toBeInTheDocument()
    await screen.findByText(/No commitments match these filters/)
    await act(async () => pending.reject(new ApiRequestError(503, 'Tasks unavailable')))
    expect(await screen.findByRole('alert')).toHaveTextContent('Tasks unavailable')
    vi.mocked(taskClient.list).mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    await userEvent.click(screen.getByRole('button', { name: 'Retry loading tasks' }))
    await screen.findByText(/No tasks match these filters/)
  })

  it('paginates50 records and applies task-specific filters with explicit browser-local dates', async () => {
    vi.mocked(taskClient.list).mockImplementation(async (_id, options) => options?.offset === 50 ? { items: [taskFixture({ title: 'Last task' })], total: 51, limit: 50, offset: 50 }
      : { items: Array.from({ length: 50 }, (_, index) => taskFixture({ id: `task-${index}`, title: `Task ${index}` })), total: 51, limit: 50, offset: 0 })
    renderPage()
    await screen.findByText('1-50 of 51 tasks.')
    await userEvent.click(screen.getByRole('button', { name: 'Next task page' }))
    await screen.findByText('51-51 of 51 tasks.')
    await userEvent.click(screen.getByText('Filter tasks', { exact: true }))
    await userEvent.selectOptions(screen.getByLabelText('Task status filter'), 'completed')
    await userEvent.selectOptions(screen.getByLabelText('Task priority filter'), 'urgent')
    await userEvent.selectOptions(screen.getByLabelText('Task assignee filter'), 'u2')
    await userEvent.type(screen.getByLabelText('Related commitment ID filter'), 'commitment-1')
    fireEvent.change(screen.getByLabelText('Task due before (browser timezone)'), { target: { value: '2027-01-01T12:00' } })
    await userEvent.click(screen.getByRole('button', { name: 'Apply task filters' }))
    await waitFor(() => expect(taskClient.list).toHaveBeenLastCalledWith('w1', { status: 'completed', priority: 'urgent', assigned_to: 'u2', commitment_id: 'commitment-1', due_before: workDateTimeToIso('2027-01-01T12:00'), limit: 50, offset: 0 }, expect.any(AbortSignal)))
  })

  it('applies independent commitment owner/stakeholder/source/task filters without task-only fields', async () => {
    renderPage()
    await screen.findByRole('button', { name: 'Inspect commitment Deliver proposal' })
    await userEvent.click(screen.getByText('Filter commitments', { exact: true }))
    await userEvent.selectOptions(screen.getByLabelText('Commitment status filter'), 'fulfilled')
    await userEvent.selectOptions(screen.getByLabelText('Commitment owner filter'), 'u2')
    await userEvent.selectOptions(screen.getByLabelText('Commitment source filter'), 'conversation')
    await userEvent.type(screen.getByLabelText('Committed to filter'), 'Customer')
    await userEvent.type(screen.getByLabelText('Related task ID filter'), 'task-1')
    await userEvent.click(screen.getByRole('button', { name: 'Apply commitment filters' }))
    await waitFor(() => expect(commitmentClient.list).toHaveBeenLastCalledWith('w1', { status: 'fulfilled', owner_id: 'u2', committed_to: 'Customer', task_id: 'task-1', source_type: 'conversation', limit: 50, offset: 0 }, expect.any(AbortSignal)))
  })

  it('opens manual create forms for review and selects only the confirmed server record', async () => {
    renderPage()
    await userEvent.click(screen.getByRole('button', { name: 'Create task' }))
    await userEvent.type(screen.getByLabelText('Title'), 'Reviewed work')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    expect(taskClient.create).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create task' }))
    await screen.findByText('Task created pending after your explicit confirmation. No related lifecycle was changed.')
    expect(taskClient.get).toHaveBeenCalledWith('created-task', 'w1', expect.any(AbortSignal))
  })

  it('inspects separate timestamps, assignment, source and expected versions', async () => {
    vi.mocked(taskClient.get).mockResolvedValueOnce(taskFixture({ source_type: 'conversation', source_reference: 'message-1', scheduled_at: '2026-11-07T10:00:00Z', version_number: 7 }))
    renderPage()
    const detail = await inspectTask()
    expect(detail).toHaveTextContent('Scheduled date')
    expect(within(detail).getByText('message-1')).toBeInTheDocument()
    expect(detail).toHaveTextContent('Version7')
    expect(detail).not.toHaveTextContent('Fulfilled at')
  })

  it.each(['task', 'commitment'] as const)('honors status-only access for the %s without allowing management or links', async (kind) => {
    if (kind === 'task') vi.mocked(taskClient.get).mockResolvedValueOnce(taskFixture({ assigned_to: 'u2', can_edit: false, can_change_status: true }))
    else vi.mocked(commitmentClient.get).mockResolvedValueOnce(commitmentFixture({ owner_id: 'u2', can_edit: false, can_change_status: true }))
    renderPage(workOrgState(), workAuthState({ user: { id: 'u2', email: 'u2@example.test', display_name: 'U2' } }))
    await userEvent.click(await screen.findByRole('button', { name: `Inspect ${kind} ${kind === 'task' ? 'Prepare proposal' : 'Deliver proposal'}` }))
    await screen.findByText(/You have status-only access/)
    expect(screen.queryByRole('button', { name: `Update ${kind}` })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: `Archive ${kind}` })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Review task link' })).not.toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText(`Next ${kind} status`), 'in_progress')
    await userEvent.click(screen.getByRole('button', { name: `Review ${kind} status change` }))
    const client = kind === 'task' ? taskClient : commitmentClient
    expect(client.update).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: `Confirm ${kind} status change` }))
    expect(client.update).toHaveBeenCalledWith(kind === 'task' ? 'task-1' : 'commitment-1', 'w1', { expected_version: 1, status: 'in_progress' }, expect.any(AbortSignal))
  })

  it('uses can_change_status independently of can_edit and never offers terminal reopening', async () => {
    vi.mocked(taskClient.get).mockResolvedValueOnce(taskFixture({ can_edit: true, can_change_status: false }))
    vi.mocked(commitmentClient.get).mockResolvedValueOnce(commitmentFixture({ status: 'fulfilled', can_change_status: true }))
    renderPage()
    await inspectTask()
    expect(screen.getByRole('button', { name: 'Update task' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Next task status')).not.toBeInTheDocument()
    await inspectCommitment()
    expect(screen.getByText(/terminal state and cannot be reopened/)).toBeInTheDocument()
    expect(screen.queryByLabelText('Next commitment status')).not.toBeInTheDocument()
  })

  it('keeps task completion separate from explicit commitment fulfillment and refreshes both lists', async () => {
    let task = taskFixture({ commitment_id: 'commitment-1', version_number: 2 })
    let commitment = commitmentFixture({ version_number: 4 })
    vi.mocked(taskClient.list).mockImplementation(async () => ({ items: [task], total: 1, limit: 50, offset: 0 }))
    vi.mocked(commitmentClient.list).mockImplementation(async () => ({ items: [commitment], total: 1, limit: 50, offset: 0 }))
    vi.mocked(taskClient.get).mockImplementation(async () => task)
    vi.mocked(commitmentClient.get).mockImplementation(async () => commitment)
    vi.mocked(taskClient.update).mockImplementation(async (_id, _workspace, payload) => { task = { ...task, status: payload.status ?? task.status, version_number: task.version_number + 1 }; return task })
    vi.mocked(commitmentClient.update).mockImplementation(async (_id, _workspace, payload) => { commitment = { ...commitment, status: payload.status ?? commitment.status, version_number: commitment.version_number + 1 }; return commitment })
    renderPage()
    await inspectTask()
    await userEvent.selectOptions(screen.getByLabelText('Next task status'), 'completed')
    await userEvent.click(screen.getByRole('button', { name: 'Review task status change' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task completion' }))
    await screen.findByText("Task marked completed. Any linked commitment's status is unchanged.")
    expect(commitment.status).toBe('pending')
    expect(commitmentClient.update).not.toHaveBeenCalled()
    await inspectCommitment()
    await userEvent.selectOptions(screen.getByLabelText('Next commitment status'), 'fulfilled')
    await userEvent.click(screen.getByRole('button', { name: 'Review commitment status change' }))
    expect(commitmentClient.update).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm commitment fulfillment' }))
    await screen.findByText('Commitment marked fulfilled by your explicit action. Related task states are unchanged.')
    expect(task.status).toBe('completed')
    expect(commitmentClient.update).toHaveBeenCalledWith('commitment-1', 'w1', { expected_version: 4, status: 'fulfilled' }, expect.any(AbortSignal))
  })

  it('reviews link/unlink parameters with both versions and refreshes tasks, commitments, detail and relations', async () => {
    let task = taskFixture({ version_number: 2 })
    let commitment = commitmentFixture({ version_number: 3 })
    vi.mocked(taskClient.list).mockImplementation(async () => ({ items: [task], total: 1, limit: 50, offset: 0 }))
    vi.mocked(commitmentClient.list).mockImplementation(async () => ({ items: [commitment], total: 1, limit: 50, offset: 0 }))
    vi.mocked(commitmentClient.get).mockImplementation(async () => commitment)
    vi.mocked(commitmentClient.listTasks).mockImplementation(async () => ({ items: task.commitment_id ? [task] : [], total: task.commitment_id ? 1 : 0, limit: 50, offset: 0 }))
    vi.mocked(commitmentClient.linkTask).mockImplementation(async () => { task = { ...task, commitment_id: commitment.id, version_number: task.version_number + 1 }; commitment = { ...commitment, version_number: commitment.version_number + 1 }; return task })
    vi.mocked(commitmentClient.unlinkTask).mockImplementation(async () => { task = { ...task, commitment_id: null, version_number: task.version_number + 1 }; commitment = { ...commitment, version_number: commitment.version_number + 1 } })
    renderPage()
    await inspectCommitment()
    await userEvent.selectOptions(await screen.findByLabelText('Task to link'), 'task-1')
    await userEvent.click(screen.getByRole('button', { name: 'Review task link' }))
    expect(commitmentClient.linkTask).not.toHaveBeenCalled()
    const review = screen.getByRole('region', { name: 'Review task link' })
    expect(review).toHaveTextContent('Task version2')
    expect(review).toHaveTextContent('Commitment version3')
    const taskListCalls = vi.mocked(taskClient.list).mock.calls.length
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task link' }))
    await screen.findByText('Task linked explicitly. Both records were refreshed; neither lifecycle changed.')
    expect(commitmentClient.linkTask).toHaveBeenCalledWith('commitment-1', 'w1', { task_id: 'task-1', expected_version: 3, expected_task_version: 2 }, expect.any(AbortSignal))
    await userEvent.click(await screen.findByRole('button', { name: 'Unlink task Prepare proposal' }))
    expect(screen.queryByText('Task linked explicitly. Both records were refreshed; neither lifecycle changed.')).not.toBeInTheDocument()
    expect(commitmentClient.unlinkTask).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task unlink' }))
    await screen.findByText('Task unlinked explicitly. Both records were refreshed; neither lifecycle changed.')
    expect(commitmentClient.unlinkTask).toHaveBeenCalledWith('commitment-1', 'task-1', 'w1', 4, 3, expect.any(AbortSignal))
    expect(vi.mocked(taskClient.list).mock.calls.length).toBeGreaterThan(taskListCalls)
    expect(commitmentClient.get).toHaveBeenCalledTimes(3)
    expect(task.status).toBe('pending')
    expect(commitment.status).toBe('pending')
  })

  it('clears prior success when inspecting another record rather than reusing it as current completion', async () => {
    renderPage()
    await userEvent.click(screen.getByRole('button', { name: 'Create task' }))
    await userEvent.type(screen.getByLabelText('Title'), 'Reviewed task')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create task' }))
    await screen.findByText('Task created pending after your explicit confirmation. No related lifecycle was changed.')
    await inspectCommitment()
    expect(screen.queryByText('Task created pending after your explicit confirmation. No related lifecycle was changed.')).not.toBeInTheDocument()
  })

  it('blocks already-linked, cross-workspace and non-manageable candidates instead of moving or widening silently', async () => {
    vi.mocked(taskClient.list).mockResolvedValue({ items: [taskFixture({ commitment_id: 'other-commitment' }), taskFixture({ id: 'foreign-task', title: 'Other workspace', workspace_id: 'w2' }), taskFixture({ id: 'readonly-task', title: 'Read-only task', can_edit: false })], total: 3, limit: 50, offset: 0 })
    renderPage()
    await inspectCommitment()
    const select = await screen.findByLabelText('Task to link')
    await waitFor(() => expect(within(select).getByRole('option', { name: /already linked; explicitly unlink first/ })).toBeDisabled())
    expect(within(select).getByRole('option', { name: 'Other workspace' })).toBeDisabled()
    expect(within(select).getByRole('option', { name: /management rights required/ })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Review task link' })).toBeDisabled()
    expect(commitmentClient.linkTask).not.toHaveBeenCalled()
  })

  it('requires management rights on both records to unlink, not status-only permission', async () => {
    vi.mocked(commitmentClient.listTasks).mockResolvedValueOnce({ items: [taskFixture({ commitment_id: 'commitment-1', can_edit: false, can_change_status: true })], total: 1, limit: 50, offset: 0 })
    renderPage()
    await inspectCommitment()
    await screen.findByRole('button', { name: 'Inspect linked task Prepare proposal' })
    expect(screen.queryByRole('button', { name: 'Unlink task Prepare proposal' })).not.toBeInTheDocument()
    expect(screen.getByText('Management rights on both records are required to unlink.')).toBeInTheDocument()
  })

  it('shows stale link409 and blocks automatic retries until explicit record refresh and review', async () => {
    vi.mocked(commitmentClient.linkTask).mockRejectedValueOnce(new ApiRequestError(409, 'Task is already linked'))
    renderPage()
    await inspectCommitment()
    await userEvent.selectOptions(await screen.findByLabelText('Task to link'), 'task-1')
    await userEvent.click(screen.getByRole('button', { name: 'Review task link' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task link' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('explicitly unlinked before moving')
    expect(screen.getByRole('button', { name: 'Confirm task link' })).toBeDisabled()
    expect(commitmentClient.linkTask).toHaveBeenCalledTimes(1)
    await userEvent.click(screen.getByRole('button', { name: 'Refresh linking records' }))
    await screen.findByRole('button', { name: 'Review task link' })
    expect(screen.queryByRole('region', { name: 'Review task link' })).not.toBeInTheDocument()
    expect(commitmentClient.linkTask).toHaveBeenCalledTimes(1)
  })

  it('requires visible archive acknowledgment, preserves failed confirmation, and archives only after success', async () => {
    vi.mocked(taskClient.archive).mockRejectedValueOnce(new ApiRequestError(503, 'Archive unavailable'))
    renderPage()
    await inspectTask()
    await userEvent.click(screen.getByRole('button', { name: 'Archive task' }))
    const confirmation = screen.getByRole('region', { name: 'Confirm task archive' })
    expect(confirmation).toHaveTextContent('Related commitments and their states remain unchanged')
    expect(within(confirmation).getByRole('button', { name: 'Confirm task archive' })).toBeDisabled()
    expect(taskClient.archive).not.toHaveBeenCalled()
    await userEvent.click(within(confirmation).getByRole('button', { name: 'Cancel archive' }))
    expect(taskClient.archive).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Archive task' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /archives only this task/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task archive' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Archive unavailable')
    expect(screen.queryByText(/Task archived\./)).not.toBeInTheDocument()
    vi.mocked(taskClient.list).mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task archive' }))
    await screen.findByText(/Task archived\. Related records remain intact/)
    expect(taskClient.archive).toHaveBeenLastCalledWith('task-1', 'w1', 1, expect.any(AbortSignal))
    expect(commitmentClient.archive).not.toHaveBeenCalled()
    expect(commitmentClient.update).not.toHaveBeenCalled()
  })

  it('blocks stale status mutations with a refresh instruction rather than overwriting', async () => {
    vi.mocked(taskClient.update).mockRejectedValueOnce(new ApiRequestError(409, 'Stale task version'))
    renderPage()
    await inspectTask()
    await userEvent.selectOptions(screen.getByLabelText('Next task status'), 'completed')
    await userEvent.click(screen.getByRole('button', { name: 'Review task status change' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task completion' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Refresh the records')
    expect(screen.getByRole('button', { name: 'Confirm task completion' })).toBeDisabled()
    expect(taskClient.update).toHaveBeenCalledTimes(1)
    await userEvent.click(screen.getByRole('button', { name: 'Refresh task' }))
    await screen.findByRole('button', { name: 'Update task' })
    expect(screen.queryByRole('region', { name: 'Review task status change' })).not.toBeInTheDocument()
  })

  it('refreshes authorized workspace candidates through the access action, not Admin-only org roster', async () => {
    const refreshAccess = vi.fn().mockResolvedValue(undefined)
    const loadMembers = vi.fn()
    renderPage(workOrgState({ refreshAccess, loadMembers }))
    await userEvent.click(screen.getByRole('button', { name: 'Refresh workspace members' }))
    expect(refreshAccess).toHaveBeenCalledTimes(1)
    expect(loadMembers).not.toHaveBeenCalled()
  })

  it('aborts both old lists and ignores stale workspace records after selection changes', async () => {
    const tasks = deferred<WorkPageResult<Task>>()
    const commitments = deferred<WorkPageResult<Commitment>>()
    vi.mocked(taskClient.list).mockReturnValueOnce(tasks.promise)
    vi.mocked(commitmentClient.list).mockReturnValueOnce(commitments.promise)
    const org = workOrgState()
    const { changeContext } = renderPage(org)
    const taskSignal = vi.mocked(taskClient.list).mock.calls[0][2]!
    const commitmentSignal = vi.mocked(commitmentClient.list).mock.calls[0][2]!
    expect(screen.queryByLabelText('Work workspace')).not.toBeInTheDocument()
    changeContext(workOrgState({ currentWorkspace: secondWorkspace, currentWorkspaceId: 'w2' }))
    expect(taskSignal.aborted).toBe(true)
    expect(commitmentSignal.aborted).toBe(true)
    await act(async () => { tasks.resolve({ items: [taskFixture({ title: 'Old task secret' })], total: 1, limit: 50, offset: 0 }); commitments.resolve({ items: [commitmentFixture({ title: 'Old commitment secret' })], total: 1, limit: 50, offset: 0 }) })
    expect(screen.queryByText('Old task secret')).not.toBeInTheDocument()
    expect(screen.queryByText('Old commitment secret')).not.toBeInTheDocument()
    expect(taskClient.list).toHaveBeenLastCalledWith('w2', { limit: 50, offset: 0 }, expect.any(AbortSignal))
  })

  it('clears detail state and aborts pending source/details when the user changes', async () => {
    const pending = deferred<Task>()
    vi.mocked(taskClient.get).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Inspect task Prepare proposal' }))
    const signal = vi.mocked(taskClient.get).mock.calls[0][2]!
    changeContext(workOrgState(), workAuthState({ user: { id: 'u2', email: 'u2@example.test', display_name: 'U2' } }))
    expect(signal.aborted).toBe(true)
    await act(async () => pending.resolve(taskFixture({ description: 'Old user work details' })))
    expect(screen.queryByText('Old user work details')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Task details' })).not.toBeInTheDocument()
  })

  it('aborts pending explicit link changes and never displays old success in another workspace', async () => {
    const pending = deferred<Task>()
    vi.mocked(commitmentClient.linkTask).mockReturnValueOnce(pending.promise)
    const org = workOrgState({ workspaces: [workWorkspace, secondWorkspace] })
    const { changeContext } = renderPage(org)
    await inspectCommitment()
    await userEvent.selectOptions(await screen.findByLabelText('Task to link'), 'task-1')
    await userEvent.click(screen.getByRole('button', { name: 'Review task link' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm task link' }))
    const signal = vi.mocked(commitmentClient.linkTask).mock.calls[0][3]!
    changeContext({ ...org, currentWorkspace: secondWorkspace, currentWorkspaceId: 'w2' })
    expect(signal.aborted).toBe(true)
    await act(async () => pending.resolve(taskFixture({ commitment_id: 'commitment-1' })))
    expect(screen.queryByText(/Task linked explicitly/)).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Review task link' })).not.toBeInTheDocument()
  })

  it('clears and cancels work review when the same workspace becomes inactive', async () => {
    const pending = deferred<Task>()
    vi.mocked(taskClient.create).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage()
    await userEvent.click(screen.getByRole('button', { name: 'Create task' }))
    await userEvent.type(screen.getByLabelText('Title'), 'Active workspace draft')
    await userEvent.click(screen.getByRole('button', { name: 'Review task' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm and create task' }))
    const signal = vi.mocked(taskClient.create).mock.calls[0][1]!
    changeContext(workOrgState({ currentWorkspace: { ...workWorkspace, status: 'archived' } }))
    expect(signal.aborted).toBe(true)
    expect(screen.getByRole('link', { name: 'View assignment' })).toBeInTheDocument()
    await act(async () => pending.resolve(taskFixture()))
    expect(screen.queryByText(/created pending after your explicit confirmation/)).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Review task' })).not.toBeInTheDocument()
  })

  it('disables a reviewed status action if fresh backend flags revoke only status permission', async () => {
    renderPage()
    await inspectTask()
    await userEvent.selectOptions(screen.getByLabelText('Next task status'), 'completed')
    await userEvent.click(screen.getByRole('button', { name: 'Review task status change' }))
    vi.mocked(taskClient.get).mockResolvedValueOnce(taskFixture({ can_edit: true, can_change_status: false }))
    await userEvent.click(screen.getByRole('button', { name: 'Refresh work records' }))
    await screen.findByRole('button', { name: 'Confirm task completion' })
    expect(screen.getByRole('button', { name: 'Confirm task completion' })).toBeDisabled()
    expect(taskClient.update).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel status change' }))
    expect(screen.getByRole('button', { name: 'Update task' })).toBeEnabled()
  })

  it.each(['task', 'commitment'] as const)('opens a %s deep link by scoped server retrieval even outside the current bounded list', async (kind) => {
    const id = kind === 'task' ? dailyTaskId : dailyCommitmentId
    vi.mocked(taskClient.list).mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    vi.mocked(commitmentClient.list).mockResolvedValueOnce({ items: [], total: 0, limit: 50, offset: 0 })
    if (kind === 'task') vi.mocked(taskClient.get).mockResolvedValueOnce(taskFixture({ id }))
    else vi.mocked(commitmentClient.get).mockResolvedValueOnce(commitmentFixture({ id }))
    renderPage(workOrgState(), workAuthState(), `/work?${kind}_id=${id}`)
    await screen.findByRole('button', { name: `Update ${kind}` })
    const client = kind === 'task' ? taskClient : commitmentClient
    expect(client.get).toHaveBeenCalledWith(id, 'w1', expect.any(AbortSignal))
    expect(screen.getByRole('region', { name: `${kind === 'task' ? 'Task' : 'Commitment'} details` })).toHaveTextContent(kind === 'task' ? 'Prepare proposal' : 'Deliver proposal')
    expect(taskClient.create).not.toHaveBeenCalled()
    expect(commitmentClient.create).not.toHaveBeenCalled()
  })

  it.each([
    '/work?task_id=not-a-uuid',
    '/work?commitment_id=',
    `/work?task_id=${dailyTaskId}&commitment_id=${dailyCommitmentId}`,
    `/work?task_id=${dailyTaskId}&task_id=${dailyTaskId}`,
  ])('rejects an invalid or ambiguous deep link without fetching arbitrary record IDs: %s', async (route) => {
    renderPage(workOrgState(), workAuthState(), route)
    expect(screen.getByRole('alert')).toHaveTextContent('exactly one valid task_id or commitment_id')
    await screen.findByRole('button', { name: 'Inspect task Prepare proposal' })
    expect(taskClient.get).not.toHaveBeenCalled()
    expect(commitmentClient.get).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Create task' })).toBeInTheDocument()
  })

  it('aborts a previous URL-selected detail and hides stale completion after the link changes', async () => {
    const pending = deferred<Task>()
    vi.mocked(taskClient.get).mockReturnValueOnce(pending.promise)
    vi.mocked(commitmentClient.get).mockResolvedValueOnce(commitmentFixture({ id: dailyCommitmentId }))
    const { changeRoute } = renderPage(workOrgState(), workAuthState(), `/work?task_id=${dailyTaskId}`)
    await waitFor(() => expect(taskClient.get).toHaveBeenCalledTimes(1))
    const signal = vi.mocked(taskClient.get).mock.calls[0][2]!
    changeRoute(`/work?commitment_id=${dailyCommitmentId}`)
    await screen.findByRole('button', { name: 'Update commitment' })
    await act(async () => pending.resolve(taskFixture({ id: dailyTaskId, description: 'Old linked task details' })))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByText('Old linked task details')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Task details' })).not.toBeInTheDocument()
    expect(commitmentClient.get).toHaveBeenCalledWith(dailyCommitmentId, 'w1', expect.any(AbortSignal))
  })

  it('surfaces a denied or missing linked item with retry instead of switching workspaces or falling back to unscoped retrieval', async () => {
    vi.mocked(taskClient.get).mockRejectedValueOnce(new ApiRequestError(404, 'Task not found in this workspace'))
    const selectOrganization = vi.fn()
    renderPage(workOrgState({ selectOrganization }), workAuthState(), `/work?task_id=${dailyTaskId}`)
    expect(await screen.findByRole('alert')).toHaveTextContent('Task not found in this workspace')
    expect(screen.queryByLabelText('Work workspace')).not.toBeInTheDocument()
    expect(selectOrganization).not.toHaveBeenCalled()
    expect(taskClient.get).toHaveBeenCalledTimes(1)
    await userEvent.click(screen.getByRole('button', { name: 'Refresh task' }))
    await screen.findByRole('button', { name: 'Update task' })
    expect(taskClient.get).toHaveBeenLastCalledWith(dailyTaskId, 'w1', expect.any(AbortSignal))
  })

  it('clears unchanged URL selection on a tenant switch and aborts old details without reusing the link in the new workspace', async () => {
    const pending = deferred<Task>()
    vi.mocked(taskClient.get).mockReturnValueOnce(pending.promise)
    const org = workOrgState({ workspaces: [workWorkspace, secondWorkspace] })
    const { changeContext } = renderPage(org, workAuthState(), `/work?task_id=${dailyTaskId}`)
    await waitFor(() => expect(taskClient.get).toHaveBeenCalledTimes(1))
    const signal = vi.mocked(taskClient.get).mock.calls[0][2]!
    changeContext({ ...org, currentWorkspace: secondWorkspace, currentWorkspaceId: secondWorkspace.id })
    await screen.findByText(/The linked work item was cleared after your workspace or account changed/)
    await act(async () => pending.resolve(taskFixture({ id: dailyTaskId, description: 'Old workspace linked detail' })))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByText('Old workspace linked detail')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Task details' })).not.toBeInTheDocument()
    expect(taskClient.get).toHaveBeenCalledTimes(1)
    expect(taskClient.list).toHaveBeenLastCalledWith('w2', { limit: 50, offset: 0 }, expect.any(AbortSignal))
  })

  it('clears unchanged URL selection on an account switch instead of carrying old user details forward', async () => {
    const pending = deferred<Commitment>()
    vi.mocked(commitmentClient.get).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage(workOrgState(), workAuthState(), `/work?commitment_id=${dailyCommitmentId}`)
    await waitFor(() => expect(commitmentClient.get).toHaveBeenCalledTimes(1))
    const signal = vi.mocked(commitmentClient.get).mock.calls[0][2]!
    changeContext(workOrgState(), workAuthState({ user: { id: 'u2', email: 'u2@example.test', display_name: 'U2' } }))
    await act(async () => pending.resolve(commitmentFixture({ id: dailyCommitmentId, description: 'Old user linked detail' })))
    expect(signal.aborted).toBe(true)
    expect(screen.queryByText('Old user linked detail')).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Commitment details' })).not.toBeInTheDocument()
    expect(commitmentClient.get).toHaveBeenCalledTimes(1)
  })
})
