import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import type { Commitment, Task, WorkPageResult } from '../src/types/work'

const API_BASE = process.env.E2E_API_BASE_URL ?? ''
const LIVE_ENABLED = process.env.E2E_CONTROLLED_API === '1'

async function api<T>(request: APIRequestContext, token: string, method: string, path: string, data?: unknown): Promise<T> {
  const response = await request.fetch(`${API_BASE}${path}`, { method, data, headers: { Authorization: `Bearer ${token}` } })
  expect(response.ok(), `${method} ${path} failed with ${response.status()}`).toBeTruthy()
  return response.status() === 204 ? undefined as T : await response.json() as T
}

async function register(request: APIRequestContext, email: string) {
  const response = await request.post(`${API_BASE}/auth/register`, { data: { email, password: 'BrowserWork!2026', display_name: 'Controlled Work User' } })
  expect(response.status()).toBe(201)
  const body = await response.json() as { access_token: string }
  const user = await api<{ id: string }>(request, body.access_token, 'GET', '/auth/me')
  return { email, token: body.access_token, id: user.id }
}

async function confirmHttp(page: Page, button: string, method: string, path: string, status: number) {
  const completed = page.waitForResponse((response) => new URL(response.url()).pathname.endsWith(`/api/v1${path}`) && response.request().method() === method)
  await page.getByRole('button', { name: button, exact: true }).click()
  const response = await completed
  expect(response.status()).toBe(status)
  return response
}

test.describe('manual work with real controlled API and PostgreSQL', () => {
  test.skip(!LIVE_ENABLED, 'Requires E2E_CONTROLLED_API=1 and the owned-schema runner.')
  test.use({ timezoneId: 'UTC' })

  for (const viewport of [{ name: 'desktop', width: 1280, height: 900 }, { name: 'mobile', width: 390, height: 844 }]) {
    test(`reviewed sources, catch-up dates and independent lifecycles (${viewport.name})`, async ({ page, request }) => {
      await page.setViewportSize(viewport)
      const server = new URL(API_BASE)
      expect(server.hostname).toBe('127.0.0.1')
      expect(server.protocol).toBe('http:')
      const health = await request.get(`${API_BASE}/health`)
      expect(health.ok()).toBeTruthy()
      expect(health.headers()['x-actflow-test-schema']).toMatch(/^actflow_test_[a-f0-9]{32}$/)
      expect(health.headers()['x-actflow-external-models']).toBe('disabled')
      await page.route('**/api/v1/**', async (route) => {
        if (!route.request().url().startsWith(`${API_BASE}/`)) {
          await route.abort('blockedbyclient')
          throw new Error('Browser attempted an API outside the controlled server.')
        }
        await route.continue()
      })
      const run = `${viewport.name}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`
      const owner = await register(request, `work-owner-${run}@e2e-actflow.dev`)
      const peer = await register(request, `work-peer-${run}@e2e-actflow.dev`)
      const org = await api<{ id: string; name: string }>(request, owner.token, 'POST', '/organizations', { name: `Work ${run}`, slug: `work-${run}` })
      const workspace = await api<{ id: string }>(request, owner.token, 'POST', `/organizations/${org.id}/workspaces`, { workspace_type: 'general', name: `Work workspace ${run}` })
      await api(request, owner.token, 'POST', `/organizations/${org.id}/members`, { user_id: peer.id, role: 'member' })
      const conversation = await api<{ id: string }>(request, owner.token, 'POST', '/conversations', { workspace_id: workspace.id, title: 'Reviewed work source' })
      const sourceText = 'Maybe we should deliver the proposal. The owner and deadline are not confirmed.'
      const source = await api<{ user_message: { id: string } }>(request, owner.token, 'POST', `/conversations/${conversation.id}/messages`, { content: sourceText })
      expect((await api<WorkPageResult<Commitment>>(request, owner.token, 'GET', `/commitments?workspace_id=${workspace.id}`)).total).toBe(0)
      const errors: string[] = []
      page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
      page.on('pageerror', (error) => errors.push(String(error)))
      await page.goto('/login')
      await page.getByLabel('Email', { exact: true }).fill(owner.email)
      await page.getByLabel('Password', { exact: true }).fill('BrowserWork!2026')
      await page.getByRole('button', { name: 'Sign In', exact: true }).click()
      await expect(page).toHaveURL(/\/daily/)
      await page.goto('/organizations')
      const selectOrg = page.getByRole('button', { name: `Select organization ${org.name}` })
      if (await selectOrg.isEnabled()) await selectOrg.click()
      await expect(selectOrg).toBeDisabled()
      await page.goto('/work')
      await page.getByRole('combobox', { name: 'Work workspace' }).selectOption(workspace.id)
      await page.goto('/assistant')
      await expect(page.getByText(sourceText)).toBeVisible()
      const writes: string[] = []
      page.on('request', (outgoing) => {
        if (/\/api\/v1\/(tasks|commitments)(\/|\?|$)/.test(outgoing.url()) && ['POST', 'PATCH', 'DELETE'].includes(outgoing.method())) writes.push(outgoing.method())
      })
      await page.getByRole('button', { name: 'Create commitment', exact: true }).click()
      await expect(page.getByRole('textbox', { name: 'Title', exact: true })).toHaveValue('')
      await expect(page.getByRole('textbox', { name: 'Description (optional)', exact: true })).toHaveValue(sourceText)
      await expect(page.getByLabel('Due date (optional, browser timezone)', { exact: true })).toHaveValue('')
      await page.getByRole('textbox', { name: 'Title', exact: true }).fill(`Deliver proposal ${run}`)
      await page.getByRole('textbox', { name: 'Committed to (optional)', exact: true }).fill('Controlled client')
      await page.getByRole('button', { name: 'Review commitment', exact: true }).click()
      expect(writes).toHaveLength(0)
      const committed = await confirmHttp(page, 'Confirm and create commitment', 'POST', '/commitments', 201)
      const commitment = await committed.json() as Commitment
      expect(commitment.source_type).toBe('conversation')
      expect(commitment.source_reference).toBe(source.user_message.id)
      expect(commitment.status).toBe('pending')
      expect(commitment.due_at).toBeNull()
      await expect(page.getByText(/Commitment created pending after your review/)).toBeVisible()
      await page.getByRole('link', { name: 'Work', exact: true }).click()
      await page.getByRole('button', { name: 'Create task', exact: true }).click()
      const taskTitle = `Prepare proposal ${run}`
      await page.getByRole('textbox', { name: 'Title', exact: true }).fill(taskTitle)
      await page.getByRole('textbox', { name: 'Description (optional)', exact: true }).fill('Explicit catch-up plan without moving its deadline.')
      await page.getByRole('combobox', { name: 'Assigned to', exact: true }).selectOption(peer.id)
      const dueInput = new Date(Date.now() - 86400000).toISOString().slice(0, 16)
      const scheduledInput = new Date(Date.now() + 86400000).toISOString().slice(0, 16)
      await page.getByLabel('Due date (optional, browser timezone)', { exact: true }).fill(dueInput)
      await page.getByLabel('Scheduled date (optional, browser timezone)', { exact: true }).fill(scheduledInput)
      await page.getByRole('button', { name: 'Review task', exact: true }).click()
      const task = await (await confirmHttp(page, 'Confirm and create task', 'POST', '/tasks', 201)).json() as Task
      expect(task.is_overdue).toBe(true)
      expect(Date.parse(task.due_at!)).toBe(Date.parse(`${dueInput}:00Z`))
      expect(Date.parse(task.scheduled_at!)).toBe(Date.parse(`${scheduledInput}:00Z`))
      const peerView = await api<Task>(request, peer.token, 'GET', `/tasks/${task.id}?workspace_id=${workspace.id}`)
      expect(peerView.can_edit).toBe(false)
      expect(peerView.can_change_status).toBe(true)
      const denied = await request.patch(`${API_BASE}/tasks/${task.id}?workspace_id=${workspace.id}`, { headers: { Authorization: `Bearer ${peer.token}` }, data: { expected_version: 1, title: 'Unauthorized edit' } })
      expect(denied.status()).toBe(403)
      await api<Task>(request, peer.token, 'PATCH', `/tasks/${task.id}?workspace_id=${workspace.id}`, { expected_version: 1, status: 'in_progress' })
      const stale = await request.patch(`${API_BASE}/tasks/${task.id}?workspace_id=${workspace.id}`, { headers: { Authorization: `Bearer ${owner.token}` }, data: { expected_version: 1, status: 'completed' } })
      expect(stale.status()).toBe(409)
      const pendingTitle = `Confirm availability ${run}`
      const pending = await api<Task>(request, owner.token, 'POST', '/tasks', { workspace_id: workspace.id, title: pendingTitle })
      await page.getByRole('button', { name: `Inspect commitment Deliver proposal ${run}` }).click()
      for (const candidate of [task, pending]) {
        await page.getByRole('combobox', { name: 'Task to link', exact: true }).selectOption(candidate.id)
        await page.getByRole('button', { name: 'Review task link', exact: true }).click()
        await confirmHttp(page, 'Confirm task link', 'POST', `/commitments/${commitment.id}/tasks`, 200)
        await expect(page.getByRole('button', { name: `Inspect linked task ${candidate.title}` })).toBeVisible()
      }
      await page.getByRole('button', { name: `Inspect linked task ${taskTitle}` }).click()
      await page.getByRole('combobox', { name: 'Next task status', exact: true }).selectOption('completed')
      await page.getByRole('button', { name: 'Review task status change', exact: true }).click()
      const completed = await (await confirmHttp(page, 'Confirm task completion', 'PATCH', `/tasks/${task.id}`, 200)).json() as Task
      expect(completed.status).toBe('completed')
      const beforeFulfillment = await api<Commitment>(request, owner.token, 'GET', `/commitments/${commitment.id}?workspace_id=${workspace.id}`)
      expect(beforeFulfillment.status).toBe('pending')
      expect(beforeFulfillment.fulfilled_at).toBeNull()
      await page.getByRole('button', { name: `Inspect commitment Deliver proposal ${run}` }).click()
      await page.getByRole('combobox', { name: 'Next commitment status', exact: true }).selectOption('fulfilled')
      await page.getByRole('button', { name: 'Review commitment status change', exact: true }).click()
      await confirmHttp(page, 'Confirm commitment fulfillment', 'PATCH', `/commitments/${commitment.id}`, 200)
      expect((await api<Task>(request, owner.token, 'GET', `/tasks/${pending.id}?workspace_id=${workspace.id}`)).status).toBe('pending')
      expect((await api<Task>(request, owner.token, 'GET', `/tasks/${task.id}?workspace_id=${workspace.id}`)).completed_at).toBe(completed.completed_at)
      await page.getByRole('button', { name: `Unlink task ${taskTitle}` }).click()
      await confirmHttp(page, 'Confirm task unlink', 'DELETE', `/commitments/${commitment.id}/tasks/${task.id}`, 204)
      await expect(page.getByText(/Task unlinked explicitly/)).toBeVisible()
      await page.getByRole('button', { name: 'Archive commitment', exact: true }).click()
      await expect(page.getByRole('button', { name: 'Confirm commitment archive', exact: true })).toBeDisabled()
      await page.getByRole('checkbox', { name: /archives only this commitment/ }).check()
      await confirmHttp(page, 'Confirm commitment archive', 'DELETE', `/commitments/${commitment.id}`, 204)
      const intact = await api<Task>(request, owner.token, 'GET', `/tasks/${pending.id}?workspace_id=${workspace.id}`)
      expect(intact.status).toBe('pending')
      expect(intact.commitment_id).toBeNull()
      for (const record of [task, pending]) {
        await page.getByRole('button', { name: `Inspect task ${record.title}` }).click()
        await page.getByRole('button', { name: 'Archive task', exact: true }).click()
        await page.getByRole('checkbox', { name: /archives only this task/ }).check()
        await confirmHttp(page, 'Confirm task archive', 'DELETE', `/tasks/${record.id}`, 204)
      }
      expect((await api<WorkPageResult<Task>>(request, owner.token, 'GET', `/tasks?workspace_id=${workspace.id}`)).total).toBe(0)
      expect((await api<WorkPageResult<Commitment>>(request, owner.token, 'GET', `/commitments?workspace_id=${workspace.id}`)).total).toBe(0)
      const storage = await page.evaluate(() => Object.values(localStorage).join(' '))
      expect(storage).not.toContain(sourceText)
      expect(storage).not.toContain(taskTitle)
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
      expect(errors).toEqual([])
    })
  }
})
