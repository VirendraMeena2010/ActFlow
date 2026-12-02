export type MemoryType = 'founder_profile' | 'business_knowledge' | 'recent_operations'
export type MemoryScope = 'private' | 'workspace' | 'organization' | 'admin_private'
export type MemoryAccessContext = string | { organization_id?: string; workspace_id?: string }
export type MemoryStatus = 'active' | 'excluded' | 'superseded'
export type MemorySourceType = 'user_input' | 'conversation'

export interface Memory {
  id: string
  organization_id: string
  workspace_id: string | null
  owner_user_id: string | null
  created_by: string | null
  scope: MemoryScope
  memory_type: MemoryType
  content: string
  summary: string | null
  fact_key: string | null
  source_type: MemorySourceType
  source_reference: string | null
  status: MemoryStatus
  valid_until: string | null
  created_at: string
  updated_at: string
  version_number: number
  supersedes_id: string | null
  can_edit: boolean
  is_current: boolean
}

export interface MemoryVersion {
  version_number: number
  content_snapshot: string
  change_type: string
  change_reason: string | null
  changed_by: string | null
  created_at: string
}

export interface MemoryDetail extends Memory {
  versions: MemoryVersion[]
  versions_total: number
}

export interface MemoryListOptions {
  memory_type?: MemoryType
  status?: MemoryStatus
  scope?: MemoryScope
  limit?: number
  offset?: number
}

export interface MemoryListResult {
  items: Memory[]
  total: number
  limit: number
  offset: number
}

export interface MemoryCreateInput {
  workspace_id?: string
  organization_id?: string
  scope?: MemoryScope
  memory_type: MemoryType
  content: string
  summary?: string | null
  fact_key?: string | null
  source_message_id?: string
  valid_until?: string | null
}

export interface MemoryUpdateInput {
  expected_version: number
  content?: string
  summary?: string | null
  status?: 'active' | 'excluded'
  valid_until?: string | null
  change_reason?: string
}

export interface MemorySupersedeInput {
  expected_version: number
  content: string
  summary?: string | null
  source_message_id?: string
  valid_until?: string | null
  change_reason: string
}

export interface MemorySearchInput {
  workspace_id?: string
  organization_id?: string
  query: string
  memory_type?: MemoryType
  scope?: MemoryScope
  source_type?: MemorySourceType
  updated_since?: string
  limit?: number
}

export interface MemorySearchResult {
  items: { memory: Memory; score: number }[]
  method: 'lexical'
}
