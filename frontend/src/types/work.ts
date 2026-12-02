export type WorkKind = 'task' | 'commitment'
export type TaskState = 'pending' | 'in_progress' | 'completed' | 'cancelled'
export type CommitmentState = 'pending' | 'in_progress' | 'fulfilled' | 'cancelled'
export type Priority = 'low' | 'medium' | 'high' | 'urgent'
export type WorkSourceType = 'user_input' | 'conversation'

interface WorkRecordFields {
  id: string
  organization_id: string
  workspace_id: string
  created_by: string
  title: string
  description: string | null
  priority: Priority
  due_at: string | null
  source_type: WorkSourceType
  source_reference: string | null
  created_at: string
  updated_at: string
  version_number: number
  can_edit: boolean
  can_change_status: boolean
  is_overdue: boolean
}

export interface Task extends WorkRecordFields {
  status: TaskState
  assigned_to: string | null
  scheduled_at: string | null
  completed_at: string | null
  commitment_id: string | null
}

export interface Commitment extends WorkRecordFields {
  status: CommitmentState
  owner_id: string
  committed_to: string | null
  fulfilled_at: string | null
}

export type WorkRecord = Task | Commitment

export interface WorkPageResult<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface WorkPaging {
  limit?: number
  offset?: number
}

interface WorkListFilters extends WorkPaging {
  priority?: Priority
  due_before?: string
  due_after?: string
}

export interface TaskListOptions extends WorkListFilters {
  status?: TaskState
  assigned_to?: string
  commitment_id?: string
}

export interface CommitmentListOptions extends WorkListFilters {
  status?: CommitmentState
  owner_id?: string
  committed_to?: string
  task_id?: string
  source_type?: WorkSourceType
}

interface WorkCreateFields {
  workspace_id: string
  title: string
  description?: string | null
  priority?: Priority
  due_at?: string | null
  source_message_id?: string
}

export interface TaskCreateInput extends WorkCreateFields {
  assigned_to?: string | null
  scheduled_at?: string | null
}

export interface CommitmentCreateInput extends WorkCreateFields {
  owner_id?: string
  committed_to?: string | null
}

interface WorkUpdateFields {
  expected_version: number
  title?: string
  description?: string | null
  priority?: Priority
  due_at?: string | null
}

export interface TaskUpdateInput extends WorkUpdateFields {
  assigned_to?: string | null
  scheduled_at?: string | null
  status?: TaskState
}

export interface CommitmentUpdateInput extends WorkUpdateFields {
  owner_id?: string
  committed_to?: string | null
  status?: CommitmentState
}

export interface TaskLinkInput {
  task_id: string
  expected_version: number
  expected_task_version: number
}
