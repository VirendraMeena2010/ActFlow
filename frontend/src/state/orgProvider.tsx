import { useCallback, useEffect, useRef, useState } from 'react'

import { orgClient } from '../services/orgClient'
import { ApiRequestError } from '../services/api'
import type { Invitation, Membership, Organization, OrganizationAccess, Workspace, WorkspaceMembership } from '../types/api'
import { clearSelection, loadSelection, saveSelection } from './selection'
import { useAuth } from './authContext'
import { OrgContext, type OrgState } from './orgContext'

interface OrganizationContext {
  key: string
  access: OrganizationAccess
  members: Membership[]
  invitations: Invitation[]
  workspaces: Workspace[]
  workspaceMembers: WorkspaceMembership[]
}

function message(err: unknown): string {
  return err instanceof ApiRequestError ? err.detail : err instanceof Error ? err.message : 'Unable to load organization access.'
}

export function OrgProvider({ children }: { children: React.ReactNode }) {
  const { user, sessionId, loading: authLoading } = useAuth()
  const identity = user ? `${user.id}:${sessionId}` : ''
  const [orgList, setOrgList] = useState<{ identity: string; items: Organization[] } | null>(null)
  const [currentOrgId, setCurrentOrgId] = useState<string | null>(() => loadSelection().organizationId)
  const [managedWorkspaceId, setManagedWorkspaceId] = useState<string | null>(null)
  const [snapshot, setSnapshot] = useState<OrganizationContext | null>(null)
  const [orgsLoading, setOrgsLoading] = useState(false)
  const [contextLoading, setContextLoading] = useState(false)
  const [failure, setFailure] = useState<{ key: string; message: string } | null>(null)
  const organizations = orgList?.identity === identity ? orgList.items : []
  const currentOrg = organizations.find((org) => org.id === currentOrgId) ?? null
  const contextKey = `${identity}:${currentOrgId}`
  const latest = useRef(contextKey)
  latest.current = contextKey
  const generation = useRef(0)
  const orgRequest = useRef(0)
  const contextRequest = useRef(0)
  const contextController = useRef<AbortController | null>(null)
  const data = snapshot?.key === contextKey && currentOrg ? snapshot : null

  const selectOrganization = useCallback((id: string | null) => {
    generation.current += 1
    contextRequest.current += 1
    contextController.current?.abort()
    setSnapshot(null)
    setFailure(null)
    setManagedWorkspaceId(null)
    setCurrentOrgId(id)
  }, [])

  const refreshOrganizations = useCallback(async (preferredId?: string) => {
    if (!identity) return
    const request = ++orgRequest.current
    const started = generation.current
    setOrgsLoading(true)
    try {
      const items = (await orgClient.listOrgs()).filter((org) => org.status === 'active')
      if (request !== orgRequest.current || started !== generation.current || !latest.current.startsWith(`${identity}:`)) return
      setOrgList({ identity, items })
      setCurrentOrgId((previous) => preferredId && items.some((org) => org.id === preferredId) ? preferredId : items.some((org) => org.id === previous) ? previous : items[0]?.id ?? null)
      setFailure(null)
    } catch (err) {
      if (request === orgRequest.current && started === generation.current) setFailure({ key: latest.current, message: message(err) })
    } finally {
      if (request === orgRequest.current) setOrgsLoading(false)
    }
  }, [identity])

  const loadContext = useCallback(async (orgId: string) => {
    const key = `${identity}:${orgId}`
    if (!identity || latest.current !== key) return
    const request = ++contextRequest.current
    const started = generation.current
    contextController.current?.abort()
    const controller = new AbortController()
    contextController.current = controller
    const valid = () => !controller.signal.aborted && request === contextRequest.current && started === generation.current && latest.current === key
    setContextLoading(true)
    setFailure(null)
    try {
      const access = await orgClient.access(orgId, controller.signal)
      if (!valid()) return
      if (access.organization_id !== orgId || !['admin', 'member'].includes(access.role) || access.environment !== (access.role === 'admin' ? 'admin' : 'employee') || typeof access.can_create_workspaces !== 'boolean' || (access.workspace_id !== null && typeof access.workspace_id !== 'string') || (access.role === 'admin' && (access.workspace_id !== null || !access.can_create_workspaces))) throw new Error('Organization access response is inconsistent. Refresh access before continuing.')
      const workspaces = (await orgClient.listWorkspaces(orgId, controller.signal)).filter((ws) => ws.organization_id === orgId && (access.role === 'admin' || ws.id === access.workspace_id))
      if (!valid()) return
      let members: Membership[] = []
      let invitations: Invitation[] = []
      let workspaceMembers: WorkspaceMembership[] = []
      const errors: string[] = []
      if (access.role === 'admin') {
        const results = await Promise.allSettled([orgClient.listMembers(orgId, controller.signal), orgClient.listInvitations(orgId, controller.signal)])
        if (results[0].status === 'fulfilled') members = results[0].value.filter((member) => member.organization_id === orgId)
        else errors.push(message(results[0].reason))
        if (results[1].status === 'fulfilled') invitations = results[1].value.filter((invite) => invite.organization_id === orgId)
        else errors.push(message(results[1].reason))
      } else if (access.workspace_id) {
        try {
          workspaceMembers = (await orgClient.listWorkspaceMembers(orgId, access.workspace_id, controller.signal)).filter((member) => member.organization_id === orgId && member.workspace_id === access.workspace_id && member.status === 'active' && member.role === 'member')
        } catch (err) { errors.push(message(err)) }
      }
      if (!valid()) return
      setSnapshot({ key, access, members, invitations, workspaces, workspaceMembers })
      setManagedWorkspaceId((previous) => access.role === 'admin' && workspaces.some((ws) => ws.id === previous) ? previous : null)
      if (errors.length) setFailure({ key, message: errors.join(' ') })
    } catch (err) {
      if (!valid()) return
      setSnapshot(null)
      setFailure({ key, message: message(err) })
    } finally {
      if (valid()) setContextLoading(false)
    }
  }, [identity])

  useEffect(() => {
    if (authLoading) return
    generation.current += 1
    orgRequest.current += 1
    contextRequest.current += 1
    contextController.current?.abort()
    setSnapshot(null)
    setManagedWorkspaceId(null)
    setFailure(null)
    setContextLoading(false)
    if (!identity) {
      setOrgList(null)
      setCurrentOrgId(null)
      setOrgsLoading(false)
      clearSelection()
    } else { void refreshOrganizations() }
    return () => { orgRequest.current += 1; contextRequest.current += 1; contextController.current?.abort() }
  }, [identity, authLoading, refreshOrganizations])

  useEffect(() => {
    if (currentOrg && identity) void loadContext(currentOrg.id)
    return () => { contextRequest.current += 1; contextController.current?.abort() }
  }, [identity, currentOrg?.id, loadContext])

  const access = data?.access ?? null
  const workspaces = data?.workspaces ?? []
  const currentWorkspace = access?.environment === 'employee' ? workspaces.find((ws) => ws.id === access.workspace_id) ?? null : null
  useEffect(() => {
    if (identity && orgList?.identity === identity) saveSelection({ organizationId: currentOrgId, workspaceId: currentWorkspace?.id ?? null })
  }, [identity, orgList?.identity, currentOrgId, currentWorkspace?.id])

  async function mutate<T>(orgId: string, operation: () => Promise<T>, reloadOrganizations = false): Promise<T> {
    const key = latest.current
    const started = generation.current
    const result = await operation()
    if (key !== latest.current || started !== generation.current || key !== `${identity}:${orgId}`) return result
    if (reloadOrganizations) await refreshOrganizations()
    else await loadContext(orgId)
    return result
  }

  const accessLoading = !!identity && ((!orgList && !failure) || (orgsLoading && orgList?.identity !== identity) || (!!currentOrg && !data && !failure))
  const loading = orgsLoading || contextLoading || accessLoading
  const value: OrgState = {
    organizations, currentOrg, currentOrgId: currentOrg?.id ?? null, access, accessLoading,
    members: data?.members ?? [], invitations: data?.invitations ?? [], workspaces,
    currentWorkspace, currentWorkspaceId: currentWorkspace?.id ?? null, managedWorkspaceId,
    workspaceMembers: data?.workspaceMembers ?? [], workspaceMembersLoading: contextLoading,
    loading, orgsLoading, membersLoading: contextLoading, invitationsLoading: contextLoading, workspacesLoading: contextLoading,
    error: failure?.key === contextKey ? failure.message : null,
    refreshOrganizations: () => refreshOrganizations(), refreshAccess: async () => { await refreshOrganizations(); if (currentOrg) await loadContext(currentOrg.id) },
    selectOrganization: (id) => { if (id === null || organizations.some((org) => org.id === id)) selectOrganization(id) },
    selectManagedWorkspace: (id) => { if (access?.role === 'admin' && (id === null || workspaces.some((ws) => ws.id === id))) setManagedWorkspaceId(id) },
    createOrganization: async (input) => {
      const key = latest.current
      const started = generation.current
      const created = await orgClient.createOrg(input)
      if (key === latest.current && started === generation.current) await refreshOrganizations(created.id)
      return created
    },
    updateOrganization: (id, input) => mutate(id, () => orgClient.updateOrg(id, input), true),
    deleteOrganization: (id) => mutate(id, () => orgClient.deleteOrg(id), true),
    loadMembers: loadContext, loadInvitations: loadContext, loadWorkspaces: loadContext,
    addMember: async (orgId, input) => { await mutate(orgId, () => orgClient.addMember(orgId, input)) },
    updateMember: async (orgId, userId, input) => { await mutate(orgId, () => orgClient.updateMemberRole(orgId, userId, input)) },
    removeMember: async (orgId, userId) => { await mutate(orgId, () => orgClient.removeMember(orgId, userId)) },
    transferAdmin: async (orgId, userId) => { await mutate(orgId, () => orgClient.transferAdmin(orgId, userId), true) },
    createInvitation: (orgId, input) => mutate(orgId, () => orgClient.createInvitation(orgId, { ...input, role: 'member' })),
    cancelInvitation: async (orgId, inviteId) => { await mutate(orgId, () => orgClient.cancelInvitation(orgId, inviteId)) },
    acceptInvitation: async (token) => {
      const key = latest.current
      const started = generation.current
      const accepted = await orgClient.acceptInvitation({ token })
      if (key === latest.current && started === generation.current) await refreshOrganizations(accepted.organization_id)
      return accepted
    },
    createWorkspace: (orgId, input) => mutate(orgId, () => orgClient.createWorkspace(orgId, input)),
    updateWorkspace: (id, input) => mutate(currentOrgId!, () => orgClient.updateWorkspace(id, input)),
  }
  return <OrgContext.Provider value={value}>{children}</OrgContext.Provider>
}
