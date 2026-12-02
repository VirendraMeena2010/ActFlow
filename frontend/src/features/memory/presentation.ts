import { ApiRequestError } from '../../services/api'
import type { MemoryScope, MemoryType } from '../../types/memory'

export const MEMORY_TYPE_LABELS: Record<MemoryType, string> = {
  founder_profile: 'Founder profile',
  business_knowledge: 'Business knowledge',
  recent_operations: 'Recent operations',
}

export const MEMORY_SCOPE_LABELS: Record<MemoryScope, string> = {
  private: 'Private',
  workspace: 'Workspace shared',
  organization: 'Organization shared',
  admin_private: 'Admin private',
}

export function scopeDescription(scope: MemoryScope, orgName: string, workspaceName: string): string {
  if (scope === 'admin_private') return `Only you as Admin within ${orgName}. No employee workspace is required. Never included in shared generated context.`
  if (scope === 'private') {
    return `Only you within ${orgName}, through your assigned workspace. Private memories are never included in shared generated context.`
  }
  if (scope === 'workspace') {
    return `Shared with assigned employees who can access ${workspaceName}, only in this workspace. Managed by the organization Admin; may be used in shared assistant replies here.`
  }
  return `Shared with active members of ${orgName} in both Daily and General environments. Only authorized creators can change these records; may be used in shared assistant replies.`
}

export function memoryErrorMessage(error: unknown, creating = false): string {
  if (error instanceof ApiRequestError) {
    if (error.status === 409) {
      return creating
        ? 'Memory conflict. Refresh memories and inspect the existing record. Duplicate text or an active topic requires an explicit correction or supersession, not another save.'
        : 'Memory conflict. Refresh this memory, review the latest version, and reopen your changes before retrying. No automatic overwrite was attempted.'
    }
    return error.detail
  }
  return error instanceof Error ? error.message : 'Memory operation failed. Please retry.'
}

export function formatMemoryTime(value: string | null): string {
  if (!value) return 'None'
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? date.toLocaleString() : value
}

export function localDateTime(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return ''
  const pad = (part: number) => String(part).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function localDateTimeToIso(value: string): string | null {
  if (!value) return null
  const parts = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value)
  if (!parts) throw new Error('Choose a valid local date and time.')
  const [, year, month, day, hour, minute] = parts.map(Number)
  const date = new Date(year, month - 1, day, hour, minute)
  // Reject calendar rollovers and nonexistent local times rather than silently changing the review.
  if (
    !Number.isFinite(date.getTime()) || date.getFullYear() !== year || date.getMonth() !== month - 1 ||
    date.getDate() !== day || date.getHours() !== hour || date.getMinutes() !== minute
  ) {
    throw new Error('Choose a valid local date and time.')
  }
  return date.toISOString()
}
