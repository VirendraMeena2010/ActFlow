import { beforeEach, describe, expect, it, vi } from 'vitest'

import { orgClient } from './orgClient'

describe('orgClient', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('actflow_token', 'tok')
    vi.restoreAllMocks()
  })

  it('lists organizations with auth header', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify([{ id: 'o1', name: 'Org', slug: 'org', status: 'active', timezone: 'UTC' }]), { status: 200 }),
    )
    const orgs = await orgClient.listOrgs()
    expect(orgs[0].id).toBe('o1')
    expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({ Authorization: 'Bearer tok' })
  })

  it('creates organization', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ id: 'o2', name: 'N', slug: 'n', status: 'active', timezone: 'UTC' }), { status: 201 }),
    )
    const org = await orgClient.createOrg({ name: 'N', slug: 'n' })
    expect(org.slug).toBe('n')
  })

  it('surfaces backend error detail', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ detail: 'not a member' }), { status: 403 }),
    )
    await expect(orgClient.getOrg('x')).rejects.toMatchObject({ detail: 'not a member', status: 403 })
  })

  it('lists and creates workspaces', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ id: 'w1', organization_id: 'o1', workspace_type: 'general', name: 'W', status: 'active', timezone: 'UTC', created_by: null }),
          { status: 201 },
        ),
      )
    expect(await orgClient.listWorkspaces('o1')).toEqual([])
    const ws = await orgClient.createWorkspace('o1', { workspace_type: 'general', name: 'W' })
    expect(ws.id).toBe('w1')
  })

  it('adds members', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(JSON.stringify({ id: 'm1', organization_id: 'o1', user_id: 'u2', role: 'member', status: 'active', can_create_workspaces: false }), { status: 201 }),
    )
    const member = await orgClient.addMember('o1', { user_id: 'u2', role: 'member' })
    expect(member.role).toBe('member')
    expect(member.can_create_workspaces).toBe(false)
  })

  it('reads effective access and Admin metadata without the employee workspace endpoint', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response(JSON.stringify({ organization_id: 'o1', role: 'admin', environment: 'admin', workspace_id: null, can_create_workspaces: true })))
    const signal = new AbortController().signal
    const access = await orgClient.access('o1', signal)
    await orgClient.getAdminWorkspace('o1', 'w1', signal)
    expect(access.workspace_id).toBeNull()
    expect(String(fetchSpy.mock.calls[0][0])).toContain('/organizations/o1/access')
    expect(String(fetchSpy.mock.calls[1][0])).toContain('/organizations/o1/workspaces/w1')
    expect(fetchSpy.mock.calls.every(([, init]) => init?.signal === signal)).toBe(true)
  })

  it('patches employee creation permission and status independently without a role-conversion payload', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('{}'))
    await orgClient.updateMemberRole('o1', 'u1', { can_create_workspaces: true })
    await orgClient.updateMemberRole('o1', 'u1', { status: 'inactive' })
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ can_create_workspaces: true })
    expect(JSON.parse(String(fetchSpy.mock.calls[1][1]?.body))).toEqual({ status: 'inactive' })
    expect(fetchSpy.mock.calls.every(([, init]) => init?.method === 'PATCH')).toBe(true)
  })

  it('assigns, reassigns, removes and lists workspace membership explicitly', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response(JSON.stringify({ user_id: 'u1', workspace_id: 'w1' })))
    await orgClient.assignWorkspace('o1', 'w1', 'u1')
    await orgClient.reassignWorkspace('o1', 'w2', 'u1')
    await orgClient.removeWorkspaceMember('o1', 'w2', 'u1')
    await orgClient.userWorkspaceMemberships('o1', 'u1')
    expect(String(fetchSpy.mock.calls[0][0])).toContain('/organizations/o1/workspaces/w1/members')
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({ user_id: 'u1', role: 'member' })
    expect(String(fetchSpy.mock.calls[1][0])).toContain('/organizations/o1/workspaces/w2/members/u1')
    expect(fetchSpy.mock.calls[1][1]?.method).toBe('PATCH')
    expect(fetchSpy.mock.calls[1][1]?.body).toBeUndefined()
    expect(fetchSpy.mock.calls[2][1]?.method).toBe('DELETE')
    expect(String(fetchSpy.mock.calls[3][0])).toContain('/organizations/o1/users/u1/workspace-memberships')
  })

  it('uses transfer-admin with no employee roster or role-conversion payload', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response('[]'))
    await orgClient.transferAdmin('o1', 'registered-nonemployee-user')
    expect(String(fetchSpy.mock.calls[0][0])).toContain('/members/registered-nonemployee-user/transfer-admin')
    expect(fetchSpy.mock.calls[0][1]?.method).toBe('POST')
    expect(JSON.parse(String(fetchSpy.mock.calls[0][1]?.body))).toEqual({})
  })

  it('loads bounded audit pages and handles organization deletion204 as confirmed success', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async (_input, init) => init?.method === 'DELETE' ? new Response(null, { status: 204 }) : new Response(JSON.stringify({ items: [], total: 0, limit: 50, offset: 0 })))
    await orgClient.auditEvents('o1', -1)
    await expect(orgClient.deleteOrg('o1')).resolves.toBeUndefined()
    expect(String(fetchSpy.mock.calls[0][0])).toContain('/organizations/o1/audit-events?limit=50&offset=0')
    expect(fetchSpy.mock.calls[1][1]?.method).toBe('DELETE')
  })
})
