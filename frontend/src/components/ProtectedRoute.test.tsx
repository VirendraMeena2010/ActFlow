import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { AuthContext } from '../state/authContext'
import { OrgContext } from '../state/orgContext'
import { memoryAuthState, memoryOrgState } from '../test/memoryFixtures'
import { EnvironmentDestination, ProtectedRoute } from './ProtectedRoute'

function tree(auth = memoryAuthState(), org = memoryOrgState(), environment?: 'admin' | 'employee', workspaceRequired = false, landing = false) {
  return <MemoryRouter initialEntries={['/protected']}><AuthContext.Provider value={auth}><OrgContext.Provider value={org}><Routes><Route path="/protected" element={<ProtectedRoute environment={environment} workspaceRequired={workspaceRequired}>{landing ? <EnvironmentDestination /> : <div>protected content</div>}</ProtectedRoute>} /><Route path="/login" element={<div>login destination</div>} /><Route path="/admin" element={<div>admin destination</div>} /><Route path="/employee" element={<div>assignment destination</div>} /><Route path="/daily" element={<div>daily destination</div>} /><Route path="/onboarding" element={<div>onboarding destination</div>} /></Routes></OrgContext.Provider></AuthContext.Provider></MemoryRouter>
}

describe('ProtectedRoute', () => {
  it('shows session loading without protected children', () => { render(tree(memoryAuthState({ loading: true }))); expect(screen.getByRole('status')).toHaveTextContent('Restoring your session'); expect(screen.queryByText('protected content')).not.toBeInTheDocument() })
  it('redirects unauthenticated users to login', () => { render(tree(memoryAuthState({ user: null }))); expect(screen.getByText('login destination')).toBeInTheDocument() })
  it('renders authenticated auth-only pages', () => { render(tree()); expect(screen.getByText('protected content')).toBeInTheDocument() })
  it('denies employee access to the Admin Portal', () => { render(tree(memoryAuthState(), memoryOrgState(), 'admin')); expect(screen.getByText('assignment destination')).toBeInTheDocument(); expect(screen.queryByText('protected content')).not.toBeInTheDocument() })
  it.each(['/daily', '/assistant', '/memory', '/work'])('denies Admin entry to employee environment %s', () => { const org = memoryOrgState({ currentWorkspace: null, access: { organization_id: 'o1', role: 'admin', environment: 'admin', workspace_id: null, can_create_workspaces: true } }); render(tree(memoryAuthState(), org, 'employee', true)); expect(screen.getByText('admin destination')).toBeInTheDocument(); expect(screen.queryByText('protected content')).not.toBeInTheDocument() })
  it('routes unassigned employees to assignment status, never selecting a workspace', () => { const org = memoryOrgState({ currentWorkspace: null }); render(tree(memoryAuthState(), org, 'employee', true)); expect(screen.getByText('assignment destination')).toBeInTheDocument() })
  it('waits for server access and offers retry after transient failures', () => { const refreshAccess = vi.fn(); const { rerender } = render(tree(memoryAuthState(), memoryOrgState({ access: null, accessLoading: true }), 'admin')); expect(screen.getByRole('status')).toHaveTextContent('Loading organization access'); rerender(tree(memoryAuthState(), memoryOrgState({ access: null, error: 'Access unavailable', refreshAccess }), 'admin')); expect(screen.getByRole('alert')).toHaveTextContent('Access unavailable'); expect(screen.queryByText('protected content')).not.toBeInTheDocument() })
  it('sends fresh identities to onboarding and employees to Daily on login landing', () => { const { unmount } = render(tree(memoryAuthState(), memoryOrgState({ access: null, currentOrg: null }), undefined, false, true)); expect(screen.getByText('onboarding destination')).toBeInTheDocument(); unmount(); render(tree(memoryAuthState(), memoryOrgState(), undefined, false, true)); expect(screen.getByText('daily destination')).toBeInTheDocument() })
})
