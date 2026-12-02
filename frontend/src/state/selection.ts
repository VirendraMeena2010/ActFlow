const STORAGE_KEY = 'actflow_selection_v1'

export interface SelectionState {
  organizationId: string | null
  workspaceId: string | null
}

const empty: SelectionState = { organizationId: null, workspaceId: null }

export function loadSelection(): SelectionState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return empty
    const parsed = JSON.parse(raw) as Partial<SelectionState>
    return {
      organizationId: typeof parsed.organizationId === 'string' ? parsed.organizationId : null,
      workspaceId: typeof parsed.workspaceId === 'string' ? parsed.workspaceId : null,
    }
  } catch {
    return empty
  }
}

export function saveSelection(next: SelectionState): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
}

export function clearSelection(): void {
  localStorage.removeItem(STORAGE_KEY)
}
