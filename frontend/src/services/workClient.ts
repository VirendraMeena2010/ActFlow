import { apiRequest } from './api'
import type {
  Commitment,
  CommitmentCreateInput,
  CommitmentListOptions,
  CommitmentUpdateInput,
  Task,
  TaskCreateInput,
  TaskLinkInput,
  TaskListOptions,
  TaskUpdateInput,
  WorkPageResult,
  WorkPaging,
} from '../types/work'

function listParams(workspaceId: string, options: WorkPaging & Record<string, unknown>): URLSearchParams {
  const limit = Number.isFinite(options.limit) ? Math.max(1, Math.min(100, Math.floor(options.limit!))) : 50
  const offset = Number.isFinite(options.offset) ? Math.max(0, Math.floor(options.offset!)) : 0
  const params = new URLSearchParams({ workspace_id: workspaceId, limit: String(limit), offset: String(offset) })
  for (const [name, value] of Object.entries(options)) {
    if (name !== 'limit' && name !== 'offset' && value !== undefined && value !== '') params.set(name, String(value))
  }
  return params
}

function recordPath(resource: 'tasks' | 'commitments', id: string, workspaceId: string): string {
  return `/${resource}/${encodeURIComponent(id)}?${new URLSearchParams({ workspace_id: workspaceId })}`
}

export const taskClient = {
  list: (workspaceId: string, options: TaskListOptions = {}, signal?: AbortSignal) =>
    apiRequest<WorkPageResult<Task>>(`/tasks?${listParams(workspaceId, { ...options })}`, { signal }),
  get: (id: string, workspaceId: string, signal?: AbortSignal) =>
    apiRequest<Task>(recordPath('tasks', id, workspaceId), { signal }),
  create: (payload: TaskCreateInput, signal?: AbortSignal) =>
    apiRequest<Task>('/tasks', { method: 'POST', body: JSON.stringify({ priority: 'medium', assigned_to: null, ...payload }), signal }),
  update: (id: string, workspaceId: string, payload: TaskUpdateInput, signal?: AbortSignal) =>
    apiRequest<Task>(recordPath('tasks', id, workspaceId), { method: 'PATCH', body: JSON.stringify(payload), signal }),
  archive: (id: string, workspaceId: string, expectedVersion: number, signal?: AbortSignal) =>
    apiRequest<void>(`${recordPath('tasks', id, workspaceId)}&expected_version=${expectedVersion}`, { method: 'DELETE', signal }),
}

export const commitmentClient = {
  list: (workspaceId: string, options: CommitmentListOptions = {}, signal?: AbortSignal) =>
    apiRequest<WorkPageResult<Commitment>>(`/commitments?${listParams(workspaceId, { ...options })}`, { signal }),
  get: (id: string, workspaceId: string, signal?: AbortSignal) =>
    apiRequest<Commitment>(recordPath('commitments', id, workspaceId), { signal }),
  create: (payload: CommitmentCreateInput, signal?: AbortSignal) =>
    apiRequest<Commitment>('/commitments', { method: 'POST', body: JSON.stringify({ priority: 'medium', ...payload }), signal }),
  update: (id: string, workspaceId: string, payload: CommitmentUpdateInput, signal?: AbortSignal) =>
    apiRequest<Commitment>(recordPath('commitments', id, workspaceId), { method: 'PATCH', body: JSON.stringify(payload), signal }),
  archive: (id: string, workspaceId: string, expectedVersion: number, signal?: AbortSignal) =>
    apiRequest<void>(`${recordPath('commitments', id, workspaceId)}&expected_version=${expectedVersion}`, { method: 'DELETE', signal }),
  listTasks: (id: string, workspaceId: string, options: WorkPaging = {}, signal?: AbortSignal) =>
    apiRequest<WorkPageResult<Task>>(`/commitments/${encodeURIComponent(id)}/tasks?${listParams(workspaceId, { ...options })}`, { signal }),
  linkTask: (id: string, workspaceId: string, payload: TaskLinkInput, signal?: AbortSignal) =>
    apiRequest<Task>(`/commitments/${encodeURIComponent(id)}/tasks?${new URLSearchParams({ workspace_id: workspaceId })}`, { method: 'POST', body: JSON.stringify(payload), signal }),
  unlinkTask: (id: string, taskId: string, workspaceId: string, expectedVersion: number, expectedTaskVersion: number, signal?: AbortSignal) => {
    const params = new URLSearchParams({ workspace_id: workspaceId, expected_version: String(expectedVersion), expected_task_version: String(expectedTaskVersion) })
    return apiRequest<void>(`/commitments/${encodeURIComponent(id)}/tasks/${encodeURIComponent(taskId)}?${params}`, { method: 'DELETE', signal })
  },
}
