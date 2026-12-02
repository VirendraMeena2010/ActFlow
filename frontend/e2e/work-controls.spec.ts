import { expect, test, type Page, type Route } from '@playwright/test'

import type { Commitment, CommitmentCreateInput, Task, TaskCreateInput, WorkKind, WorkRecord } from '../src/types/work'

// Every API request is intercepted; only a frontend server is needed for this journey.
async function mockWorkApi(page: Page) {
  const tasks = new Map<string, Task>()
  const commitments = new Map<string, Commitment>()
  const archivedTasks = new Set<string>()
  const archivedCommitments = new Set<string>()
  const operations: { method: string; path: string; payload: Record<string, unknown> }[] = []
  const unhandled: string[] = []
  const sourceText = 'Maybe we could send something to someone tomorrow.'
  const userId = 'work-user'
  const workspaceId = 'work-workspace'

  async function reply(route: Route, body: unknown, status = 200) {
    await route.fulfill({ status, contentType: 'application/json', body: status === 204 ? undefined : JSON.stringify(body), headers: { 'Access-Control-Allow-Origin': '*' } })
  }
  function isTask(record: WorkRecord): record is Task { return 'assigned_to' in record }
  function createRecord(kind: WorkKind, payload: TaskCreateInput | CommitmentCreateInput): WorkRecord {
    const now = new Date().toISOString()
    const common = {
      organization_id: 'work-org', workspace_id: workspaceId, created_by: userId, title: payload.title, description: payload.description ?? null,
      status: 'pending' as const, priority: payload.priority ?? 'medium' as const, due_at: payload.due_at ?? null,
      source_type: payload.source_message_id ? 'conversation' as const : 'user_input' as const, source_reference: payload.source_message_id ?? userId,
      created_at: now, updated_at: now, version_number: 1, can_edit: true, can_change_status: true, is_overdue: false,
    }
    if (kind === 'task') {
      const task = payload as TaskCreateInput
      return { ...common, id: `work-task-${tasks.size + 1}`, assigned_to: task.assigned_to ?? null, scheduled_at: task.scheduled_at ?? null, completed_at: null, commitment_id: null }
    }
    const commitment = payload as CommitmentCreateInput
    return { ...common, id: `work-commitment-${commitments.size + 1}`, owner_id: commitment.owner_id ?? userId, committed_to: commitment.committed_to ?? null, fulfilled_at: null }
  }
  function pageResult(items: WorkRecord[], url: URL) {
    const limit = Number(url.searchParams.get('limit') ?? 50)
    const offset = Number(url.searchParams.get('offset') ?? 0)
    return { items: items.slice(offset, offset + limit), total: items.length, limit, offset }
  }

  await page.addInitScript(() => {
    localStorage.setItem('actflow_token', 'controlled-work-token')
    localStorage.setItem('actflow_selection_v1', JSON.stringify({ organizationId: 'work-org', workspaceId: 'work-workspace' }))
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
    expect(request.headers().authorization).toBe('Bearer controlled-work-token')
    if (path === '/auth/me') return reply(route, { id: userId, email: 'work@example.test', display_name: 'Work User' })
    if (path === '/organizations') return reply(route, [{ id: 'work-org', name: 'Controlled work organization', slug: 'work-e2e', status: 'active', timezone: 'UTC' }])
    if (path === '/organizations/work-org/access') return reply(route, { organization_id: 'work-org', role: 'member', environment: 'employee', workspace_id: workspaceId, can_create_workspaces: false })
    if (path === '/organizations/work-org/workspaces/work-workspace/members') return reply(route, [
      { id: 'workspace-member-self', organization_id: 'work-org', workspace_id: workspaceId, user_id: userId, status: 'active', role: 'member', assigned_at: '2026-11-07T10:00:00Z', assigned_by: 'separate-admin' },
      { id: 'workspace-member-peer', organization_id: 'work-org', workspace_id: workspaceId, user_id: 'work-peer', status: 'active', role: 'member', assigned_at: '2026-11-07T10:00:00Z', assigned_by: 'separate-admin' },
    ])
    if (path === '/organizations/work-org/workspaces') return reply(route, [{ id: workspaceId, organization_id: 'work-org', workspace_type: 'general', name: 'Controlled workspace', status: 'active', timezone: 'UTC', created_by: userId }])
    if (path === '/conversations' && method === 'GET') {
      expect(Object.fromEntries(url.searchParams)).toEqual({ workspace_id: workspaceId, conversation_type: 'general' })
      return reply(route, [{ id: 'work-conversation', organization_id: 'work-org', workspace_id: workspaceId, daily_workspace_id: null, created_by: userId, title: 'Planning', conversation_type: 'general', origin: 'user', status: 'active', created_at: '2026-11-07T10:00:00Z', updated_at: '2026-11-07T10:00:00Z' }])
    }
    if (path === '/conversations/work-conversation/messages' && method === 'GET') return reply(route, [
      { id: 'work-message', conversation_id: 'work-conversation', organization_id: 'work-org', sender_type: 'user', sender_id: userId, message_type: 'text', content: sourceText, sequence_number: 1, status: 'completed', created_at: '2026-11-07T10:00:00Z' },
      { id: 'assistant-message', conversation_id: 'work-conversation', organization_id: 'work-org', sender_type: 'assistant', sender_id: null, message_type: 'text', content: 'An assistant suggestion is not an approved task or promise.', sequence_number: 2, status: 'completed', created_at: '2026-11-07T10:00:00Z' },
    ])
    if ((path === '/tasks' || path === '/commitments') && method === 'POST') {
      const kind = path === '/tasks' ? 'task' : 'commitment'
      const payload = request.postDataJSON() as Record<string, unknown>
      operations.push({ method, path, payload })
      const allowed = ['workspace_id', 'title', 'description', 'priority', 'due_at', 'source_message_id', ...(kind === 'task' ? ['assigned_to', 'scheduled_at'] : ['owner_id', 'committed_to'])]
      if (Object.keys(payload).some((key) => !allowed.includes(key))) return reply(route, { detail: 'Extra create fields are forbidden' }, 422)
      if (payload.workspace_id !== workspaceId) return reply(route, { detail: 'Workspace not found' }, 404)
      const record = createRecord(kind, payload as unknown as TaskCreateInput | CommitmentCreateInput)
      if (isTask(record)) tasks.set(record.id, record)
      else commitments.set(record.id, record)
      return reply(route, record, 201)
    }
    if ((path === '/tasks' || path === '/commitments') && method === 'GET') {
      if (url.searchParams.get('workspace_id') !== workspaceId) return reply(route, { detail: 'Workspace not found' }, 404)
      const items = (path === '/tasks' ? [...tasks.values()].filter((task) => !archivedTasks.has(task.id)) : [...commitments.values()].filter((commitment) => !archivedCommitments.has(commitment.id)))
        .filter((record) => (!url.searchParams.get('status') || record.status === url.searchParams.get('status')) && (!url.searchParams.get('priority') || record.priority === url.searchParams.get('priority')))
      return reply(route, pageResult(items, url))
    }
    const nested = /^\/commitments\/([^/]+)\/tasks(?:\/([^/]+))?$/.exec(path)
    if (nested) {
      const commitment = commitments.get(nested[1])
      if (!commitment || archivedCommitments.has(commitment.id) || url.searchParams.get('workspace_id') !== workspaceId) return reply(route, { detail: 'Commitment not found' }, 404)
      if (method === 'GET') return reply(route, pageResult([...tasks.values()].filter((task) => task.commitment_id === commitment.id && !archivedTasks.has(task.id)), url))
      const payload = method === 'DELETE' ? { expected_version: Number(url.searchParams.get('expected_version')), expected_task_version: Number(url.searchParams.get('expected_task_version')) } : request.postDataJSON() as Record<string, unknown>
      operations.push({ method, path, payload })
      const task = tasks.get(nested[2] ?? String(payload.task_id))
      if (!task || archivedTasks.has(task.id)) return reply(route, { detail: 'Task not found' }, 404)
      if (payload.expected_version !== commitment.version_number || payload.expected_task_version !== task.version_number) return reply(route, { detail: 'Stale relationship versions' }, 409)
      if (method === 'POST' && task.commitment_id) return reply(route, { detail: 'Explicitly unlink the task first' }, 409)
      if (method === 'DELETE' && task.commitment_id !== commitment.id) return reply(route, { detail: 'Relationship not found' }, 404)
      task.commitment_id = method === 'POST' ? commitment.id : null
      task.version_number += 1
      commitment.version_number += 1
      return reply(route, method === 'POST' ? task : null, method === 'POST' ? 200 : 204)
    }
    const match = /^\/(tasks|commitments)\/([^/]+)$/.exec(path)
    if (match) {
      const taskKind = match[1] === 'tasks'
      const record = taskKind ? tasks.get(match[2]) : commitments.get(match[2])
      const archived = taskKind ? archivedTasks : archivedCommitments
      if (!record || archived.has(record.id) || url.searchParams.get('workspace_id') !== workspaceId) return reply(route, { detail: 'Work record not found' }, 404)
      if (method === 'GET') return reply(route, record)
      const payload = method === 'DELETE' ? { expected_version: Number(url.searchParams.get('expected_version')) } : request.postDataJSON() as Record<string, unknown>
      operations.push({ method, path, payload })
      if (payload.expected_version !== record.version_number) return reply(route, { detail: 'Stale work record version' }, 409)
      if (method === 'DELETE') {
        archived.add(record.id)
        if (isTask(record) && record.commitment_id) {
          const commitment = commitments.get(record.commitment_id)!
          commitment.version_number += 1
          record.commitment_id = null
        } else if (!isTask(record)) {
          for (const task of tasks.values()) if (task.commitment_id === record.id) { task.commitment_id = null; task.version_number += 1 }
        }
        record.version_number += 1
        return reply(route, null, 204)
      }
      if (method === 'PATCH') {
        const allowed = ['expected_version', 'title', 'description', 'priority', 'due_at', 'status', ...(isTask(record) ? ['assigned_to', 'scheduled_at'] : ['owner_id', 'committed_to'])]
        if (Object.keys(payload).some((key) => !allowed.includes(key))) return reply(route, { detail: 'Extra update fields are forbidden' }, 422)
        if (payload.status && payload.status !== record.status && ['completed', 'fulfilled', 'cancelled'].includes(record.status)) return reply(route, { detail: 'Terminal records cannot reopen' }, 409)
        const now = new Date().toISOString()
        if (payload.status && payload.status !== record.status) {
          if (isTask(record)) record.completed_at = payload.status === 'completed' ? now : null
          else record.fulfilled_at = payload.status === 'fulfilled' ? now : null
        }
        const changes = Object.fromEntries(Object.entries(payload).filter(([key]) => key !== 'expected_version'))
        Object.assign(record, changes)
        record.version_number += 1
        record.updated_at = now
        record.is_overdue = !!record.due_at && new Date(record.due_at).getTime() < Date.now() && !['completed', 'fulfilled', 'cancelled'].includes(record.status)
        return reply(route, record)
      }
    }
    unhandled.push(`${method} ${path}`)
    return reply(route, { detail: 'Unhandled controlled work API request' }, 404)
  })
  return { tasks, commitments, archivedTasks, archivedCommitments, operations, unhandled, sourceText }
}

async function confirmHttp(page: Page, button: string, method: string, path: string, status: number) {
  const response = page.waitForResponse((response) => new URL(response.url()).pathname.endsWith(`/api/v1${path}`) && response.request().method() === method)
  await page.getByRole('button', { name: button, exact: true }).click()
  expect((await response).status()).toBe(status)
}

for (const viewport of [{ name: 'desktop', width: 1280, height: 900 }, { name: 'mobile', width: 390, height: 844 }]) {
  test(`manual tasks and commitments (${viewport.name}, mocked API only)`, async ({ page }) => {
    await page.setViewportSize(viewport)
    const consoleErrors: string[] = []
    page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()) })
    page.on('pageerror', (error) => consoleErrors.push(String(error)))
    const mock = await mockWorkApi(page)
    await page.goto('/assistant')
    await expect(page.getByRole('button', { name: 'Create task', exact: true })).toHaveCount(1)
    await expect(page.getByRole('button', { name: 'Create commitment', exact: true })).toHaveCount(1)
    await expect(page.getByRole('button', { name: 'Remember', exact: true })).toHaveCount(1)
    expect(mock.operations).toHaveLength(0)
    await page.getByRole('button', { name: 'Create task', exact: true }).click()
    await expect(page.getByRole('textbox', { name: 'Title', exact: true })).toHaveValue('')
    await expect(page.getByRole('textbox', { name: 'Description (optional)', exact: true })).toHaveValue(mock.sourceText)
    await expect(page.getByLabel('Due date (optional, browser timezone)', { exact: true })).toHaveValue('')
    await page.getByRole('region', { name: 'Create task', exact: true }).getByRole('button', { name: 'Cancel', exact: true }).click()
    expect(mock.operations).toHaveLength(0)
    await page.getByRole('button', { name: 'Create commitment', exact: true }).click()
    await expect(page.getByRole('combobox', { name: 'Responsible owner', exact: true })).toHaveValue('work-user')
    await expect(page.getByRole('textbox', { name: 'Committed to (optional)', exact: true })).toHaveValue('')
    await page.getByRole('textbox', { name: 'Title', exact: true }).fill('Deliver proposal')
    await page.getByRole('textbox', { name: 'Committed to (optional)', exact: true }).fill('Client')
    await page.getByRole('button', { name: 'Review commitment', exact: true }).click()
    expect(mock.operations).toHaveLength(0)
    await confirmHttp(page, 'Confirm and create commitment', 'POST', '/commitments', 201)
    await expect(page.getByText(/Commitment created pending after your review/)).toBeVisible()
    expect(mock.operations[0].payload).toMatchObject({ owner_id: 'work-user', due_at: null, source_message_id: 'work-message' })

    await page.getByRole('link', { name: 'Work', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Tasks and commitments' })).toBeVisible()
    await expect(page.getByRole('link', { name: 'Memory', exact: true })).toHaveAttribute('href', '/memory')
    await page.getByRole('button', { name: 'Create task', exact: true }).click()
    await expect(page.getByRole('combobox', { name: 'Priority', exact: true })).toHaveValue('medium')
    await expect(page.getByRole('combobox', { name: 'Assigned to', exact: true })).toHaveValue('')
    await page.getByRole('textbox', { name: 'Title', exact: true }).fill('Prepare proposal')
    await page.getByRole('textbox', { name: 'Description (optional)', exact: true }).fill('Prepare the proposal draft.')
    await page.getByRole('combobox', { name: 'Assigned to', exact: true }).selectOption('work-peer')
    await page.getByRole('button', { name: 'Review task', exact: true }).click()
    expect(mock.operations).toHaveLength(1)
    await confirmHttp(page, 'Confirm and create task', 'POST', '/tasks', 201)
    await expect(page.getByText(/Task created pending after your explicit confirmation/)).toBeVisible()
    expect(mock.operations[1].payload).toMatchObject({ priority: 'medium', assigned_to: 'work-peer', due_at: null, scheduled_at: null })
    expect(mock.operations[1].payload).not.toHaveProperty('status')

    await page.getByRole('button', { name: 'Inspect commitment Deliver proposal' }).click()
    await page.getByRole('combobox', { name: 'Task to link', exact: true }).selectOption('work-task-1')
    await page.getByRole('button', { name: 'Review task link', exact: true }).click()
    expect(mock.operations).toHaveLength(2)
    await confirmHttp(page, 'Confirm task link', 'POST', '/commitments/work-commitment-1/tasks', 200)
    await expect(page.getByText('Task linked explicitly. Both records were refreshed; neither lifecycle changed.')).toBeVisible()
    expect(mock.operations[2].payload).toEqual({ task_id: 'work-task-1', expected_version: 1, expected_task_version: 1 })
    await page.getByRole('button', { name: 'Unlink task Prepare proposal' }).click()
    await expect(page.getByText('Task linked explicitly. Both records were refreshed; neither lifecycle changed.')).toHaveCount(0)
    await page.getByRole('button', { name: 'Cancel link change' }).click()
    expect(mock.operations).toHaveLength(3)
    await page.getByRole('button', { name: 'Unlink task Prepare proposal' }).click()
    await confirmHttp(page, 'Confirm task unlink', 'DELETE', '/commitments/work-commitment-1/tasks/work-task-1', 204)
    await expect(page.getByText('Task unlinked explicitly. Both records were refreshed; neither lifecycle changed.')).toBeVisible()
    expect(mock.operations[3].payload).toEqual({ expected_version: 2, expected_task_version: 2 })
    await page.getByRole('combobox', { name: 'Task to link', exact: true }).selectOption('work-task-1')
    await page.getByRole('button', { name: 'Review task link', exact: true }).click()
    await confirmHttp(page, 'Confirm task link', 'POST', '/commitments/work-commitment-1/tasks', 200)
    await expect(page.getByText('Task linked explicitly. Both records were refreshed; neither lifecycle changed.')).toBeVisible()
    expect(mock.operations[4].payload).toMatchObject({ expected_version: 3, expected_task_version: 3 })

    await page.getByRole('button', { name: 'Inspect linked task Prepare proposal' }).click()
    await page.getByRole('button', { name: 'Update task', exact: true }).click()
    await page.getByRole('textbox', { name: 'Title', exact: true }).fill('Prepare final proposal')
    await page.getByRole('combobox', { name: 'Priority', exact: true }).selectOption('high')
    await page.getByRole('button', { name: 'Review task', exact: true }).click()
    await confirmHttp(page, 'Confirm task update', 'PATCH', '/tasks/work-task-1', 200)
    await expect(page.getByText(/Task updated after your review/)).toBeVisible()
    expect(mock.operations[5].payload).toEqual({ expected_version: 4, title: 'Prepare final proposal', priority: 'high' })
    await page.getByRole('combobox', { name: 'Next task status', exact: true }).selectOption('completed')
    await page.getByRole('button', { name: 'Review task status change', exact: true }).click()
    await confirmHttp(page, 'Confirm task completion', 'PATCH', '/tasks/work-task-1', 200)
    await expect(page.getByText("Task marked completed. Any linked commitment's status is unchanged.")).toBeVisible()
    expect(mock.commitments.get('work-commitment-1')?.status).toBe('pending')
    await expect(page.getByRole('combobox', { name: 'Next task status', exact: true })).toHaveCount(0)
    await page.getByRole('button', { name: 'Inspect commitment Deliver proposal' }).click()
    await page.getByRole('combobox', { name: 'Next commitment status', exact: true }).selectOption('fulfilled')
    await page.getByRole('button', { name: 'Review commitment status change', exact: true }).click()
    await confirmHttp(page, 'Confirm commitment fulfillment', 'PATCH', '/commitments/work-commitment-1', 200)
    await expect(page.getByText('Commitment marked fulfilled by your explicit action. Related task states are unchanged.')).toBeVisible()
    expect(mock.operations[7].payload).toEqual({ expected_version: 4, status: 'fulfilled' })
    expect(mock.tasks.get('work-task-1')?.status).toBe('completed')
    await expect(page.getByRole('combobox', { name: 'Next commitment status', exact: true })).toHaveCount(0)

    await page.getByRole('button', { name: 'Archive commitment', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Confirm commitment archive', exact: true })).toBeDisabled()
    await page.getByRole('button', { name: 'Cancel archive', exact: true }).click()
    expect(mock.operations).toHaveLength(8)
    await page.getByRole('button', { name: 'Archive commitment', exact: true }).click()
    await page.getByRole('checkbox', { name: /archives only this commitment/ }).check()
    await confirmHttp(page, 'Confirm commitment archive', 'DELETE', '/commitments/work-commitment-1', 204)
    await expect(page.getByText(/Commitment archived\. Related records remain intact/)).toBeVisible()
    expect(mock.operations[8].payload).toEqual({ expected_version: 5 })
    expect(mock.archivedCommitments.has('work-commitment-1')).toBe(true)
    expect(mock.tasks.get('work-task-1')?.commitment_id).toBeNull()
    expect(mock.tasks.get('work-task-1')?.status).toBe('completed')
    await page.getByRole('button', { name: 'Inspect task Prepare final proposal' }).click()
    await page.getByRole('button', { name: 'Archive task', exact: true }).click()
    await page.getByRole('checkbox', { name: /archives only this task/ }).check()
    await confirmHttp(page, 'Confirm task archive', 'DELETE', '/tasks/work-task-1', 204)
    await expect(page.getByText(/Task archived\. Related records remain intact/)).toBeVisible()
    expect(mock.operations[9].payload).toEqual({ expected_version: 7 })
    await expect(page.getByText(/No tasks match these filters/)).toBeVisible()
    await expect(page.getByText(/No commitments match these filters/)).toBeVisible()
    const storage = await page.evaluate(() => Object.values(localStorage).join(' '))
    expect(storage).not.toContain(mock.sourceText)
    expect(storage).not.toContain('Prepare final proposal')
    expect(storage).not.toContain('Deliver proposal')
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    expect(mock.unhandled).toEqual([])
    expect(consoleErrors).toEqual([])
  })
}
