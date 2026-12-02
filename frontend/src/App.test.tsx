import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'

import App from './App'
import { memoryOrganization, memoryWorkspace } from './test/memoryFixtures'
import { workOrgState } from './test/workFixtures'
import { dailyCockpitFixture, dailyDayFixture } from './test/dailyFixtures'

describe('memory navigation and protection', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.restoreAllMocks()
    window.history.replaceState({}, '', '/memory')
  })
  afterEach(() => window.history.replaceState({}, '', '/'))

  it('protects /memory and does not expose memory navigation to unauthenticated users', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    render(<App />)
    await screen.findByRole('button', { name: 'Sign In' })
    expect(window.location.pathname).toBe('/login')
    expect(screen.queryByRole('link', { name: 'Memory' })).not.toBeInTheDocument()
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('renders the protected route and active memory navigation with existing auth/org/workspace providers', async () => {
    localStorage.setItem('actflow_token', 'mock-token')
    localStorage.setItem('actflow_selection_v1', JSON.stringify({ organizationId: 'o1', workspaceId: 'w1' }))
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
       const url = new URL(String(input), 'http://localhost')
      if (url.pathname.endsWith('/auth/me')) return new Response(JSON.stringify({ id: 'u1', email: 'user@example.test', display_name: 'User' }))
       if (url.pathname.endsWith('/organizations')) return new Response(JSON.stringify([memoryOrganization]))
       if (url.pathname.endsWith('/organizations/o1/access')) return new Response(JSON.stringify({ organization_id: 'o1', role: 'member', environment: 'employee', workspace_id: 'w1', can_create_workspaces: false }))
      if (url.pathname.endsWith('/organizations/o1/workspaces')) return new Response(JSON.stringify([memoryWorkspace]))
      if (url.pathname.endsWith('/members') || url.pathname.endsWith('/invitations')) return new Response('[]')
      if (url.pathname.endsWith('/memories')) return new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }))
      return new Response(JSON.stringify({ detail: 'Unhandled mock route' }), { status: 404 })
    })
    render(<App />)
    await screen.findByText(/No memories match these filters/)
    expect(screen.getByRole('link', { name: 'Memory' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Assistant' })).toHaveAttribute('href', '/assistant')
    expect(screen.getByRole('link', { name: 'Daily Workspace' })).toHaveAttribute('href', '/daily')
    await waitFor(() => expect(fetchSpy.mock.calls.some(([input]) => String(input).includes('/memories?workspace_id=w1'))).toBe(true))
  })
})

describe('Dedicated environment routing and bootstrap', () => {
  beforeEach(() => { localStorage.clear(); vi.restoreAllMocks(); localStorage.setItem('actflow_token', 'synthetic-role-token') })
  afterEach(() => window.history.replaceState({}, '', '/'))

  function mockRole(role: 'admin' | 'member', assigned = true) {
    return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = new URL(String(input), 'http://localhost')
      const orgId = url.pathname.includes('/organizations/o2/') ? 'o2' : 'o1'
      const workspaceId = orgId === 'o1' ? 'w1' : 'w2'
      if (url.pathname.endsWith('/auth/me')) return new Response(JSON.stringify({ id: role === 'admin' ? 'admin-user' : 'employee-user', email: `${role}@example.test`, display_name: role }))
      if (url.pathname.endsWith('/organizations')) return new Response(JSON.stringify([memoryOrganization, { ...memoryOrganization, id: 'o2', name: 'Organization Two' }]))
      if (url.pathname.endsWith('/access')) return new Response(JSON.stringify({ organization_id: orgId, role, environment: role === 'admin' ? 'admin' : 'employee', workspace_id: role === 'member' && assigned ? workspaceId : null, can_create_workspaces: role === 'admin' }))
      if (url.pathname.endsWith('/workspaces')) return new Response(JSON.stringify(role === 'member' && !assigned ? [] : [{ ...memoryWorkspace, id: workspaceId, organization_id: orgId, name: `${orgId} assignment` }]))
      if (url.pathname.endsWith('/members') || url.pathname.endsWith('/invitations')) return new Response('[]')
      if (url.pathname.includes('/daily-workspaces/') && url.pathname.endsWith('/initialize')) return new Response(JSON.stringify(dailyDayFixture()))
      if (url.pathname.includes('/daily-workspaces/') && url.pathname.endsWith('/cockpit')) return new Response(JSON.stringify(dailyCockpitFixture()))
      if (url.pathname.endsWith('/integrations/google/status')) return new Response(JSON.stringify({ connected: false, provider: 'google', google_email: null, last_synced_at: null, services: { gmail: { connected: false }, calendar: { connected: false } } }))
      if (url.pathname.endsWith('/conversations')) return new Response('[]')
      return new Response(JSON.stringify({ detail: 'Unmatched mocked route' }), { status: 404 })
    })
  }

  it.each(['/daily', '/assistant', '/memory', '/work'])('redirects Admin away from employee route %s before its domain API loads', async (path) => {
    const fetchSpy = mockRole('admin')
    window.history.replaceState({}, '', path)
    render(<App />)
    await screen.findByRole('heading', { name: 'Organization overview' })
    expect(window.location.pathname).toBe('/admin')
    expect(screen.queryByRole('link', { name: 'Assistant' })).not.toBeInTheDocument()
    expect(fetchSpy.mock.calls.some(([input]) => /\/(daily-workspaces|conversations|memories|tasks|commitments)(?:\/|\?)/.test(String(input)))).toBe(false)
  })

  it.each(['/admin', '/admin/audit', '/admin/memory'])('denies employee route %s without accessing Admin roster/audit/memory APIs', async (path) => {
    const fetchSpy = mockRole('member', false)
    window.history.replaceState({}, '', path)
    render(<App />)
    await screen.findByRole('heading', { name: 'Awaiting workspace assignment' })
    expect(window.location.pathname).toBe('/employee')
    expect(fetchSpy.mock.calls.some(([input]) => /\/organizations\/o1\/(members|audit-events)/.test(String(input)))).toBe(false)
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes('/memories'))).toBe(false)
    expect(screen.queryByRole('link', { name: 'Audit' })).not.toBeInTheDocument()
  })

  it.each([
    { role: 'admin', path: '/' }, { role: 'member', path: '/' },
    { role: 'admin', path: '/login' }, { role: 'member', path: '/login' },
    { role: 'admin', path: '/register' }, { role: 'member', path: '/register' },
  ] as const)('restored $role session at $path uses its existing role-aware destination', async ({ role, path }) => {
    mockRole(role)
    window.history.replaceState({}, '', path)
    render(<App />)
    await waitFor(() => expect(window.location.pathname).toBe(role === 'admin' ? '/admin' : '/daily'))
    await screen.findByRole('heading', { name: role === 'admin' ? 'Organization overview' : 'Daily Cockpit' })
  })

  it('does not expose organization switching to employees', async () => {
    mockRole('member')
    window.history.replaceState({}, '', '/employee')
    render(<App />)
    await screen.findByRole('heading', { name: 'o1 assignment' })
    expect(screen.queryByLabelText('Organization')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })

  it('shows not-found recovery rather than a blank application', async () => {
    localStorage.clear(); window.history.replaceState({}, '', '/does-not-exist')
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Return to your environment' })).toHaveAttribute('href', '/start')
  })
})

describe('work navigation and protection', () => {
  beforeEach(() => { localStorage.clear(); vi.restoreAllMocks(); window.history.replaceState({}, '', '/work') })
  afterEach(() => window.history.replaceState({}, '', '/'))

  it('protects /work without work API requests or unauthenticated navigation', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    render(<App />)
    await screen.findByRole('button', { name: 'Sign In' })
    expect(window.location.pathname).toBe('/login')
    expect(screen.queryByRole('link', { name: 'Work' })).not.toBeInTheDocument()
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('uses /work consistently and preserves memory and conversation navigation', async () => {
    localStorage.setItem('actflow_token', 'mock-token')
    localStorage.setItem('actflow_selection_v1', JSON.stringify({ organizationId: 'o1', workspaceId: 'w1' }))
    const org = workOrgState()
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
       const url = new URL(String(input), 'http://localhost')
      if (url.pathname.endsWith('/auth/me')) return new Response(JSON.stringify({ id: 'u1', email: 'user@example.test', display_name: 'User' }))
       if (url.pathname.endsWith('/organizations')) return new Response(JSON.stringify(org.organizations))
       if (url.pathname.endsWith('/organizations/o1/access')) return new Response(JSON.stringify(org.access))
      if (url.pathname.endsWith('/organizations/o1/workspaces')) return new Response(JSON.stringify(org.workspaces))
       if (url.pathname.endsWith('/workspaces/w1/members')) return new Response(JSON.stringify(org.workspaceMembers))
      if (url.pathname.endsWith('/invitations')) return new Response('[]')
      if (url.pathname.endsWith('/tasks') || url.pathname.endsWith('/commitments')) return new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 }))
      return new Response(JSON.stringify({ detail: 'Unhandled mock route' }), { status: 404 })
    })
    render(<App />)
    await screen.findByText(/No tasks match these filters/)
    await screen.findByText(/No commitments match these filters/)
    expect(screen.getByRole('heading', { name: 'Tasks and commitments' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Work' })).toHaveAttribute('href', '/work')
    expect(screen.getByRole('link', { name: 'Work' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Memory' })).toHaveAttribute('href', '/memory')
    expect(screen.getByRole('link', { name: 'Assistant' })).toHaveAttribute('href', '/assistant')
    expect(fetchSpy.mock.calls.some(([input]) => String(input).includes('/memories'))).toBe(false)
  })
})
