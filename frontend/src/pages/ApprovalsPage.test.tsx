import { beforeEach, describe, expect, it, vi } from 'vitest'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'

import { ApiRequestError } from '../services/api'
import { actionClient } from '../services/actionClient'
import { AuthContext, type AuthState } from '../state/authContext'
import { OrgContext, type OrgState } from '../state/orgContext'
import { deferred, memoryAuthState, memoryOrgState, memoryWorkspace } from '../test/memoryFixtures'
import type { ActionListResponse, ActionProposal } from '../types/actions'
import type { Organization, Workspace } from '../types/api'
import { ApprovalsPage } from './ApprovalsPage'

vi.mock('../services/actionClient', () => ({ actionClient: { list: vi.fn(), get: vi.fn(), approve: vi.fn(), reject: vi.fn(), execute: vi.fn(), validateParameters: vi.fn() } }))

const proposal = (overrides: Partial<ActionProposal> = {}): ActionProposal => ({
  id: 'proposal-1', organization_id: 'o1', workspace_id: 'w1', user_id: 'u1', action_type: 'gmail.send_email',
  action_parameters: { to: ['founder@example.test'], subject: 'Budget review' }, status: 'pending', approval_required: true,
  approved_by: null, approved_at: null, approval_parameters: null, approval_binding_hash: null,
  execution_result: null, executed_at: null, error_message: null, expires_at: null,
  created_at: '2026-11-07T10:00:00Z', updated_at: '2026-11-07T10:00:00Z', version_number: 1,
  ...overrides,
})

const page = (items: ActionProposal[]): ActionListResponse => ({ items, total: items.length, limit: 50, offset: 0 })
const secondWorkspace: Workspace = { ...memoryWorkspace, id: 'w2', name: 'Operations' }
const secondOrganization: Organization = { id: 'o2', name: 'Two', slug: 'two', status: 'active', timezone: 'UTC' }

beforeEach(() => {
  vi.resetAllMocks()
  localStorage.clear()
  vi.mocked(actionClient.list).mockResolvedValue(page([proposal()]))
  vi.mocked(actionClient.get).mockResolvedValue(proposal())
})

describe('ApprovalsPage', () => {
  function renderPage(org = memoryOrgState(), auth = memoryAuthState()) {
    function tree(orgState: OrgState, authState: AuthState) {
      return <MemoryRouter><AuthContext.Provider value={authState}><OrgContext.Provider value={orgState}><ApprovalsPage /></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
    }
    const view = render(tree(org, auth))
    return { ...view, changeContext: (orgState: OrgState, authState = auth) => view.rerender(tree(orgState, authState)) }
  }

  it('requires valid active organization/workspace context before requesting proposals', () => {
    const { changeContext } = renderPage(memoryOrgState({ currentWorkspace: null }))
    expect(screen.getByRole('link', { name: 'View assignment' })).toHaveAttribute('href', '/employee')
    expect(actionClient.list).not.toHaveBeenCalled()
    changeContext(memoryOrgState({ workspacesLoading: true }))
    expect(screen.getByRole('status')).toHaveTextContent('Loading approvals context')
  })

  it('shows a loading state while the proposal request is pending', () => {
    vi.mocked(actionClient.list).mockReturnValueOnce(deferred<ActionListResponse>().promise)
    renderPage()
    expect(screen.getByText('Loading action proposals...')).toBeInTheDocument()
  })

  it('shows the exact empty state when the organization has no proposals', async () => {
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([]))
    renderPage()
    expect(await screen.findByText('No action proposals yet.')).toBeInTheDocument()
  })

  it('renders proposals with status, created time, and Review affordance', async () => {
    renderPage()
    const review = await screen.findByRole('button', { name: 'Review proposal' })
    const row = review.closest('li')!
    expect(within(row).getByText('gmail.send_email')).toBeInTheDocument()
    expect(row).toHaveTextContent('Status: Pending')
    expect(row.querySelector('time')).toHaveAttribute('dateTime', '2026-11-07T10:00:00Z')
    expect(actionClient.list).toHaveBeenCalledWith('o1', { limit: 50, offset: 0 }, expect.any(AbortSignal))
  })

  it('shows request failures and retries explicitly', async () => {
    vi.mocked(actionClient.list).mockRejectedValueOnce(new ApiRequestError(503, 'Proposal service unavailable'))
    renderPage()
    expect(await screen.findByRole('alert')).toHaveTextContent('Proposal service unavailable')
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([proposal({ id: 'retried-proposal' })]))
    await userEvent.click(screen.getByRole('button', { name: 'Retry loading proposals' }))
    expect(await screen.findByText('gmail.send_email')).toBeInTheDocument()
    expect(actionClient.list).toHaveBeenCalledTimes(2)
  })

  it('filters by status and sends the selected status to the existing client', async () => {
    renderPage()
    await screen.findByRole('button', { name: 'Review proposal' })
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([proposal({ status: 'completed' })]))
    await userEvent.click(screen.getByRole('button', { name: 'Completed' }))
    await waitFor(() => expect(actionClient.list).toHaveBeenLastCalledWith('o1', { status: 'completed', limit: 50, offset: 0 }, expect.any(AbortSignal)))
    expect(await screen.findByText('Status: Completed')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Completed' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('aborts a superseded request when status changes', async () => {
    const pending = deferred<ActionListResponse>()
    vi.mocked(actionClient.list).mockReturnValueOnce(pending.promise)
    renderPage()
    const signal = vi.mocked(actionClient.list).mock.calls[0][2]!
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([proposal({ status: 'failed' })]))
    await userEvent.click(screen.getByRole('button', { name: 'Failed' }))
    expect(signal.aborted).toBe(true)
    expect(await screen.findByText('Status: Failed')).toBeInTheDocument()
  })

  it('aborts old context requests and ignores stale responses after workspace changes', async () => {
    const pending = deferred<ActionListResponse>()
    vi.mocked(actionClient.list).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage()
    const signal = vi.mocked(actionClient.list).mock.calls[0][2]!
    const nextOrg = memoryOrgState({ workspaces: [memoryWorkspace, secondWorkspace], currentWorkspace: secondWorkspace, currentWorkspaceId: secondWorkspace.id })
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([proposal({ id: 'new-workspace-proposal', workspace_id: 'w2', action_type: 'calendar.create_event' })]))
    changeContext(nextOrg)
    expect(signal.aborted).toBe(true)
    expect(await screen.findByText('calendar.create_event')).toBeInTheDocument()
    await act(async () => pending.resolve(page([proposal({ action_type: 'old-workspace-secret' })])))
    expect(screen.queryByText('old-workspace-secret')).not.toBeInTheDocument()
    expect(actionClient.list).toHaveBeenLastCalledWith('o1', { limit: 50, offset: 0 }, expect.any(AbortSignal))
  })

  it('aborts a pending request and reloads when the organization changes', async () => {
    const pending = deferred<ActionListResponse>()
    vi.mocked(actionClient.list).mockReturnValueOnce(pending.promise)
    const { changeContext } = renderPage()
    const signal = vi.mocked(actionClient.list).mock.calls[0][2]!
    const organizationWorkspace = { ...secondWorkspace, organization_id: secondOrganization.id }
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([proposal({ id: 'org-two-proposal', organization_id: secondOrganization.id, workspace_id: organizationWorkspace.id })]))
    changeContext(memoryOrgState({ currentOrg: secondOrganization, currentOrgId: secondOrganization.id, currentWorkspace: organizationWorkspace, currentWorkspaceId: organizationWorkspace.id, workspaces: [organizationWorkspace] }))
    expect(signal.aborted).toBe(true)
    expect(await screen.findByText('gmail.send_email')).toBeInTheDocument()
    expect(actionClient.list).toHaveBeenLastCalledWith(secondOrganization.id, { limit: 50, offset: 0 }, expect.any(AbortSignal))
    await act(async () => pending.resolve(page([proposal({ action_type: 'old-organization-secret' })])))
    expect(screen.queryByText('old-organization-secret')).not.toBeInTheDocument()
  })

  it('does not let a stale response overwrite results for a newer status', async () => {
    const pending = deferred<ActionListResponse>()
    vi.mocked(actionClient.list).mockReturnValueOnce(pending.promise)
    renderPage()
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([proposal({ id: 'new-result', status: 'approved', action_type: 'calendar.create_event' })]))
    await userEvent.click(screen.getByRole('button', { name: 'Approved' }))
    expect(await screen.findByText('calendar.create_event')).toBeInTheDocument()
    await act(async () => pending.resolve(page([proposal({ action_type: 'stale-secret' })])))
    expect(screen.queryByText('stale-secret')).not.toBeInTheDocument()
    expect(screen.getByText('calendar.create_event')).toBeInTheDocument()
  })

  it('never renders proposals from a foreign organization in an unexpected API response', async () => {
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([
      proposal(),
      proposal({ id: 'foreign-proposal', organization_id: 'o2', action_type: 'foreign.secret_action' }),
    ]))
    renderPage()
    expect(await screen.findByRole('button', { name: 'Review proposal' })).toBeInTheDocument()
    expect(screen.queryByText('foreign.secret_action')).not.toBeInTheDocument()
  })

  it('selects a proposal and displays human-readable detail metadata and complete parameter values', async () => {
    const selectedProposal = proposal({ action_parameters: { to: ['founder@example.test'], cc: ['ops@example.test'], subject: 'Budget review', body: 'Please review the budget.' }, expires_at: '2026-11-08T10:00:00Z' })
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([selectedProposal]))
    vi.mocked(actionClient.get).mockResolvedValueOnce(selectedProposal)
    renderPage()
    const button = await screen.findByRole('button', { name: 'Review proposal' })
    await userEvent.click(button)
    const details = await screen.findByRole('region', { name: 'Proposal details' })
    expect(button.closest('li')).toHaveClass('active')
    expect(screen.getByRole('button', { name: 'Selected for review' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(details).getByRole('heading', { name: 'Send email' })).toBeInTheDocument()
    expect(details).toHaveTextContent('Pending')
    expect(details).toHaveTextContent('Tofounder@example.test')
    expect(details).toHaveTextContent('CCops@example.test')
    expect(details).toHaveTextContent('SubjectBudget review')
    expect(details).toHaveTextContent('BodyPlease review the budget.')
    expect(details).toHaveTextContent('Version1')
    expect(actionClient.get).toHaveBeenCalledWith('o1', 'proposal-1', expect.any(AbortSignal))
    expect(actionClient.execute).not.toHaveBeenCalled()
  })

  it('renders nested arrays, objects, nulls, empty values, execution results, and error messages safely', async () => {
    const detailed = proposal({
      action_type: 'unknown.action',
      action_parameters: { nested_config: { enabled_flag: true, recipients: ['one@example.test', null], empty_list: [], empty_object: {}, empty_text: '', absent_value: null }, count: 0 },
      execution_result: { provider_reference: 'provider-1', detail: null }, error_message: 'Provider outcome unavailable',
    })
    vi.mocked(actionClient.get).mockResolvedValueOnce(detailed)
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    const details = await screen.findByRole('region', { name: 'Proposal details' })
    expect(details).toHaveTextContent('Unrecognized action type')
    expect(details).toHaveTextContent('Nested Config')
    expect(details).toHaveTextContent('Enabled Flagtrue')
    expect(details).toHaveTextContent('Recipientsone@example.testNull')
    expect(details).toHaveTextContent('Empty list')
    expect(details).toHaveTextContent('Empty object')
    expect(details).toHaveTextContent('Empty value')
    expect(details).toHaveTextContent('Absent ValueNull')
    expect(details).toHaveTextContent('Count0')
    expect(details).toHaveTextContent('Provider Referenceprovider-1')
    expect(details).toHaveTextContent('Provider outcome unavailable')
  })

  it('shows approval and rejection only for pending proposals', async () => {
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([proposal({ status: 'completed' })]))
    vi.mocked(actionClient.get).mockResolvedValueOnce(proposal({ status: 'completed' }))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    expect(await screen.findByText(/currently Completed/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve', exact: true })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject', exact: true })).not.toBeInTheDocument()
    expect(actionClient.approve).not.toHaveBeenCalled()
    expect(actionClient.reject).not.toHaveBeenCalled()
    expect(actionClient.execute).not.toHaveBeenCalled()
  })

  it('requires confirmation before approval and sends only the authoritative expected_version', async () => {
    const pending = proposal({ version_number: 7 })
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([pending]))
    vi.mocked(actionClient.get).mockResolvedValueOnce(pending)
    vi.mocked(actionClient.approve).mockResolvedValueOnce({ id: pending.id, status: 'approved', approved_at: '2026-11-07T11:00:00Z', approved_by: 'u1', approval_parameters: pending.action_parameters, version_number: 8 })
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    const confirmation = screen.getByRole('region', { name: 'Confirm proposal approve' })
    expect(confirmation).toHaveTextContent('exact action parameters currently displayed')
    expect(actionClient.approve).not.toHaveBeenCalled()
    await userEvent.click(within(confirmation).getByRole('button', { name: 'Confirm approve' }))
    expect(await screen.findByText(/Proposal approved/)).toBeInTheDocument()
    expect(screen.getByText('Status: Approved')).toBeInTheDocument()
    expect(screen.getByText('Approved', { selector: 'dd' })).toBeInTheDocument()
    expect(actionClient.approve).toHaveBeenCalledTimes(1)
    expect(actionClient.approve).toHaveBeenCalledWith('o1', pending.id, { expected_version: 7 }, expect.any(AbortSignal))
    expect(actionClient.approve.mock.calls[0][2]).not.toHaveProperty('approval_parameters')
    expect(actionClient.reject).not.toHaveBeenCalled()
    expect(actionClient.execute).not.toHaveBeenCalled()
  })

  it('shows approval failures without changing the pending state or retrying', async () => {
    const pending = proposal({ version_number: 6 })
    vi.mocked(actionClient.get).mockResolvedValueOnce(pending)
    vi.mocked(actionClient.approve).mockRejectedValueOnce(new ApiRequestError(503, 'Approval service unavailable'))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm approve' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Approval service unavailable')
    expect(screen.getByText('Status: Pending')).toBeInTheDocument()
    expect(actionClient.approve).toHaveBeenCalledTimes(1)
    expect(actionClient.get).toHaveBeenCalledTimes(1)
  })

  it('requires confirmation before rejection and sends the authoritative expected_version', async () => {
    const pending = proposal({ version_number: 9 })
    const rejected = proposal({ status: 'rejected', version_number: 10 })
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([pending]))
    vi.mocked(actionClient.get).mockResolvedValueOnce(pending)
    vi.mocked(actionClient.reject).mockResolvedValueOnce(rejected)
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }))
    expect(actionClient.reject).not.toHaveBeenCalled()
    const confirmation = screen.getByRole('region', { name: 'Confirm proposal reject' })
    expect(confirmation).toHaveTextContent('exact action parameters currently displayed')
    await userEvent.click(within(confirmation).getByRole('button', { name: 'Confirm reject' }))
    expect(await screen.findByText('Proposal rejected.')).toBeInTheDocument()
    expect(screen.getByText('Status: Rejected')).toBeInTheDocument()
    expect(screen.getByText('Rejected', { selector: 'dd' })).toBeInTheDocument()
    expect(actionClient.reject).toHaveBeenCalledTimes(1)
    expect(actionClient.reject).toHaveBeenCalledWith('o1', pending.id, 9, expect.any(AbortSignal))
    expect(actionClient.approve).not.toHaveBeenCalled()
    expect(actionClient.execute).not.toHaveBeenCalled()
  })

  it('recovers stale-version conflicts without retrying and requires review plus a fresh confirmation', async () => {
    const oldProposal = proposal({ version_number: 3, action_parameters: { subject: 'Original subject', body: 'Original body' } })
    const updatedProposal = proposal({ version_number: 4, action_parameters: { subject: 'Changed subject', body: 'Changed body' } })
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([oldProposal]))
    vi.mocked(actionClient.get).mockResolvedValueOnce(oldProposal).mockResolvedValueOnce(updatedProposal)
    vi.mocked(actionClient.approve).mockRejectedValueOnce(new ApiRequestError(409, 'Proposal version mismatch. Refresh before approving. (stale_proposal_version)'))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByText('Original subject')
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm approve' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This proposal changed. Review the updated parameters.')
    expect(await screen.findByText('Changed subject')).toBeInTheDocument()
    expect(screen.getByText('Changed body')).toBeInTheDocument()
    expect(within(screen.getByLabelText('Proposal metadata')).getByText('4')).toBeInTheDocument()
    expect(actionClient.approve).toHaveBeenCalledTimes(1)
    expect(actionClient.get).toHaveBeenCalledTimes(2)
    expect(screen.queryByRole('region', { name: 'Confirm proposal approve' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve', exact: true })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'I reviewed the updated parameters' }))
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    expect(actionClient.approve).toHaveBeenCalledTimes(1)
    const newConfirmation = screen.getByRole('region', { name: 'Confirm proposal approve' })
    expect(newConfirmation).toHaveTextContent('version 4')
    vi.mocked(actionClient.approve).mockResolvedValueOnce({ id: updatedProposal.id, status: 'approved', approved_at: null, approved_by: 'u1', approval_parameters: updatedProposal.action_parameters, version_number: 5 })
    await userEvent.click(within(newConfirmation).getByRole('button', { name: 'Confirm approve' }))
    expect(actionClient.approve).toHaveBeenLastCalledWith('o1', updatedProposal.id, { expected_version: 4 }, expect.any(AbortSignal))
    expect(actionClient.approve).toHaveBeenCalledTimes(2)
  })

  it('refreshes 409 non-pending status and leaves no approval or rejection controls', async () => {
    const pending = proposal({ version_number: 2 })
    const approved = proposal({ status: 'approved', version_number: 3 })
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([pending]))
    vi.mocked(actionClient.get).mockResolvedValueOnce(pending).mockResolvedValueOnce(approved)
    vi.mocked(actionClient.reject).mockRejectedValueOnce(new ApiRequestError(409, 'Proposal is already approved; cannot reject. (proposal_not_pending)'))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm reject' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('This proposal is now Approved. Review its current status.')
    expect(screen.getByText('Status: Approved')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve', exact: true })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject', exact: true })).not.toBeInTheDocument()
    expect(actionClient.reject).toHaveBeenCalledTimes(1)
    expect(actionClient.get).toHaveBeenCalledTimes(2)
  })

  it('keeps stale controls blocked and offers refresh retry when conflict detail cannot be fetched', async () => {
    const pending = proposal({ version_number: 2 })
    vi.mocked(actionClient.get).mockResolvedValueOnce(pending).mockRejectedValueOnce(new ApiRequestError(503, 'Proposal refresh unavailable'))
    vi.mocked(actionClient.reject).mockRejectedValueOnce(new ApiRequestError(409, 'Proposal version mismatch. Refresh before rejecting. (stale_proposal_version)'))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Reject' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm reject' }))
    expect(await screen.findByText(/latest version could not be loaded/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry loading updated proposal' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Approve', exact: true })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Reject', exact: true })).not.toBeInTheDocument()
    vi.mocked(actionClient.get).mockResolvedValueOnce(proposal({ version_number: 3, action_parameters: { subject: 'Latest version' } }))
    await userEvent.click(screen.getByRole('button', { name: 'Retry loading updated proposal' }))
    expect(await screen.findByText('Latest version')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'I reviewed the updated parameters' })).toBeInTheDocument()
    expect(actionClient.reject).toHaveBeenCalledTimes(1)
  })

  it('does not let a previous proposal action response overwrite the selected proposal details', async () => {
    const first = proposal({ id: 'proposal-1' })
    const second = proposal({ id: 'proposal-2', action_type: 'calendar.create_event', action_parameters: { summary: 'Second proposal' } })
    const pendingDecision = deferred<{ id: string; status: 'approved'; approved_at: null; approved_by: string; approval_parameters: Record<string, unknown>; version_number: number }>()
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([first, second]))
    vi.mocked(actionClient.get).mockResolvedValueOnce(first).mockResolvedValueOnce(second)
    vi.mocked(actionClient.approve).mockReturnValueOnce(pendingDecision.promise)
    renderPage()
    const reviewButtons = await screen.findAllByRole('button', { name: 'Review proposal' })
    await userEvent.click(reviewButtons[0])
    await screen.findByText('Budget review')
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm approve' }))
    await userEvent.click(reviewButtons[1])
    expect(await screen.findByText('Second proposal')).toBeInTheDocument()
    await act(async () => pendingDecision.resolve({ id: first.id, status: 'approved', approved_at: null, approved_by: 'u1', approval_parameters: first.action_parameters, version_number: 2 }))
    expect(screen.getByText('Second proposal')).toBeInTheDocument()
    expect(screen.queryByText('Proposal approved. The displayed proposal parameters were bound to this approval.')).not.toBeInTheDocument()
  })

  it('prevents duplicate submissions while an approval request is pending', async () => {
    const pending = proposal()
    const request = deferred<{ id: string; status: 'approved'; approved_at: null; approved_by: string; approval_parameters: Record<string, unknown>; version_number: number }>()
    vi.mocked(actionClient.get).mockResolvedValueOnce(pending)
    vi.mocked(actionClient.approve).mockReturnValueOnce(request.promise)
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }))
    const confirmButton = screen.getByRole('button', { name: 'Confirm approve' })
    await userEvent.click(confirmButton)
    expect(screen.getByRole('button', { name: 'Approving proposal...' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Approving proposal...' }))
    expect(actionClient.approve).toHaveBeenCalledTimes(1)
    await act(async () => request.resolve({ id: pending.id, status: 'approved', approved_at: null, approved_by: 'u1', approval_parameters: pending.action_parameters, version_number: 2 }))
    await screen.findByText(/Proposal approved/)
  })

  it('ignores detail responses after selecting a different proposal', async () => {
    const first = proposal({ id: 'proposal-1', action_parameters: { subject: 'First detail' } })
    const second = proposal({ id: 'proposal-2', action_parameters: { subject: 'Second detail' }, action_type: 'calendar.create_event' })
    const pendingDetail = deferred<ActionProposal>()
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([first, second]))
    vi.mocked(actionClient.get).mockReturnValueOnce(pendingDetail.promise).mockResolvedValueOnce(second)
    renderPage()
    const reviewButtons = await screen.findAllByRole('button', { name: 'Review proposal' })
    await userEvent.click(reviewButtons[0])
    const firstSignal = vi.mocked(actionClient.get).mock.calls[0][2]!
    await userEvent.click(reviewButtons[1])
    expect(firstSignal.aborted).toBe(true)
    expect(await screen.findByText('Second detail')).toBeInTheDocument()
    await act(async () => pendingDetail.resolve(first))
    expect(screen.queryByText('First detail')).not.toBeInTheDocument()
    expect(screen.getByText('Second detail')).toBeInTheDocument()
  })

  it('exposes execution only for approved proposals', async () => {
    const statuses = ['pending', 'rejected', 'executing', 'completed', 'failed', 'uncertain', 'expired'] as const
    for (const status of statuses) {
      vi.mocked(actionClient.list).mockResolvedValueOnce(page([proposal({ id: `p-${status}`, status })]))
      vi.mocked(actionClient.get).mockResolvedValueOnce(proposal({ id: `p-${status}`, status }))
      const { unmount } = renderPage()
      await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
      await screen.findByRole('heading', { name: 'Send email' })
      expect(screen.queryByRole('button', { name: 'Execute approved action' })).not.toBeInTheDocument()
      unmount()
    }
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([proposal({ status: 'approved', version_number: 8 })]))
    vi.mocked(actionClient.get).mockResolvedValueOnce(proposal({ status: 'approved', version_number: 8 }))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    expect(await screen.findByRole('button', { name: 'Execute approved action' })).toBeInTheDocument()
  })

  it('requires explicit execution confirmation and identifies the actual tool and operation', async () => {
    const approved = proposal({ status: 'approved', version_number: 12 })
    vi.mocked(actionClient.get).mockResolvedValueOnce(approved)
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Execute approved action' }))
    const confirmation = screen.getByRole('region', { name: 'Confirm proposal execute' })
    expect(confirmation).toHaveTextContent('gmail.send_email')
    expect(confirmation).toHaveTextContent('Send email')
    expect(actionClient.execute).not.toHaveBeenCalled()
  })

  it('executes once with the authoritative version and synchronizes completed status and provider reference', async () => {
    const approved = proposal({ status: 'approved', version_number: 23 })
    vi.mocked(actionClient.get).mockResolvedValueOnce(approved)
    vi.mocked(actionClient.execute).mockResolvedValueOnce({
      id: approved.id, status: 'completed', execution_result: { provider_reference: 'gmail-message-123', accepted: true },
      executed_at: '2026-11-07T11:00:00Z', error_message: null, version_number: 25,
    })
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Execute approved action' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm execute' }))
    expect(await screen.findByText('The approved action completed.')).toBeInTheDocument()
    expect(screen.getByText('Status: Completed')).toBeInTheDocument()
    expect(screen.getByText('Completed', { selector: 'dd' })).toBeInTheDocument()
    expect(within(screen.getByLabelText('Execution result')).getByText('gmail-message-123')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Execute approved action' })).not.toBeInTheDocument()
    expect(actionClient.execute).toHaveBeenCalledTimes(1)
    expect(actionClient.execute).toHaveBeenCalledWith('o1', approved.id, 23, expect.any(AbortSignal))
  })

  it('prevents duplicate execution while the request is pending', async () => {
    const approved = proposal({ status: 'approved', version_number: 5 })
    const request = deferred<{ id: string; status: 'completed'; execution_result: Record<string, unknown>; executed_at: string; error_message: null; version_number: number }>()
    vi.mocked(actionClient.get).mockResolvedValueOnce(approved)
    vi.mocked(actionClient.execute).mockReturnValueOnce(request.promise)
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Execute approved action' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm execute' }))
    const executing = screen.getByRole('button', { name: 'Executing proposal...' })
    expect(executing).toBeDisabled()
    await userEvent.click(executing)
    expect(actionClient.execute).toHaveBeenCalledTimes(1)
    await act(async () => request.resolve({ id: approved.id, status: 'completed', execution_result: {}, executed_at: '2026-11-07T11:00:00Z', error_message: null, version_number: 7 }))
    expect(await screen.findByText('The approved action completed.')).toBeInTheDocument()
  })

  it('displays failed execution as failure with the returned error message', async () => {
    const approved = proposal({ status: 'approved', version_number: 2 })
    vi.mocked(actionClient.get).mockResolvedValueOnce(approved)
    vi.mocked(actionClient.execute).mockResolvedValueOnce({ id: approved.id, status: 'failed', execution_result: { code: 'provider_rejected' }, executed_at: '2026-11-07T11:00:00Z', error_message: 'Gmail rejected this message.', version_number: 4 })
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Execute approved action' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm execute' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Gmail rejected this message.')
    expect(screen.getByText('Status: Failed')).toBeInTheDocument()
    expect(screen.getByText('Failed', { selector: 'dd' })).toBeInTheDocument()
    expect(screen.getAllByText('Gmail rejected this message.')).toHaveLength(2)
    expect(screen.queryByText('The approved action completed.')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Execute approved action' })).not.toBeInTheDocument()
  })

  it('shows the exact uncertain caution without calling the outcome success or failure', async () => {
    const approved = proposal({ status: 'approved', version_number: 9 })
    vi.mocked(actionClient.get).mockResolvedValueOnce(approved)
    vi.mocked(actionClient.execute).mockResolvedValueOnce({ id: approved.id, status: 'uncertain', execution_result: { code: 'timeout', message: 'Provider timeout' }, executed_at: '2026-11-07T11:00:00Z', error_message: 'Provider did not confirm.', version_number: 11 })
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Execute approved action' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm execute' }))
    expect(await screen.findByRole('status')).toHaveTextContent('The provider did not confirm the outcome. Do not assume it failed or succeeded.')
    expect(screen.getByText('Status: Uncertain')).toBeInTheDocument()
    expect(screen.getByText('Uncertain', { selector: 'dd' })).toHaveClass('proposal-status-uncertain')
    expect(screen.queryByText('Provider Reference')).not.toBeInTheDocument()
    expect(screen.getByText('Provider timeout')).toBeInTheDocument()
    expect(screen.getByText('Provider did not confirm.')).toBeInTheDocument()
    expect(screen.queryByText('The approved action completed.')).not.toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Execute approved action' })).not.toBeInTheDocument()
  })

  it.each([
    ['stale_proposal_version', 'Proposal version mismatch. Refresh before executing. (stale_proposal_version)'],
    ['proposal_not_approved', 'Proposal is completed; only approved proposals can be executed. (proposal_not_approved)'],
  ])('refreshes %s conflicts without automatically retrying execution', async (_code, detail) => {
    const approved = proposal({ status: 'approved', version_number: 3 })
    const latest = proposal({ status: 'completed', version_number: 5, execution_result: { provider_reference: 'already-done' } })
    vi.mocked(actionClient.get).mockResolvedValueOnce(approved).mockResolvedValueOnce(latest)
    vi.mocked(actionClient.execute).mockRejectedValueOnce(new ApiRequestError(409, detail))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Execute approved action' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm execute' }))
    expect(await screen.findByText('Status: Completed')).toBeInTheDocument()
    expect(await screen.findByText(/proposal is now Completed/i)).toBeInTheDocument()
    expect(within(screen.getByLabelText('Execution result')).getByText('already-done')).toBeInTheDocument()
    expect(actionClient.get).toHaveBeenCalledTimes(2)
    expect(actionClient.execute).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('button', { name: 'Execute approved action' })).not.toBeInTheDocument()
  })

  it('blocks execution after refresh failure until the employee explicitly retries refresh', async () => {
    const approved = proposal({ status: 'approved', version_number: 4 })
    vi.mocked(actionClient.get).mockResolvedValueOnce(approved).mockRejectedValueOnce(new ApiRequestError(503, 'Refresh unavailable'))
    vi.mocked(actionClient.execute).mockRejectedValueOnce(new ApiRequestError(409, 'Proposal version mismatch. (stale_proposal_version)'))
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'Review proposal' }))
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Execute approved action' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm execute' }))
    expect(await screen.findByText(/Further action is blocked until it is refreshed/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry loading updated proposal' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Execute approved action' })).not.toBeInTheDocument()
    vi.mocked(actionClient.get).mockResolvedValueOnce(proposal({ status: 'approved', version_number: 6 }))
    await userEvent.click(screen.getByRole('button', { name: 'Retry loading updated proposal' }))
    expect(screen.getByLabelText('Proposal metadata')).toHaveTextContent('Version6')
    expect(screen.getByRole('button', { name: 'I reviewed the updated proposal' })).toBeInTheDocument()
    expect(actionClient.execute).toHaveBeenCalledTimes(1)
    await userEvent.click(screen.getByRole('button', { name: 'I reviewed the updated proposal' }))
    expect(screen.getByRole('button', { name: 'Execute approved action' })).toBeInTheDocument()
    vi.mocked(actionClient.execute).mockResolvedValueOnce({ id: approved.id, status: 'completed', execution_result: {}, executed_at: '2026-11-07T11:00:00Z', error_message: null, version_number: 8 })
    await userEvent.click(screen.getByRole('button', { name: 'Execute approved action' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm execute' }))
    await screen.findByText('The approved action completed.')
    expect(actionClient.execute).toHaveBeenCalledTimes(2)
    expect(actionClient.execute).toHaveBeenLastCalledWith('o1', approved.id, 6, expect.any(AbortSignal))
  })

  it('does not let an execution response overwrite the currently selected proposal', async () => {
    const first = proposal({ id: 'proposal-1', status: 'approved' })
    const second = proposal({ id: 'proposal-2', status: 'approved', action_type: 'calendar.create_event', action_parameters: { summary: 'Second action' } })
    const pendingExecution = deferred<{ id: string; status: 'completed'; execution_result: Record<string, unknown>; executed_at: string; error_message: null; version_number: number }>()
    vi.mocked(actionClient.list).mockResolvedValueOnce(page([first, second]))
    vi.mocked(actionClient.get).mockResolvedValueOnce(first).mockResolvedValueOnce(second)
    vi.mocked(actionClient.execute).mockReturnValueOnce(pendingExecution.promise)
    renderPage()
    const reviewButtons = await screen.findAllByRole('button', { name: 'Review proposal' })
    await userEvent.click(reviewButtons[0])
    await screen.findByRole('heading', { name: 'Send email' })
    await userEvent.click(screen.getByRole('button', { name: 'Execute approved action' }))
    await userEvent.click(screen.getByRole('button', { name: 'Confirm execute' }))
    await userEvent.click(reviewButtons[1])
    expect(await screen.findByText('Second action')).toBeInTheDocument()
    await act(async () => pendingExecution.resolve({ id: first.id, status: 'completed', execution_result: { provider_reference: 'stale-reference' }, executed_at: '2026-11-07T11:00:00Z', error_message: null, version_number: 3 }))
    expect(screen.getByText('Second action')).toBeInTheDocument()
    expect(screen.queryByText('The approved action completed.')).not.toBeInTheDocument()
    expect(screen.queryByText('stale-reference')).not.toBeInTheDocument()
  })
})
