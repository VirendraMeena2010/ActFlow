import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const API_BASE = process.env.E2E_API_BASE_URL ?? ''
const LIVE_ENABLED = process.env.E2E_CONTROLLED_API === '1'

interface MemoryRecord {
  id: string
  scope: string
  owner_user_id: string | null
  can_edit: boolean
  status: string
  version_number: number
  supersedes_id: string | null
  versions_total?: number
}

async function controlledApi<T>(request: APIRequestContext, token: string, method: string, path: string, data?: unknown): Promise<T> {
  const response = await request.fetch(`${API_BASE}${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}` },
    data,
  })
  expect(response.ok(), `${method} ${path} failed with ${response.status()}`).toBeTruthy()
  return response.status() === 204 ? undefined as T : await response.json() as T
}

async function register(request: APIRequestContext, email: string) {
  const response = await request.post(`${API_BASE}/auth/register`, {
    data: { email, password: 'BrowserMemory!2026', display_name: 'Controlled Memory User' },
  })
  expect(response.status()).toBe(201)
  const body = await response.json() as { access_token: string }
  const user = await controlledApi<{ id: string }>(request, body.access_token, 'GET', '/auth/me')
  return { email, token: body.access_token, id: user.id }
}

async function guardControlledServer(page: Page, request: APIRequestContext) {
  const url = new URL(API_BASE)
  expect(url.protocol).toBe('http:')
  expect(url.hostname).toBe('127.0.0.1')
  const health = await request.get(`${API_BASE}/health`)
  expect(health.ok()).toBeTruthy()
  expect(health.headers()['x-actflow-test-schema']).toMatch(/^actflow_test_[a-f0-9]{32}$/)
  expect(health.headers()['x-actflow-external-models']).toBe('disabled')
  // This is a real-API test, not an API mock. Block accidental calls to another backend.
  await page.route('**/api/v1/**', async (route) => {
    if (!route.request().url().startsWith(`${API_BASE}/`)) {
      await route.abort('blockedbyclient')
      throw new Error('Browser attempted an API outside the controlled server.')
    }
    await route.continue()
  })
}

async function confirmDelete(page: Page, memoryId: string) {
  await page.getByRole('button', { name: 'Delete memory', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Permanently delete memory' })).toBeDisabled()
  await page.getByRole('checkbox', { name: /deletes this memory and all its versions/ }).check()
  const completed = page.waitForResponse((response) => response.request().method() === 'DELETE' && new URL(response.url()).pathname.endsWith(`/memories/${memoryId}`))
  await page.getByRole('button', { name: 'Permanently delete memory' }).click()
  expect((await completed).status()).toBe(204)
  await expect(page.getByText(/Memory and all its versions permanently deleted/)).toBeVisible()
}

test.describe('memory with real controlled API and PostgreSQL', () => {
  test.skip(!LIVE_ENABLED, 'Requires explicit E2E_CONTROLLED_API=1 and the owned-schema test runner.')

  for (const viewport of [{ name: 'desktop', width: 1280, height: 900 }, { name: 'mobile', width: 390, height: 844 }]) {
    test(`confirmed lifecycle and isolation (${viewport.name})`, async ({ page, request }) => {
      await page.setViewportSize(viewport)
      await guardControlledServer(page, request)
      const run = `${viewport.name}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`
      const owner = await register(request, `memory-owner-${run}@e2e-actflow.dev`)
      const member = await register(request, `memory-member-${run}@e2e-actflow.dev`)
      const org = await controlledApi<{ id: string; name: string }>(request, owner.token, 'POST', '/organizations', {
        name: `Memory ${run}`, slug: `memory-${run}`,
      })
      const workspace = await controlledApi<{ id: string }>(request, owner.token, 'POST', `/organizations/${org.id}/workspaces`, {
        workspace_type: 'general', name: `Memory workspace ${run}`,
      })
      await controlledApi(request, owner.token, 'POST', `/organizations/${org.id}/members`, { user_id: member.id, role: 'member' })

      const consoleErrors: string[] = []
      page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()) })
      page.on('pageerror', (error) => consoleErrors.push(String(error)))
      await page.goto('/login')
      await page.getByLabel('Email', { exact: true }).fill(owner.email)
      await page.getByLabel('Password', { exact: true }).fill('BrowserMemory!2026')
      await page.getByRole('button', { name: 'Sign In', exact: true }).click()
      await expect(page).toHaveURL(/\/daily/)
      await page.goto('/organizations')
      const organizationButton = page.getByRole('button', { name: `Select organization ${org.name}` })
      if (await organizationButton.isEnabled()) await organizationButton.click()
      await expect(organizationButton).toBeDisabled()
      await page.goto('/memory')
      await page.getByRole('combobox', { name: 'Memory workspace' }).selectOption(workspace.id)
      await expect(page.getByText(/No memories match these filters/)).toBeVisible()

      const writes: string[] = []
      page.on('request', (outgoing) => {
        const url = new URL(outgoing.url())
        if (url.pathname.includes('/memories') && !url.pathname.endsWith('/search') && ['POST', 'PATCH', 'DELETE'].includes(outgoing.method())) writes.push(`${outgoing.method()} ${url.pathname}`)
      })
      await page.getByRole('button', { name: 'Create memory', exact: true }).click()
      await expect(page.getByRole('combobox', { name: 'Visibility', exact: true })).toHaveValue('private')
      await page.getByRole('textbox', { name: 'Content', exact: true }).fill('Our launch customers are agencies.')
      await page.getByRole('textbox', { name: 'Summary (optional)', exact: true }).fill(`Launch target ${run}`)
      await page.getByRole('textbox', { name: 'Topic key (optional, immutable)', exact: true }).fill('business.launch-target')
      await page.getByRole('button', { name: 'Review memory', exact: true }).click()
      expect(writes).toHaveLength(0)
      const privateResponse = page.waitForResponse((response) => response.url().endsWith('/memories') && response.request().method() === 'POST')
      await page.getByRole('button', { name: 'Confirm and save memory' }).click()
      const privateMemory = await (await privateResponse).json() as MemoryRecord
      await expect(page.getByText('Memory saved after your explicit confirmation.')).toBeVisible()
      expect(privateMemory.scope).toBe('private')
      expect(privateMemory.owner_user_id).toBe(owner.id)
      const privateForMember = await request.get(`${API_BASE}/memories/${privateMemory.id}?workspace_id=${workspace.id}`, { headers: { Authorization: `Bearer ${member.token}` } })
      expect(privateForMember.status()).toBe(404)

      await page.reload()
      await page.getByRole('button', { name: `Inspect memory Launch target ${run}` }).click()
      await page.getByRole('button', { name: 'Correct memory', exact: true }).click()
      await page.getByRole('textbox', { name: 'Content', exact: true }).fill('Our launch customers are B2B teams.')
      await page.getByRole('textbox', { name: 'Reason for change' }).fill('Founder confirmed the corrected segment')
      await page.getByRole('button', { name: 'Review memory', exact: true }).click()
      await page.getByRole('button', { name: 'Confirm correction' }).click()
      await expect(page.getByText('Memory corrected. Version history preserved.')).toBeVisible()
      await page.getByText('Version history (2)', { exact: true }).click()
      await expect(page.getByRole('list', { name: 'Memory version history' })).toContainText('Our launch customers are agencies.')
      const stale = await request.patch(`${API_BASE}/memories/${privateMemory.id}?workspace_id=${workspace.id}`, {
        headers: { Authorization: `Bearer ${owner.token}` }, data: { expected_version: 1, status: 'excluded' },
      })
      expect(stale.status()).toBe(409)
      await page.getByRole('button', { name: 'Exclude from retrieval' }).click()
      await expect(page.getByText(/Memory excluded from retrieval/)).toBeVisible()
      const excluded = await controlledApi<{ items: unknown[] }>(request, owner.token, 'POST', '/memories/search', { workspace_id: workspace.id, query: 'B2B' })
      expect(excluded.items).toEqual([])
      await page.getByRole('button', { name: 'Restore to active' }).click()
      await expect(page.getByText(/Memory restored to active/)).toBeVisible()
      await page.getByRole('searchbox', { name: 'Search text' }).fill('B2B')
      await page.getByRole('button', { name: 'Search memories', exact: true }).click()
      await expect(page.getByText('1 lexical matches, at most 20.')).toBeVisible()

      await page.getByRole('button', { name: 'Create memory', exact: true }).click()
      await page.getByRole('combobox', { name: 'Category', exact: true }).selectOption('founder_profile')
      await page.getByRole('combobox', { name: 'Visibility', exact: true }).selectOption('organization')
      await page.getByRole('textbox', { name: 'Content', exact: true }).fill('We explicitly share a preference for concise email replies.')
      await page.getByRole('textbox', { name: 'Summary (optional)', exact: true }).fill(`Shared style ${run}`)
      await page.getByRole('checkbox', { name: /explicitly choose this shared audience/ }).check()
      await page.getByRole('button', { name: 'Review memory', exact: true }).click()
      await expect(page.getByRole('region', { name: 'Review memory' })).toContainText('Shared with all active members')
      const sharedResponse = page.waitForResponse((response) => response.url().endsWith('/memories') && response.request().method() === 'POST')
      await page.getByRole('button', { name: 'Confirm and save memory' }).click()
      const sharedMemory = await (await sharedResponse).json() as MemoryRecord
      await expect(page.getByText('Memory saved after your explicit confirmation.')).toBeVisible()
      const sharedForMember = await controlledApi<MemoryRecord>(request, member.token, 'GET', `/memories/${sharedMemory.id}?workspace_id=${workspace.id}`)
      expect(sharedForMember.can_edit).toBe(false)
      const unauthorized = await request.patch(`${API_BASE}/memories/${sharedMemory.id}?workspace_id=${workspace.id}`, { headers: { Authorization: `Bearer ${member.token}` }, data: { expected_version: 1, status: 'excluded' } })
      expect(unauthorized.status()).toBe(403)
      await confirmDelete(page, sharedMemory.id)
      await page.getByRole('button', { name: `Inspect memory Launch target ${run}` }).click()
      await page.getByRole('button', { name: 'Supersede memory', exact: true }).click()
      await page.getByRole('textbox', { name: 'Content', exact: true }).fill('Our focus is enterprise teams.')
      await page.getByRole('textbox', { name: 'Summary (optional)', exact: true }).fill(`Enterprise target ${run}`)
      await page.getByRole('textbox', { name: 'Reason for change' }).fill('Explicitly confirmed strategy change')
      await page.getByRole('button', { name: 'Review memory', exact: true }).click()
      const replacementResponse = page.waitForResponse((response) => response.url().includes('/supersede?') && response.request().method() === 'POST')
      await page.getByRole('button', { name: 'Confirm supersession' }).click()
      const replacement = await (await replacementResponse).json() as MemoryRecord
      await expect(page.getByText(/Memory superseded\. The replacement is selected/)).toBeVisible()
      expect(replacement.supersedes_id).toBe(privateMemory.id)
      await page.getByRole('button', { name: 'Back to listing' }).click()
      await page.getByRole('button', { name: `Inspect memory Enterprise target ${run}` }).click()
      await confirmDelete(page, replacement.id)
      const gone = await request.get(`${API_BASE}/memories/${replacement.id}?workspace_id=${workspace.id}`, { headers: { Authorization: `Bearer ${owner.token}` } })
      expect(gone.status()).toBe(404)
      await page.getByRole('button', { name: `Inspect memory Launch target ${run}` }).click()
      await expect(page.getByText('Version history (5)', { exact: true })).toBeVisible()
      await confirmDelete(page, privateMemory.id)
      const listing = await controlledApi<{ total: number }>(request, owner.token, 'GET', `/memories?workspace_id=${workspace.id}`)
      expect(listing.total).toBe(0)
      const storage = await page.evaluate(() => Object.values(localStorage).join(' '))
      expect(storage).not.toContain('Our launch customers')
      expect(storage).not.toContain('concise email replies')
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
      expect(consoleErrors).toEqual([])
    })
  }
})
