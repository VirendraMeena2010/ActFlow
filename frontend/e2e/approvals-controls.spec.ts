import { expect, test, type Page, type Route } from '@playwright/test'
import type { ActionProposal } from '../src/types/actions'

const organizationId = 'approvals-org'
const workspaceId = 'approvals-workspace'
const userId = 'approvals-user'
const proposalId = 'proposal-pending'
const completedId = 'proposal-completed'
const uncertainId = 'proposal-uncertain'

const proposal = (overrides: Partial<ActionProposal> = {}): ActionProposal => ({
  id: proposalId,
  organization_id: organizationId,
  workspace_id: workspaceId,
  user_id: userId,
  action_type: 'gmail.send_email',
  action_parameters: { to: ['founder@example.test'], subject: 'Original budget review', body: 'Please review the budget.' },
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
  created_at: '2026-11-07T10:00:00Z',
  updated_at: '2026-11-07T10:00:00Z',
  version_number: 1,
  ...overrides,
})

// Every API request is fulfilled locally; no backend or external provider is used.
async function mockApprovalsApi(page: Page) {
  const pending = proposal()
  const completed = proposal({
    id: completedId,
    action_type: 'gmail.create_draft',
    status: 'completed',
    action_parameters: { to: ['ops@example.test'], subject: 'Completed draft' },
    execution_result: { provider_reference: 'draft-existing-001' },
    version_number: 5,
  })
  const uncertain = proposal({
    id: uncertainId,
    action_type: 'calendar.create_event',
    status: 'approved',
    action_parameters: { summary: 'Quarterly planning', start: '2026-11-09T15:00:00Z' },
    approval_parameters: { summary: 'Quarterly planning', start: '2026-11-09T15:00:00Z' },
    approved_by: userId,
    approved_at: '2026-11-07T10:05:00Z',
    version_number: 8,
  })
  const records = new Map([[pending.id, pending], [completed.id, completed], [uncertain.id, uncertain]])
  const requests: Array<{ method: string; path: string; query: string; body: unknown }> = []
  const unhandled: string[] = []
  let staleApproval = true
  let staleDetail: ActionProposal | null = null

  async function reply(route: Route, body: unknown, status = 200) {
    await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body), headers: { 'Access-Control-Allow-Origin': '*' } })
  }

  await page.addInitScript(() => {
    localStorage.setItem('actflow_token', 'controlled-approvals-token')
    localStorage.setItem('actflow_selection_v1', JSON.stringify({ organizationId: 'approvals-org', workspaceId: 'approvals-workspace' }))
  })
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname.replace('/api/v1', '')
    const method = request.method()
    const headers = {
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Headers': 'Authorization, Content-Type',
      'Access-Control-Allow-Methods': 'GET, POST, PATCH, OPTIONS',
    }
    if (method === 'OPTIONS') {
      await route.fulfill({ status: 204, headers })
      return
    }
    expect(request.headers().authorization).toBe('Bearer controlled-approvals-token')
    const body = request.postData() ? request.postDataJSON() : undefined
    requests.push({ method, path, query: url.search, body })

    if (path === '/auth/me' && method === 'GET') return reply(route, { id: userId, email: 'approvals@example.test', display_name: 'Approvals User' })
    if (path === '/organizations' && method === 'GET') return reply(route, [{ id: organizationId, name: 'Controlled approvals organization', slug: 'approvals-e2e', status: 'active', timezone: 'UTC' }])
    if (path === `/organizations/${organizationId}/access` && method === 'GET') return reply(route, { organization_id: organizationId, role: 'member', environment: 'employee', workspace_id: workspaceId, can_create_workspaces: false })
    if (path === `/organizations/${organizationId}/workspaces` && method === 'GET') return reply(route, [{ id: workspaceId, organization_id: organizationId, workspace_type: 'general', name: 'Approvals workspace', status: 'active', timezone: 'UTC', created_by: userId }])
    if (path === `/organizations/${organizationId}/workspaces/${workspaceId}/members` && method === 'GET') return reply(route, [
      { id: 'approvals-workspace-member', organization_id: organizationId, workspace_id: workspaceId, user_id: userId, status: 'active', role: 'member', assigned_at: '2026-11-07T09:00:00Z', assigned_by: null },
    ])

    if (path === '/actions' && method === 'GET') {
      expect(url.searchParams.get('organization_id')).toBe(organizationId)
      expect(url.searchParams.get('limit')).toBe('50')
      expect(url.searchParams.get('offset')).toBe('0')
      const items = [...records.values()].filter((item) => !url.searchParams.has('status') || item.status === url.searchParams.get('status'))
      return reply(route, { items, total: items.length, limit: 50, offset: 0 })
    }

    const detailMatch = /^\/actions\/([^/]+)$/.exec(path)
    if (detailMatch && method === 'GET') {
      expect(url.searchParams.get('organization_id')).toBe(organizationId)
      const item = detailMatch[1] === proposalId && staleDetail ? staleDetail : records.get(detailMatch[1])
      if (!item) return reply(route, { detail: 'Proposal not found' }, 404)
      return reply(route, item)
    }

    const approveMatch = /^\/actions\/([^/]+)\/approve$/.exec(path)
    if (approveMatch && method === 'PATCH') {
      expect(url.searchParams.get('organization_id')).toBe(organizationId)
      if (approveMatch[1] !== proposalId) return reply(route, { detail: 'Unexpected approval' }, 404)
      expect(body).toEqual({ expected_version: staleDetail?.version_number ?? pending.version_number })
      if (staleApproval) {
        staleApproval = false
        staleDetail = { ...pending, action_parameters: { ...pending.action_parameters, subject: 'Updated budget review' }, version_number: 2 }
        records.set(proposalId, staleDetail)
        return reply(route, { detail: 'Proposal version mismatch. Refresh before approving. (stale_proposal_version)' }, 409)
      }
      expect(body).toEqual({ expected_version: 2 })
      const updated = {
        ...staleDetail!, status: 'approved' as const, approved_by: userId, approved_at: '2026-11-07T10:10:00Z',
        approval_parameters: staleDetail!.action_parameters, version_number: 3,
      }
      records.set(proposalId, updated)
      staleDetail = updated
      return reply(route, { id: updated.id, status: updated.status, approved_at: updated.approved_at, approved_by: updated.approved_by, approval_parameters: updated.approval_parameters, version_number: updated.version_number })
    }

    const executeMatch = /^\/actions\/([^/]+)\/execute$/.exec(path)
    if (executeMatch && method === 'POST') {
      expect(url.searchParams.get('organization_id')).toBe(organizationId)
      if (executeMatch[1] === proposalId) {
        expect(body).toEqual({ expected_version: 3 })
        const updated = { ...records.get(proposalId)!, status: 'completed' as const, execution_result: { provider_reference: 'gmail-message-browser-mock-123' }, executed_at: '2026-11-07T10:15:00Z', version_number: 4 }
        records.set(proposalId, updated)
        return reply(route, { id: proposalId, status: updated.status, execution_result: updated.execution_result, executed_at: updated.executed_at, error_message: null, version_number: updated.version_number })
      }
      if (executeMatch[1] === uncertainId) {
        expect(body).toEqual({ expected_version: 8 })
        const updated = { ...records.get(uncertainId)!, status: 'uncertain' as const, execution_result: { code: 'timeout', message: 'Provider response timed out.' }, executed_at: '2026-11-07T10:20:00Z', error_message: 'The provider did not confirm the outcome.', version_number: 10 }
        records.set(uncertainId, updated)
        return reply(route, { id: uncertainId, status: updated.status, execution_result: updated.execution_result, executed_at: updated.executed_at, error_message: updated.error_message, version_number: updated.version_number })
      }
    }

    unhandled.push(`${method} ${path}`)
    return reply(route, { detail: 'Unhandled controlled approvals API request' }, 404)
  })
  return { requests, unhandled }
}

async function confirmRequest(page: Page, button: string, method: string, path: string, status: number) {
  const response = page.waitForResponse((item) => new URL(item.url()).pathname.endsWith(`/api/v1${path}`) && item.request().method() === method)
  await page.getByRole('button', { name: button, exact: true }).click()
  expect((await response).status()).toBe(status)
}

test('reviews, approves, and executes controlled proposals with mocked API responses only', async ({ page }) => {
  const pageErrors: string[] = []
  page.on('pageerror', (error) => pageErrors.push(String(error)))
  const mock = await mockApprovalsApi(page)

  await page.goto('/approvals')
  await expect(page.getByRole('heading', { name: 'Approvals', exact: true })).toBeVisible()
  const list = page.getByRole('list', { name: 'Action proposal list' })
  await expect(list.getByText('Status: Pending')).toBeVisible()
  await expect(list.getByText('Status: Approved')).toBeVisible()
  await expect(list.getByText('Status: Completed')).toBeVisible()

  const pendingRow = list.getByRole('listitem').filter({ hasText: 'gmail.send_email' })
  await pendingRow.getByRole('button', { name: 'Review proposal' }).click()
  const details = page.getByRole('region', { name: 'Proposal details' })
  await expect(details.getByRole('heading', { name: 'Send email' })).toBeVisible()
  await expect(details).toContainText('Original budget review')
  await expect(details).toContainText('founder@example.test')
  await expect(details).toContainText('Exact proposed parameters')
  await details.getByRole('button', { name: 'Approve', exact: true }).click()
  const approvalConfirmation = page.getByRole('region', { name: 'Confirm proposal approve' })
  await expect(approvalConfirmation).toContainText('exact action parameters currently displayed')
  expect(mock.requests.filter((request) => request.method === 'PATCH' && request.path.endsWith('/approve'))).toHaveLength(0)
  await confirmRequest(page, 'Confirm approve', 'PATCH', `/actions/${proposalId}/approve`, 409)
  await expect(details.getByRole('alert')).toContainText('This proposal changed. Review the updated parameters.')
  await expect(details).toContainText('Updated budget review')
  await expect(details.locator('dd', { hasText: /^2$/ })).toBeVisible()
  await expect(details.getByRole('button', { name: 'Approve', exact: true })).toHaveCount(0)
  await expect(details.getByRole('button', { name: 'I reviewed the updated parameters' })).toBeVisible()

  await details.getByRole('button', { name: 'I reviewed the updated parameters' }).click()
  await details.getByRole('button', { name: 'Approve', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Confirm proposal approve' })).toContainText('version 2')
  await confirmRequest(page, 'Confirm approve', 'PATCH', `/actions/${proposalId}/approve`, 200)
  await expect(details.getByRole('status')).toContainText('Proposal approved.')
  await expect(details).toContainText('StatusApproved')
  await expect(mock.requests.filter((request) => request.method === 'PATCH' && request.path.endsWith('/approve'))).toHaveLength(2)

  await details.getByRole('button', { name: 'Execute approved action' }).click()
  const executeConfirmation = page.getByRole('region', { name: 'Confirm proposal execute' })
  await expect(executeConfirmation).toContainText('gmail.send_email')
  await expect(executeConfirmation).toContainText('Review them before confirming')
  expect(mock.requests.filter((request) => request.method === 'POST' && request.path.endsWith('/execute'))).toHaveLength(0)
  await confirmRequest(page, 'Confirm execute', 'POST', `/actions/${proposalId}/execute`, 200)
  await expect(details.getByRole('status')).toContainText('The approved action completed.')
  await expect(details).toContainText('StatusCompleted')
  await expect(details).toContainText('gmail-message-browser-mock-123')
  await expect(details.getByRole('button', { name: 'Execute approved action' })).toHaveCount(0)

  const uncertainRow = list.getByRole('listitem').filter({ hasText: 'calendar.create_event' })
  await uncertainRow.getByRole('button', { name: 'Review proposal' }).click()
  await expect(details.getByRole('heading', { name: 'Create calendar event' })).toBeVisible()
  await expect(details).toContainText('Quarterly planning')
  await details.getByRole('button', { name: 'Execute approved action' }).click()
  await confirmRequest(page, 'Confirm execute', 'POST', `/actions/${uncertainId}/execute`, 200)
  await expect(details.getByRole('status')).toContainText('The provider did not confirm the outcome. Do not assume it failed or succeeded.')
  await expect(details).toContainText('StatusUncertain')
  await expect(details).toContainText('Provider response timed out.')
  await expect(details.getByRole('button', { name: 'Execute approved action' })).toHaveCount(0)

  expect(mock.requests.some((request) => request.method === 'GET' && request.path === `/actions/${proposalId}`)).toBe(true)
  expect(mock.requests.filter((request) => request.method === 'PATCH' && request.path.endsWith('/approve')).map((request) => request.body)).toEqual([{ expected_version: 1 }, { expected_version: 2 }])
  expect(mock.requests.filter((request) => request.method === 'POST' && request.path.endsWith('/execute')).map((request) => request.body)).toEqual([{ expected_version: 3 }, { expected_version: 8 }])
  expect(mock.unhandled).toEqual([])
  expect(pageErrors).toEqual([])
})
