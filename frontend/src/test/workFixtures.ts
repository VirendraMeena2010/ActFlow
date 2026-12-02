import type { Task, Commitment } from '../types/work'
import { memoryOrgState } from './memoryFixtures'

export { deferred, memoryAuthState as workAuthState, memoryOrganization as workOrganization, memoryWorkspace as workWorkspace } from './memoryFixtures'

export function workOrgState(overrides: Parameters<typeof memoryOrgState>[0] = {}) {
  return memoryOrgState({ members: [], workspaceMembers: [
    { id: 'member-1', organization_id: 'o1', workspace_id: 'w1', user_id: 'u1', role: 'member', status: 'active', assigned_at: '2026-11-07T00:00:00Z', assigned_by: 'admin-user' },
    { id: 'member-2', organization_id: 'o1', workspace_id: 'w1', user_id: 'u2', role: 'member', status: 'active', assigned_at: '2026-11-07T00:00:00Z', assigned_by: 'admin-user' },
    { id: 'member-3', organization_id: 'o1', workspace_id: 'w1', user_id: 'u3', role: 'member', status: 'inactive', assigned_at: '2026-11-07T00:00:00Z', assigned_by: 'admin-user' },
    { id: 'foreign-member', organization_id: 'o2', workspace_id: 'w2', user_id: 'foreign-user', role: 'member', status: 'active', assigned_at: '2026-11-07T00:00:00Z', assigned_by: 'admin-user' },
  ], ...overrides })
}

export function taskFixture(overrides: Partial<Task> = {}): Task {
  return {
    id: 'task-1', organization_id: 'o1', workspace_id: 'w1', created_by: 'u1', title: 'Prepare proposal', description: 'Prepare the proposal draft',
    status: 'pending', priority: 'medium', assigned_to: null, due_at: null, scheduled_at: null, completed_at: null,
    source_type: 'user_input', source_reference: 'u1', created_at: '2026-11-07T10:00:00Z', updated_at: '2026-11-07T10:00:00Z',
    version_number: 1, commitment_id: null, can_edit: true, can_change_status: true, is_overdue: false, ...overrides,
  }
}

export function commitmentFixture(overrides: Partial<Commitment> = {}): Commitment {
  return {
    id: 'commitment-1', organization_id: 'o1', workspace_id: 'w1', created_by: 'u1', title: 'Deliver proposal', description: 'Deliver the reviewed proposal',
    status: 'pending', priority: 'medium', owner_id: 'u1', committed_to: 'Client', due_at: null, fulfilled_at: null,
    source_type: 'user_input', source_reference: 'u1', created_at: '2026-11-07T10:00:00Z', updated_at: '2026-11-07T10:00:00Z',
    version_number: 1, can_edit: true, can_change_status: true, is_overdue: false, ...overrides,
  }
}
