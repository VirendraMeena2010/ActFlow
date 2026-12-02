import { apiRequest } from './api'
import type {
  Memory,
  MemoryAccessContext,
  MemoryCreateInput,
  MemoryDetail,
  MemoryListOptions,
  MemoryListResult,
  MemorySearchInput,
  MemorySearchResult,
  MemorySupersedeInput,
  MemoryUpdateInput,
} from '../types/memory'

function boundedInteger(value: number | undefined, fallback: number, max: number): number {
  return Number.isFinite(value) ? Math.max(1, Math.min(max, Math.floor(value!))) : fallback
}

function contextParams(context: MemoryAccessContext): URLSearchParams {
  const access = typeof context === 'string' ? { workspace_id: context } : context
  const params = new URLSearchParams()
  if (access.organization_id) params.set('organization_id', access.organization_id)
  if (access.workspace_id) params.set('workspace_id', access.workspace_id)
  if (!params.size) throw new Error('Select an authorized organization or assigned workspace for memory.')
  return params
}

function memoryPath(memoryId: string, context: MemoryAccessContext): string {
  return `/memories/${encodeURIComponent(memoryId)}?${contextParams(context)}`
}

export const memoryClient = {
  list: (context: MemoryAccessContext, options: MemoryListOptions = {}, signal?: AbortSignal) => {
    const params = contextParams(context)
    params.set('limit', String(boundedInteger(options.limit, 50, 50)))
    params.set('offset', String(Number.isFinite(options.offset) ? Math.max(0, Math.floor(options.offset!)) : 0))
    if (options.memory_type) params.set('memory_type', options.memory_type)
    if (options.scope) params.set('scope', options.scope)
    if (options.status) params.set('status', options.status)
    return apiRequest<MemoryListResult>(`/memories?${params}`, { signal })
  },
  get: (memoryId: string, context: MemoryAccessContext, signal?: AbortSignal) =>
    apiRequest<MemoryDetail>(memoryPath(memoryId, context), { signal }),
  create: (payload: MemoryCreateInput, signal?: AbortSignal) =>
    apiRequest<Memory>('/memories', {
      method: 'POST',
      body: JSON.stringify({ ...payload, scope: payload.scope ?? 'private' }),
      signal,
    }),
  update: (memoryId: string, context: MemoryAccessContext, payload: MemoryUpdateInput, signal?: AbortSignal) =>
    apiRequest<Memory>(memoryPath(memoryId, context), {
      method: 'PATCH',
      body: JSON.stringify(payload),
      signal,
    }),
  supersede: (memoryId: string, context: MemoryAccessContext, payload: MemorySupersedeInput, signal?: AbortSignal) => {
    const params = contextParams(context)
    return apiRequest<Memory>(`/memories/${encodeURIComponent(memoryId)}/supersede?${params}`, {
      method: 'POST',
      body: JSON.stringify(payload),
      signal,
    })
  },
  delete: (memoryId: string, context: MemoryAccessContext, expectedVersion: number, signal?: AbortSignal) =>
    apiRequest<void>(`${memoryPath(memoryId, context)}&expected_version=${expectedVersion}`, {
      method: 'DELETE',
      signal,
    }),
  search: (payload: MemorySearchInput, signal?: AbortSignal) =>
    apiRequest<MemorySearchResult>('/memories/search', {
      method: 'POST',
      body: JSON.stringify({ ...payload, limit: boundedInteger(payload.limit, 20, 20) }),
      signal,
    }),
}
