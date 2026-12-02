import { expect, test, type Page, type Route } from '@playwright/test'

import type { MemoryCreateInput, MemoryDetail, MemorySearchInput, MemorySupersedeInput, MemoryUpdateInput } from '../src/types/memory'

// All API traffic is intercepted. This journey needs only the frontend, not a DB or model provider.
async function mockMemoryApi(page: Page) {
  const records = new Map<string, MemoryDetail>()
  const operations: { method: string; path: string; payload: unknown }[] = []
  const unhandled: string[] = []
  let nextId = 1

  async function reply(route: Route, body: unknown, status = 200) {
    await route.fulfill({ status, contentType: 'application/json', body: status === 204 ? undefined : JSON.stringify(body), headers: { 'Access-Control-Allow-Origin': '*' } })
  }

  function createRecord(payload: MemoryCreateInput, supersedesId: string | null = null): MemoryDetail {
    const now = new Date().toISOString()
    const scope = payload.scope ?? 'private'
    return {
      id: `memory-${nextId++}`, organization_id: 'org-memory', workspace_id: scope === 'workspace' ? payload.workspace_id ?? null : null,
      owner_user_id: scope === 'private' ? 'user-memory' : null, created_by: 'user-memory', scope, memory_type: payload.memory_type,
      content: payload.content, summary: payload.summary ?? null, fact_key: payload.fact_key ?? null,
      source_type: payload.source_message_id ? 'conversation' : 'user_input', source_reference: payload.source_message_id ?? null,
      status: 'active', valid_until: payload.valid_until ?? null, created_at: now, updated_at: now, version_number: 1,
      supersedes_id: supersedesId, can_edit: true, is_current: true, versions_total: 1,
      versions: [{ version_number: 1, content_snapshot: payload.content, change_type: 'created', change_reason: null, changed_by: 'user-memory', created_at: now }],
    }
  }

  await page.addInitScript(() => {
    localStorage.setItem('actflow_token', 'controlled-memory-token')
    localStorage.setItem('actflow_selection_v1', JSON.stringify({ organizationId: 'org-memory', workspaceId: 'workspace-memory' }))
  })
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname.replace('/api/v1', '')
    const method = request.method()
    if (method === 'OPTIONS') {
      await route.fulfill({ status: 204, headers: { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Authorization,Content-Type', 'Access-Control-Allow-Methods': 'GET,POST,PATCH,DELETE,OPTIONS' } })
      return
    }
    expect(request.headers().authorization).toBe('Bearer controlled-memory-token')
    if (path === '/auth/me') return reply(route, { id: 'user-memory', email: 'memory@example.test', display_name: 'Memory User' })
    if (path === '/organizations') return reply(route, [{ id: 'org-memory', name: 'Controlled organization', slug: 'memory-e2e', status: 'active', timezone: 'UTC' }])
    if (path === '/organizations/org-memory/access') return reply(route, { organization_id: 'org-memory', role: 'member', environment: 'employee', workspace_id: 'workspace-memory', can_create_workspaces: false })
    if (path === '/organizations/org-memory/workspaces/workspace-memory/members') return reply(route, [{ id: 'workspace-member', organization_id: 'org-memory', workspace_id: 'workspace-memory', user_id: 'user-memory', role: 'member', status: 'active', assigned_at: '2026-11-07T10:00:00Z', assigned_by: 'separate-admin' }])
    if (path === '/organizations/org-memory/workspaces') return reply(route, [{ id: 'workspace-memory', organization_id: 'org-memory', workspace_type: 'general', name: 'Controlled workspace', status: 'active', timezone: 'UTC', created_by: 'user-memory' }])
    if (path === '/memories' && method === 'GET') {
      const items = [...records.values()].filter((memory) =>
        (!url.searchParams.get('status') || memory.status === url.searchParams.get('status')) &&
        (!url.searchParams.get('scope') || memory.scope === url.searchParams.get('scope')) &&
        (!url.searchParams.get('memory_type') || memory.memory_type === url.searchParams.get('memory_type')))
      const limit = Number(url.searchParams.get('limit') ?? 50)
      const offset = Number(url.searchParams.get('offset') ?? 0)
      return reply(route, { items: items.slice(offset, offset + limit), total: items.length, limit, offset })
    }
    if (path === '/memories' && method === 'POST') {
      const payload = request.postDataJSON() as MemoryCreateInput
      expect(['private', 'organization']).toContain(payload.scope)
      expect(payload.workspace_id).toBe('workspace-memory')
      operations.push({ method, path, payload })
      const memory = createRecord(payload)
      records.set(memory.id, memory)
      return reply(route, memory, 201)
    }
    if (path === '/memories/search' && method === 'POST') {
      const payload = request.postDataJSON() as MemorySearchInput
      const items = [...records.values()].filter((memory) => memory.is_current && memory.content.toLowerCase().includes(payload.query.toLowerCase()) && (!payload.memory_type || memory.memory_type === payload.memory_type) && (!payload.scope || memory.scope === payload.scope))
      return reply(route, { items: items.slice(0, payload.limit ?? 20).map((memory) => ({ memory, score: 1 })), method: 'lexical' })
    }
    const match = /^\/memories\/([^/]+)(\/supersede)?$/.exec(path)
    if (match) {
      const memory = records.get(match[1])
      if (!memory) return reply(route, { detail: 'Memory not found' }, 404)
      if (method === 'GET') return reply(route, memory)
      const payload = method === 'DELETE' ? { expected_version: Number(url.searchParams.get('expected_version')) } : request.postDataJSON() as MemoryUpdateInput | MemorySupersedeInput
      operations.push({ method, path, payload })
      if (payload.expected_version !== memory.version_number) return reply(route, { detail: 'Stale memory version' }, 409)
      if (method === 'DELETE') {
        records.delete(memory.id)
        return reply(route, null, 204)
      }
      const now = new Date().toISOString()
      if (match[2] && method === 'POST') {
        const replacementInput = payload as MemorySupersedeInput
        const replacement = createRecord({ workspace_id: 'workspace-memory', scope: memory.scope, memory_type: memory.memory_type, fact_key: memory.fact_key, content: replacementInput.content, summary: replacementInput.summary, valid_until: replacementInput.valid_until }, memory.id)
        memory.status = 'superseded'
        memory.is_current = false
        memory.version_number += 1
        memory.versions.push({ version_number: memory.version_number, content_snapshot: memory.content, change_type: 'superseded', change_reason: replacementInput.change_reason, changed_by: 'user-memory', created_at: now })
        memory.versions_total = memory.versions.length
        records.set(replacement.id, replacement)
        return reply(route, replacement, 201)
      }
      if (method === 'PATCH') {
        const update = payload as MemoryUpdateInput
        if (update.content !== undefined) memory.content = update.content
        if (update.summary !== undefined) memory.summary = update.summary
        if (update.status !== undefined) memory.status = update.status
        if (update.valid_until !== undefined) memory.valid_until = update.valid_until
        memory.version_number += 1
        memory.updated_at = now
        memory.is_current = memory.status === 'active' && (!memory.valid_until || new Date(memory.valid_until).getTime() > Date.now())
        memory.versions.push({ version_number: memory.version_number, content_snapshot: memory.content, change_type: update.status ?? 'corrected', change_reason: update.change_reason ?? null, changed_by: 'user-memory', created_at: now })
        memory.versions_total = memory.versions.length
        return reply(route, memory)
      }
    }
    unhandled.push(`${method} ${path}`)
    return reply(route, { detail: 'Unhandled controlled memory API request' }, 404)
  })
  return { operations, unhandled }
}

for (const viewport of [{ name: 'desktop', width: 1280, height: 900 }, { name: 'mobile', width: 390, height: 844 }]) {
  test(`explicit memory controls (${viewport.name}, mocked API only)`, async ({ page }) => {
    await page.setViewportSize(viewport)
    const consoleErrors: string[] = []
    page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()) })
    page.on('pageerror', (error) => consoleErrors.push(String(error)))
    const { operations, unhandled } = await mockMemoryApi(page)
    await page.goto('/memory')
    await expect(page.getByRole('heading', { name: 'Memory', exact: true })).toBeVisible()
    await expect(page.getByText(/No memories match these filters/)).toBeVisible()
    expect(operations).toHaveLength(0)

    await page.getByRole('button', { name: 'Create memory', exact: true }).click()
    await expect(page.getByRole('combobox', { name: 'Visibility', exact: true })).toHaveValue('private')
    await page.getByRole('textbox', { name: 'Content', exact: true }).fill('Our launch customers are agencies.')
    await page.getByRole('textbox', { name: 'Summary (optional)', exact: true }).fill('Launch market')
    await page.getByRole('textbox', { name: 'Topic key (optional, immutable)', exact: true }).fill('business.launch-market')
    await page.getByRole('button', { name: 'Review memory', exact: true }).click()
    expect(operations).toHaveLength(0)
    await page.getByRole('button', { name: 'Confirm and save memory' }).click()
    await expect(page.getByText('Memory saved after your explicit confirmation.')).toBeVisible()
    expect(operations[0].payload).toMatchObject({ workspace_id: 'workspace-memory', scope: 'private', content: 'Our launch customers are agencies.' })

    await page.getByRole('button', { name: 'Correct memory', exact: true }).click()
    await page.getByRole('textbox', { name: 'Content', exact: true }).fill('Our launch customers are B2B teams.')
    await page.getByRole('textbox', { name: 'Reason for change' }).fill('Correct the customer segment')
    await page.getByRole('button', { name: 'Review memory', exact: true }).click()
    await page.getByRole('button', { name: 'Confirm correction' }).click()
    await expect(page.getByText('Memory corrected. Version history preserved.')).toBeVisible()
    expect(operations[1].payload).toMatchObject({ expected_version: 1, change_reason: 'Correct the customer segment' })
    await page.getByText('Version history (2)', { exact: true }).click()
    await expect(page.getByRole('list', { name: 'Memory version history' })).toContainText('Our launch customers are agencies.')

    await page.getByRole('button', { name: 'Exclude from retrieval' }).click()
    await expect(page.getByText('Memory excluded from retrieval. Its history is preserved.')).toBeVisible()
    await page.getByRole('button', { name: 'Restore to active' }).click()
    await expect(page.getByText(/Memory restored to active/)).toBeVisible()
    expect(operations[2].payload).toEqual({ expected_version: 2, status: 'excluded' })
    expect(operations[3].payload).toEqual({ expected_version: 3, status: 'active' })

    await page.getByRole('searchbox', { name: 'Search text' }).fill('B2B')
    await page.getByRole('button', { name: 'Search memories', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Lexical search results' })).toBeVisible()
    await expect(page.getByText('1 lexical matches, at most 20.')).toBeVisible()
    await expect(page.getByRole('combobox', { name: 'Filter status' })).toBeDisabled()

    await page.getByRole('button', { name: 'Create memory', exact: true }).click()
    await page.getByRole('combobox', { name: 'Category', exact: true }).selectOption('founder_profile')
    await page.getByRole('combobox', { name: 'Visibility', exact: true }).selectOption('organization')
    await page.getByRole('textbox', { name: 'Content', exact: true }).fill('I explicitly share my meeting preference with the organization.')
    await page.getByRole('textbox', { name: 'Summary (optional)', exact: true }).fill('Shared preference')
    await page.getByRole('checkbox', { name: /explicitly choose this shared audience/ }).check()
    await page.getByRole('button', { name: 'Review memory', exact: true }).click()
    await expect(page.getByRole('region', { name: 'Review memory' })).toContainText('Shared with active members')
    await page.getByRole('button', { name: 'Confirm and save memory' }).click()
    await expect(page.getByText('Memory saved after your explicit confirmation.')).toBeVisible()
    expect(operations[4].payload).toMatchObject({ scope: 'organization', memory_type: 'founder_profile' })
    await page.getByRole('button', { name: 'Delete memory', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Permanently delete memory' })).toBeDisabled()
    await page.getByRole('button', { name: 'Cancel deletion' }).click()
    expect(operations).toHaveLength(5)
    await page.getByRole('button', { name: 'Delete memory', exact: true }).click()
    await page.getByRole('checkbox', { name: /deletes this memory and all its versions/ }).check()
    await page.getByRole('button', { name: 'Permanently delete memory' }).click()
    await expect(page.getByText(/Memory and all its versions permanently deleted/)).toBeVisible()
    expect(operations[5]).toMatchObject({ method: 'DELETE', payload: { expected_version: 1 } })

    await page.getByRole('button', { name: 'Inspect memory Launch market' }).click()
    await page.getByRole('button', { name: 'Supersede memory', exact: true }).click()
    await page.getByRole('textbox', { name: 'Content', exact: true }).fill('Our focus is enterprise teams.')
    await page.getByRole('textbox', { name: 'Summary (optional)', exact: true }).fill('Enterprise market')
    await page.getByRole('textbox', { name: 'Reason for change' }).fill('Strategy changed')
    await page.getByRole('button', { name: 'Review memory', exact: true }).click()
    await page.getByRole('button', { name: 'Confirm supersession' }).click()
    await expect(page.getByText(/Memory superseded\. The replacement is selected/)).toBeVisible()
    expect(operations[6].payload).toMatchObject({ expected_version: 4, change_reason: 'Strategy changed' })
    await page.getByRole('button', { name: 'Back to listing' }).click()
    await expect(page.getByRole('button', { name: 'Inspect memory Launch market' }).locator('..')).toContainText('superseded / Not current')
    await page.getByRole('button', { name: 'Inspect memory Enterprise market' }).click()
    await page.getByRole('button', { name: 'Delete memory', exact: true }).click()
    await page.getByRole('checkbox', { name: /deletes this memory and all its versions/ }).check()
    await page.getByRole('button', { name: 'Permanently delete memory' }).click()
    await expect(page.getByText(/Memory and all its versions permanently deleted/)).toBeVisible()
    expect(operations[7]).toMatchObject({ method: 'DELETE', payload: { expected_version: 1 } })

    const storage = await page.evaluate(() => Object.values(localStorage).join(' '))
    expect(storage).not.toContain('Our launch customers')
    expect(storage).not.toContain('meeting preference')
    expect(storage).not.toContain('enterprise teams')
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    expect(unhandled).toEqual([])
    expect(consoleErrors).toEqual([])
  })
}
