import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

// Controlled live/DB journey. Never included in the offline frontend unit command.
const MAIL_DOMAIN = 'e2e-actflow.dev'
const API_BASE = process.env.E2E_API_BASE_URL ?? 'http://127.0.0.1:8001/api/v1'
const WEB_BASE = process.env.E2E_WEB_BASE_URL ?? 'http://127.0.0.1:5174'
const PASSWORD = 'Passw0rd!e2e12'
const ACCEPT_PATH = '/organizations/invitations/accept'

function uid(prefix: string) { return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}` }
function email(local: string) { return `${local}@${MAIL_DOMAIN}` }

async function registerUser(request: APIRequestContext, local: string, name: string) {
  const addr = email(local)
  const response = await request.post(`${API_BASE}/auth/register`, { data: { email: addr, password: PASSWORD, display_name: name } })
  expect([200, 201]).toContain(response.status())
  const body = await response.json() as { access_token: string }
  const identity = await request.get(`${API_BASE}/auth/me`, { headers: { Authorization: `Bearer ${body.access_token}` } })
  expect(identity.status()).toBe(200)
  return { email: addr, token: body.access_token, id: (await identity.json() as { id: string }).id }
}

async function api<T>(request: APIRequestContext, token: string, method: string, path: string, data?: unknown): Promise<T> {
  const response = await request.fetch(`${API_BASE}${path}`, { method, headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, data })
  expect(response.ok(), `${method} ${path}: HTTP ${response.status()}`).toBeTruthy()
  if (response.status() === 204) return undefined as T
  return await response.json() as T
}

async function deny(request: APIRequestContext, token: string, method: string, path: string, data?: unknown) {
  return request.fetch(`${API_BASE}${path}`, { method, headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' }, data })
}

async function loginUi(page: Page, addr: string, environment: 'admin' | 'fresh') {
  await page.goto(`${WEB_BASE}/login`)
  await page.getByLabel('Email', { exact: true }).fill(addr)
  await page.getByLabel('Password', { exact: true }).fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign In', exact: true }).click()
  await expect(page).toHaveURL(environment === 'admin' ? /\/admin$/ : /\/onboarding$/, { timeout: 15_000 })
  return await page.evaluate(() => localStorage.getItem('actflow_token'))
}

test.describe('role and assignment management (controlled live API)', () => {
  test.skip(process.env.E2E_CONTROLLED_API !== '1', 'Requires explicitly authorized, owned-schema live API verification.')
  test.beforeEach(async ({ page, request }) => {
    expect(new URL(API_BASE).hostname).toBe('127.0.0.1')
    expect(new URL(API_BASE).protocol).toBe('http:')
    const health = await request.get(`${API_BASE}/health`)
    expect(health.ok()).toBeTruthy()
    expect(health.headers()['x-actflow-test-schema']).toMatch(/^actflow_test_[a-f0-9]{32}$/)
    expect(health.headers()['x-actflow-external-models']).toBe('disabled')
    await page.route('**/api/v1/**', async (route) => {
      if (!route.request().url().startsWith(`${API_BASE}/`)) {
        await route.abort('blockedbyclient')
        throw new Error('Browser attempted an API outside the controlled runner.')
      }
      await route.continue()
    })
  })

  test('browser: Admin destination, employee permissions, explicit assignment, invitation acceptance and separate-identity handover', async ({ page, request }) => {
    const consoleErrors: string[] = []
    page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()) })
    page.on('pageerror', (error) => consoleErrors.push(String(error)))
    page.on('dialog', (dialog) => void dialog.accept())
    const run = uid('browser')
    const admin = await registerUser(request, `admin-${run}`, 'Admin')
    const employee = await registerUser(request, `employee-${run}`, 'Employee')
    const successor = await registerUser(request, `successor-${run}`, 'Separate Admin identity')
    const invitee = await registerUser(request, `invitee-${run}`, 'Invitee')
    const org = await api<{ id: string; name: string }>(request, admin.token, 'POST', '/organizations', { name: `E2E Org ${run}`, slug: run })

    const initialAdminSession = await loginUi(page, admin.email, 'admin')
    expect(initialAdminSession).toBeTruthy()
    await expect(page.getByRole('heading', { name: 'Organization overview', exact: true })).toBeVisible()
    await expect(page.getByLabel('Organization', { exact: true })).toHaveValue(org.id)
    await page.reload()
    await expect(page.getByLabel('Organization', { exact: true })).toHaveValue(org.id)
    const adminAccess = await api<{ environment: string; workspace_id: string | null }>(request, admin.token, 'GET', `/organizations/${org.id}/access`)
    expect(adminAccess).toMatchObject({ environment: 'admin', workspace_id: null })

    await page.getByLabel('Registered employee user ID', { exact: true }).fill(employee.id)
    await page.getByRole('button', { name: 'Add employee', exact: true }).click()
    const row = page.getByTestId(`member-${employee.id}`)
    await expect(row).toContainText('Employee / active')
    await expect(row.getByRole('button', { name: 'Grant workspace creation' })).toBeEnabled()
    await row.getByRole('button', { name: 'Grant workspace creation' }).click()
    await expect(row).toContainText('Workspace creation: Granted')
    const before = await api<{ workspace_id: string | null; can_create_workspaces: boolean }>(request, employee.token, 'GET', `/organizations/${org.id}/access`)
    expect(before).toMatchObject({ workspace_id: null, can_create_workspaces: true })

    await page.getByLabel('New workspace name', { exact: true }).fill(`Workspace ${run}`)
    await page.getByRole('button', { name: 'Create workspace', exact: true }).click()
    await expect(page.getByText(/Creation does not assign you, select the workspace/)).toBeVisible()
    const workspaces = await api<{ id: string; name: string }[]>(request, admin.token, 'GET', `/organizations/${org.id}/workspaces`)
    const workspace = workspaces.find((item) => item.name === `Workspace ${run}`)!
    expect(workspace).toBeTruthy()
    expect(await api<unknown[]>(request, admin.token, 'GET', `/organizations/${org.id}/users/${admin.id}/workspace-memberships`)).toEqual([])
    await expect(page.getByRole('button', { name: `Manage workspace ${workspace.name}` })).toBeEnabled()
    await page.getByLabel('Employee to assign', { exact: true }).selectOption(employee.id)
    await expect(page.getByLabel('Assignment target workspace', { exact: true })).toHaveValue('')
    await expect(page.getByRole('button', { name: 'Assign employee', exact: true })).toBeDisabled()
    await page.getByLabel('Assignment target workspace', { exact: true }).selectOption(workspace.id)
    await page.getByRole('button', { name: 'Assign employee', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Reassign employee', exact: true })).toBeVisible()
    const assigned = await api<{ workspace_id: string | null }>(request, employee.token, 'GET', `/organizations/${org.id}/access`)
    expect(assigned.workspace_id).toBe(workspace.id)

    await page.getByLabel('Invite employee email', { exact: true }).fill(invitee.email)
    await page.getByRole('button', { name: 'Create employee invitation', exact: true }).click()
    const invitationUrl = await page.getByLabel('One-time invitation link', { exact: true }).inputValue()
    expect(new URL(invitationUrl).pathname).toBe('/invitations/accept')
    await page.getByRole('button', { name: 'Logout', exact: true }).click()
    await loginUi(page, invitee.email, 'fresh')
    await page.goto(invitationUrl)
    await page.getByRole('button', { name: 'Accept invitation', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Awaiting workspace assignment', exact: true })).toBeVisible()
    const inviteeAccess = await api<{ role: string; workspace_id: string | null }>(request, invitee.token, 'GET', `/organizations/${org.id}/access`)
    expect(inviteeAccess).toMatchObject({ role: 'member', workspace_id: null })

    await page.getByRole('button', { name: 'Logout', exact: true }).click()
    const currentAdminSession = await loginUi(page, admin.email, 'admin')
    expect(currentAdminSession).toBeTruthy()
    await page.getByLabel('New Admin registered user ID', { exact: true }).fill(successor.id)
    await page.getByRole('button', { name: 'Transfer Admin', exact: true }).click()
    await expect(page).toHaveURL(/\/onboarding$/)
    const successorAccess = await api<{ role: string; environment: string; workspace_id: string | null }>(request, successor.token, 'GET', `/organizations/${org.id}/access`)
    expect(successorAccess).toMatchObject({ role: 'admin', environment: 'admin', workspace_id: null })
    expect((await deny(request, currentAdminSession!, 'GET', `/organizations/${org.id}/access`)).status()).toBe(403)
    expect(consoleErrors).toEqual([])
  })

  test('API: immutable identities, permission-only creation, assignment/reassignment/removal, invitation lifecycle and negative authorization', async ({ request }) => {
    const run = uid('api')
    const admin = await registerUser(request, `admin-${run}`, 'Admin')
    const employee = await registerUser(request, `employee-${run}`, 'Employee')
    const invitee = await registerUser(request, `invitee-${run}`, 'Invitee')
    const outsider = await registerUser(request, `outsider-${run}`, 'Outsider')
    const successor = await registerUser(request, `successor-${run}`, 'Separate Admin')
    const org = await api<{ id: string }>(request, admin.token, 'POST', '/organizations', { name: `E2E ${run}`, slug: run })
    const member = await api<{ role: string; can_create_workspaces: boolean }>(request, admin.token, 'POST', `/organizations/${org.id}/members`, { user_id: employee.id, role: 'member' })
    expect(member).toMatchObject({ role: 'member', can_create_workspaces: false })
    const conversion = await deny(request, admin.token, 'PATCH', `/organizations/${org.id}/members/${employee.id}`, { role: 'admin' })
    expect(conversion.status()).toBe(409)
    expect((await deny(request, admin.token, 'PATCH', `/organizations/${org.id}/members/${employee.id}`, { role: 'owner' })).status()).toBe(422)
    const employeeAccess = await api<{ role: string; environment: string; workspace_id: string | null }>(request, employee.token, 'GET', `/organizations/${org.id}/access`)
    expect(employeeAccess).toMatchObject({ role: 'member', environment: 'employee', workspace_id: null })
    expect((await deny(request, employee.token, 'GET', `/organizations/${org.id}/members`)).status()).toBe(403)
    expect((await deny(request, employee.token, 'POST', `/organizations/${org.id}/workspaces`, { workspace_type: 'general' })).status()).toBe(403)

    await api(request, admin.token, 'PATCH', `/organizations/${org.id}/members/${employee.id}`, { can_create_workspaces: true })
    const first = await api<{ id: string }>(request, employee.token, 'POST', `/organizations/${org.id}/workspaces`, { workspace_type: 'general', name: 'Employee-created metadata only' })
    expect(await api<unknown[]>(request, employee.token, 'GET', `/organizations/${org.id}/workspaces`)).toEqual([])
    expect((await api<{ workspace_id: string | null }>(request, employee.token, 'GET', `/organizations/${org.id}/access`)).workspace_id).toBeNull()
    await api(request, admin.token, 'POST', `/organizations/${org.id}/workspaces/${first.id}/members`, { user_id: employee.id, role: 'member' })
    const second = await api<{ id: string }>(request, employee.token, 'POST', `/organizations/${org.id}/workspaces`, { workspace_type: 'general', name: 'No implicit reassignment' })
    expect((await api<{ workspace_id: string | null }>(request, employee.token, 'GET', `/organizations/${org.id}/access`)).workspace_id).toBe(first.id)
    await api(request, admin.token, 'PATCH', `/organizations/${org.id}/workspaces/${second.id}/members/${employee.id}`)
    expect((await api<{ workspace_id: string | null }>(request, employee.token, 'GET', `/organizations/${org.id}/access`)).workspace_id).toBe(second.id)
    await api(request, admin.token, 'PATCH', `/organizations/${org.id}/members/${employee.id}`, { status: 'inactive' })
    expect((await api<{ status: string }[]>(request, admin.token, 'GET', `/organizations/${org.id}/users/${employee.id}/workspace-memberships`)).filter((entry) => entry.status === 'active')).toEqual([])
    await api(request, admin.token, 'PATCH', `/organizations/${org.id}/members/${employee.id}`, { status: 'active' })
    expect((await api<{ workspace_id: string | null }>(request, employee.token, 'GET', `/organizations/${org.id}/access`)).workspace_id).toBeNull()

    const duplicateEmail = email(`duplicate-${run}`)
    await api(request, admin.token, 'POST', `/organizations/${org.id}/invitations`, { email: duplicateEmail, role: 'member' })
    expect((await deny(request, admin.token, 'POST', `/organizations/${org.id}/invitations`, { email: duplicateEmail, role: 'member' })).status()).toBe(409)
    const canceled = await api<{ id: string; invitation_token: string }>(request, admin.token, 'POST', `/organizations/${org.id}/invitations`, { email: invitee.email, role: 'member' })
    await api(request, admin.token, 'DELETE', `/organizations/${org.id}/invitations/${canceled.id}`)
    expect((await deny(request, invitee.token, 'POST', ACCEPT_PATH, { token: canceled.invitation_token })).status()).toBe(409)
    const invitation = await api<{ invitation_token: string }>(request, admin.token, 'POST', `/organizations/${org.id}/invitations`, { email: invitee.email, role: 'member' })
    expect((await deny(request, outsider.token, 'POST', ACCEPT_PATH, { token: invitation.invitation_token })).status()).toBe(403)
    await api(request, invitee.token, 'POST', ACCEPT_PATH, { token: invitation.invitation_token })
    expect((await deny(request, invitee.token, 'POST', ACCEPT_PATH, { token: invitation.invitation_token })).status()).toBe(409)
    expect((await api<{ workspace_id: string | null }>(request, invitee.token, 'GET', `/organizations/${org.id}/access`)).workspace_id).toBeNull()
    expect((await deny(request, outsider.token, 'GET', `/organizations/${org.id}/members`)).status()).toBe(403)
    expect((await deny(request, employee.token, 'GET', `/organizations/${org.id}/audit-events`)).status()).toBe(403)
    const removed = await api<{ role: string; status: string }>(request, admin.token, 'DELETE', `/organizations/${org.id}/members/${employee.id}`)
    expect(removed).toMatchObject({ role: 'member', status: 'removed' })
    expect((await deny(request, employee.token, 'GET', `/organizations/${org.id}/access`)).status()).toBe(403)
    await api(request, admin.token, 'POST', `/organizations/${org.id}/members/${successor.id}/transfer-admin`)
    const handover = await api<{ role: string; workspace_id: string | null }>(request, successor.token, 'GET', `/organizations/${org.id}/access`)
    expect(handover).toMatchObject({ role: 'admin', workspace_id: null })
    expect((await deny(request, admin.token, 'GET', `/organizations/${org.id}/access`)).status()).toBe(403)
  })
})
