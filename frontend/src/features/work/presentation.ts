import { ApiRequestError } from '../../services/api'
import type { CommitmentState, Priority, Task, TaskState, WorkRecord } from '../../types/work'

export const TASK_STATE_LABELS: Record<TaskState, string> = { pending: 'Pending', in_progress: 'In progress', completed: 'Completed', cancelled: 'Cancelled' }
export const COMMITMENT_STATE_LABELS: Record<CommitmentState, string> = { pending: 'Pending', in_progress: 'In progress', fulfilled: 'Fulfilled', cancelled: 'Cancelled' }
export const PRIORITY_LABELS: Record<Priority, string> = { low: 'Low', medium: 'Medium', high: 'High', urgent: 'Urgent' }

export function isTask(record: WorkRecord): record is Task {
  return 'assigned_to' in record
}

export function isTerminal(record: WorkRecord): boolean {
  return record.status === 'completed' || record.status === 'fulfilled' || record.status === 'cancelled'
}

export function workErrorMessage(error: unknown, creating = false): string {
  if (error instanceof ApiRequestError) {
    if (error.status === 409) {
      return creating
        ? `Creation conflict: ${error.detail} Review the existing records before explicitly trying again. No creation was retried automatically.`
        : 'Work record conflict. Refresh the records, review the latest versions, and reopen your change before retrying. No automatic overwrite or retry was attempted. Linked tasks must be explicitly unlinked before moving to another commitment.'
    }
    return error.detail
  }
  return error instanceof Error ? error.message : 'Work operation failed. Please retry.'
}

export function formatWorkTime(value: string | null): string {
  if (!value) return 'None'
  const date = new Date(value)
  return Number.isFinite(date.getTime()) ? date.toLocaleString() : value
}

export function workLocalDateTime(value: string | null): string {
  if (!value) return ''
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) return ''
  const pad = (part: number) => String(part).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function workDateTimeToIso(value: string): string | null {
  if (!value) return null
  const parts = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value)
  if (!parts) throw new Error('Choose a valid date and time in your browser timezone.')
  const [, year, month, day, hour, minute] = parts.map(Number)
  const date = new Date(year, month - 1, day, hour, minute)
  if (!Number.isFinite(date.getTime()) || date.getFullYear() !== year || date.getMonth() !== month - 1 || date.getDate() !== day || date.getHours() !== hour || date.getMinutes() !== minute) {
    throw new Error('Choose a valid date and time in your browser timezone.')
  }
  return date.toISOString()
}
