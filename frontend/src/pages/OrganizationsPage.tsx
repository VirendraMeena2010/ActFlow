import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { WorkspaceCreateForm } from '../components/WorkspaceCreateForm'
import { EmployeeCreateForm } from '../components/EmployeeCreateForm'
import { orgClient } from '../services/orgClient'
import { useOrg } from '../state/orgContext'
import { useAuth } from '../state/authContext'
import type {
  Membership,
  Organization,
  UpdateMemberRoleInput,
  Workspace,
  WorkspaceMembership,
} from '../types/api'

const errMsg = (err: unknown) => err instanceof Error ? err.message : 'Operation failed.'

type AdminSection = 'overview' | 'workspaces' | 'employees' | 'organization' | 'memory' | 'settings'

const SECTIONS: { key: AdminSection; label: string; href: string }[] = [
  { key: 'overview', label: 'Overview', href: '/admin' },
  { key: 'workspaces', label: 'Workspaces', href: '/admin/workspaces' },
  { key: 'employees', label: 'Employees', href: '/admin/employees' },
  { key: 'organization', label: 'Organization', href: '/admin/organization' },
  { key: 'memory', label: 'Memory', href: '/admin/memory' },
  { key: 'settings', label: 'Settings', href: '/admin/settings' },
]

export function OrganizationsPage() {
  const org = useOrg()
  const auth = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const pathSection = (() => {
    const match = location.pathname.match(/\/admin\/(\w+)/)
    if (match) {
      const key = match[1] as AdminSection
      if (SECTIONS.some((s) => s.key === key)) return key
    }
    return 'overview'
  })()
  const [section, setSection] = useState<AdminSection>(pathSection)
  useEffect(() => {
    const current = (() => {
      const match = location.pathname.match(/\/admin\/(\w+)/)
      if (match) {
        const key = match[1] as AdminSection
        if (SECTIONS.some((s) => s.key === key)) return key
      }
      return 'overview'
    })()
    if (current !== section) setSection(current)
  }, [location.pathname, section])
  if (!org.currentOrg || org.access?.environment !== 'admin') return null
  return (
    <AdminShell
      key={`${auth.user?.id}:${auth.sessionId}:${org.currentOrg.id}:${org.currentOrg.status}`}
      organization={org.currentOrg}
      section={section}
      setSection={setSection}
      navigate={navigate}
    />
  )
}

function AdminShell({ organization, section, setSection, navigate }: { organization: Organization; section: AdminSection; setSection: (s: AdminSection) => void; navigate: (to: string) => void }) {
  const org = useOrg()
  const employees = org.members.filter((member) => member.role === 'member')
  const activeWorkspaces = org.workspaces.filter((ws) => ws.status === 'active')
  return (
    <section className="page-section stack admin-portal" aria-labelledby="admin-heading">
      <div className="admin-shell">
        <nav className="admin-sidebar" aria-label="Admin Portal navigation">
          <div className="admin-org-label">{organization.name}</div>
          {SECTIONS.map((item) => (
            <Link
              key={item.key}
              className={`admin-nav-link${section === item.key ? ' active' : ''}`}
              to={item.href}
              onClick={() => { setSection(item.key); navigate(item.href) }}
              aria-current={section === item.key ? 'page' : undefined}
            >
              {item.label}
            </Link>
          ))}
          <div className="admin-nav-divider" />
          <Link className="admin-nav-link" to="/admin/audit">Audit history</Link>
          <button className="admin-nav-link" type="button" onClick={() => void org.refreshAccess()} disabled={org.loading}>Refresh organization</button>
        </nav>
        <main className="admin-main">
          <div className="af-page-header">
            <p className="eyebrow">Admin Portal</p>
            <h1 id="admin-heading">{organization.name}</h1>
            <p className="muted">Organization management, not an employee workspace. Admins have no workspace assignment and do not access employee conversations or work.</p>
          </div>
          {org.error ? <p className="alert" role="alert">{org.error}</p> : null}
          {section === 'overview' && <AdminOverview organization={organization} employees={employees} workspaces={activeWorkspaces} org={org} />}
          {section === 'workspaces' && <AdminWorkspaces orgId={organization.id} org={org} />}
          {section === 'employees' && <AdminEmployees orgId={organization.id} employees={employees} workspaces={activeWorkspaces} org={org} />}
          {section === 'organization' && <AdminOrganization organization={organization} org={org} />}
          {section === 'memory' && <AdminMemoryLink />}
          {section === 'settings' && <AdminSettings organization={organization} org={org} />}
        </main>
      </div>
    </section>
  )
}

function AdminOverview({ organization, employees, workspaces, org }: { organization: Organization; employees: Membership[]; workspaces: Workspace[]; org: ReturnType<typeof useOrg> }) {
  const activeEmployees = employees.filter((member) => member.status === 'active').length
  return (
    <section className="card stack" aria-label="Organization overview">
      <div className="af-page-header">
        <p className="eyebrow">Organization overview</p>
        <h2>Organization overview</h2>
      </div>
      <dl className="work-metadata">
        <dt>Slug</dt><dd>{organization.slug}</dd>
        <dt>Timezone</dt><dd>{organization.timezone}</dd>
        <dt>Employees</dt><dd>{activeEmployees} active / {employees.length} listed</dd>
        <dt>Workspaces</dt><dd>{workspaces.length}</dd>
        <dt>Invitations</dt><dd>{org.invitations.filter((invite) => invite.status === 'pending').length} pending</dd>
      </dl>
      <p className="meta">Admins have no workspace assignment and do not access employee conversations or work.</p>
    </section>
  )
}

function AdminWorkspaces({ orgId, org }: { orgId: string; org: ReturnType<typeof useOrg> }) {
  const [selectedWorkspace, setSelectedWorkspace] = useState<string | null>(null)
  return (
    <section className="card stack" aria-label="Workspaces">
      <div className="af-page-header">
        <p className="eyebrow">Workspaces</p>
        <h2>Workspaces</h2>
      </div>
      <p className="meta">Workspaces are Admin-managed. Creation does not assign any employee; an Admin must explicitly assign each employee to exactly one workspace.</p>
      {org.workspaces.length > 0 ? (
        <>
          <label>Workspace settings<select value={selectedWorkspace ?? ''} onChange={(event) => setSelectedWorkspace(event.target.value || null)}><option value="">Choose a workspace</option>{org.workspaces.map((ws) => <option key={ws.id} value={ws.id}>{ws.name || ws.id}</option>)}</select></label>
          {selectedWorkspace && <WorkspaceSettings orgId={orgId} workspaceId={selectedWorkspace} />}
        </>
      ) : (
        <p className="muted">No workspaces yet. Create one below.</p>
      )}
      <WorkspaceCreateForm key={`${orgId}:${org.workspaces.length}`} />
    </section>
  )
}

function AdminEmployees({ orgId, employees, workspaces, org }: { orgId: string; employees: Membership[]; workspaces: Workspace[]; org: ReturnType<typeof useOrg> }) {
  return (
    <section className="card stack" aria-label="Employees">
      <div className="af-page-header">
        <p className="eyebrow">Employees</p>
        <h2>Employees</h2>
      </div>
      <p className="meta">Employees are created by the Admin and belong to exactly one workspace in this organization. Employees cannot sign up, join another organization, or switch workspaces.</p>
      <div className="inline-actions"><Link className="btn btn-secondary" to="/admin/employees">Manage employees</Link></div>
      <EmployeeList orgId={orgId} employees={employees} org={org} />
      <WorkspaceAssignment orgId={orgId} employees={employees} workspaces={workspaces} org={org} />
      <EmployeeCreateForm orgId={orgId} key={`${orgId}:${employees.length}:${workspaces.length}`} />
    </section>
  )
}

function EmployeeList({ orgId, employees, org }: { orgId: string; employees: Membership[]; org: ReturnType<typeof useOrg> }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const mounted = useRef(false)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  async function run(operation: () => Promise<unknown>, confirmation: string) {
    if (busy || org.loading) return
    setBusy(true); setError(null); setSuccess(null)
    try { await operation(); if (mounted.current) setSuccess(confirmation) }
    catch (err) { if (mounted.current) setError(errMsg(err)) }
    finally { if (mounted.current) setBusy(false) }
  }
  async function handleUpdate(member: Membership, updates: UpdateMemberRoleInput) {
    await run(async () => { await org.updateMember(orgId, member.user_id, updates) }, 'Employee updated.')
  }
  async function handleRemove(memberId: string) {
    if (!window.confirm(`Remove ${memberId} from the organization?`)) return
    await run(async () => { await org.removeMember(orgId, memberId) }, 'Employee removed.')
  }
  return (
    <section className="card stack" aria-label="Employee management">
      <div className="af-page-header">
        <p className="eyebrow">Employee management</p>
        <h2>Employee management</h2>
      </div>
      {error ? <p className="alert" role="alert">{error}</p> : null}
      {success ? <p className="success" role="status">{success}</p> : null}
      <table className="work-list">
        <thead>
          <tr><th>Employee</th><th>Position</th><th>Status</th><th>Actions</th></tr>
        </thead>
        <tbody>
          {employees.map((member) => (
            <tr key={member.user_id} data-testid={`member-${member.user_id}`}>
              <td>{member.user_id}</td>
              <td>{member.position ?? '—'}</td>
              <td>{member.status}</td>
              <td>
                <div className="inline-actions">
                  {member.status === 'active' ? (
                    <button className="btn btn-secondary btn-sm" type="button" disabled={busy} onClick={() => void handleUpdate(member, { status: 'inactive' })}>Deactivate employee</button>
                  ) : (
                    <button className="btn btn-secondary btn-sm" type="button" disabled={busy} onClick={() => void handleUpdate(member, { status: 'active' })}>Reactivate employee</button>
                  )}
                  {!member.can_create_workspaces ? (
                    <button className="btn btn-secondary btn-sm" type="button" disabled={busy} onClick={() => void handleUpdate(member, { can_create_workspaces: true })}>Grant workspace creation</button>
                  ) : (
                    <button className="btn btn-secondary btn-sm" type="button" disabled={busy} onClick={() => void handleUpdate(member, { can_create_workspaces: false })}>Revoke workspace creation</button>
                  )}
                  {member.status === 'active' ? (
                    <button className="btn btn-secondary btn-sm" type="button" disabled={busy} onClick={() => void handleRemove(member.user_id)}>Remove employee</button>
                  ) : null}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

function WorkspaceAssignment({ orgId, employees, workspaces, org }: { orgId: string; employees: Membership[]; workspaces: Workspace[]; org: ReturnType<typeof useOrg> }) {
  const [userId, setUserId] = useState('')
  const [workspaceId, setWorkspaceId] = useState('')
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ key: string; assignments: WorkspaceMembership[]; error: string | null } | null>(null)
  const [busy, setBusy] = useState(false)
  const [success, setSuccess] = useState<string | null>(null)
  const key = `${orgId}:${userId}:${revision}:${employees.find((member) => member.user_id === userId)?.status}`
  const latest = useRef(key)
  latest.current = key
  const current = result?.key === key ? result : null
  const assigned = current?.assignments.find((assignment) => assignment.status === 'active') ?? null
  useEffect(() => {
    latest.current = key
    setWorkspaceId(''); setBusy(false)
    if (!userId) return
    if (!employees.some((member) => member.user_id === userId && member.status === 'active')) { setUserId(''); return }
    const controller = new AbortController()
    orgClient.userWorkspaceMemberships(orgId, userId, controller.signal).then((assignments) => {
      if (!controller.signal.aborted) setResult({ key, assignments: assignments.filter((entry) => entry.organization_id === orgId && entry.user_id === userId), error: null })
    }).catch((err) => { if (!controller.signal.aborted) setResult({ key, assignments: [], error: errMsg(err) }) })
    return () => { controller.abort(); if (latest.current === key) latest.current = '' }
  }, [orgId, userId, key])
  useEffect(() => { setSuccess(null) }, [orgId, userId])
  async function act(action: 'assign' | 'remove') {
    if (busy || !current || current.error || !userId || !employees.some((member) => member.user_id === userId && member.status === 'active')) return
    const target = action === 'remove' ? assigned?.workspace_id : workspaceId
    if (!target || !window.confirm(action === 'remove' ? `Remove ${userId} from workspace ${target}? They will have no assigned workspace.` : `${assigned ? 'Reassign' : 'Assign'} ${userId} to workspace ${target}?${assigned ? ' The old assignment is replaced, not added to.' : ''}`)) return
    const captured = key
    setBusy(true)
    try {
      if (action === 'remove') await orgClient.removeWorkspaceMember(orgId, target, userId)
      else if (assigned) await orgClient.reassignWorkspace(orgId, target, userId)
      else await orgClient.assignWorkspace(orgId, target, userId)
      if (latest.current !== captured) return
      setSuccess(action === 'remove' ? 'Workspace assignment removed.' : 'Workspace assignment saved explicitly.')
      setRevision((value) => value + 1)
    } catch (err) { if (latest.current === captured) setResult({ key, assignments: current.assignments, error: errMsg(err) }) }
    finally { if (latest.current === captured) setBusy(false) }
  }
  return (
    <section className="card stack" aria-label="Workspace assignment">
      <div className="af-page-header">
        <p className="eyebrow">Workspace assignment</p>
        <h2>Workspace assignment</h2>
      </div>
      <p className="meta">An employee has zero or one assigned workspace in this organization. Assignment, reassignment and removal are explicit Admin actions.</p>
      <label>Employee to assign<select value={userId} onChange={(event) => setUserId(event.target.value)} disabled={busy}><option value="">Choose an active employee</option>{employees.filter((member) => member.status === 'active').map((member) => <option key={member.user_id} value={member.user_id}>{member.user_id}</option>)}</select></label>
      {userId && !current ? <p role="status">Loading employee assignment...</p> : null}
      {current?.error ? <p className="alert" role="alert">{current.error}</p> : null}
      {userId && current ? (
        <>
          <p className="meta">Current assignment: {assigned ? org.workspaces.find((ws) => ws.id === assigned.workspace_id)?.name || assigned.workspace_id : 'None'}.</p>
          <label>Assignment target workspace<select value={workspaceId} onChange={(event) => setWorkspaceId(event.target.value)} disabled={busy}><option value="">Choose target explicitly</option>{workspaces.filter((ws) => ws.status === 'active').map((ws) => <option key={ws.id} value={ws.id}>{ws.name || ws.id}</option>)}</select></label>
          <div className="inline-actions">
            <button className="btn" type="button" disabled={busy || !!current.error || !workspaceId || workspaceId === assigned?.workspace_id} onClick={() => void act('assign')}>{assigned ? 'Reassign employee' : 'Assign employee'}</button>
            {assigned ? <button className="btn btn-secondary" type="button" disabled={busy || !!current.error} onClick={() => void act('remove')}>Remove workspace assignment</button> : null}
            <button className="btn btn-secondary" type="button" disabled={busy} onClick={() => setRevision((value) => value + 1)}>Refresh employee assignment</button>
          </div>
        </>
      ) : null}
      {success ? <p className="success" role="status">{success}</p> : null}
    </section>
  )
}

function WorkspaceSettings({ orgId, workspaceId }: { orgId: string; workspaceId: string }) {
  const org = useOrg()
  const [workspace, setWorkspace] = useState<Workspace | null>(null)
  const [name, setName] = useState('')
  const [timezone, setTimezone] = useState('')
  const [status, setStatus] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const mounted = useRef(false)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  useEffect(() => {
    const controller = new AbortController()
    orgClient.getAdminWorkspace(orgId, workspaceId, controller.signal).then((result) => {
      if (!controller.signal.aborted && result.organization_id === orgId && result.id === workspaceId) setWorkspace(result)
    }).catch((err) => { if (!controller.signal.aborted) setError(errMsg(err)) })
    return () => controller.abort()
  }, [orgId, workspaceId, revision])
  async function update(event: React.FormEvent) {
    event.preventDefault()
    if (busy) return
    if (status === 'archived' && !window.confirm(`Archive workspace ${workspace?.name || workspaceId}? New operational writes will be unavailable there.`)) return
    setBusy(true); setError(null)
    try {
      const saved = await org.updateWorkspace(workspaceId, { ...(name.trim() ? { name: name.trim() } : {}), ...(timezone.trim() ? { timezone: timezone.trim() } : {}), ...(status ? { status } : {}) })
      if (mounted.current) { setWorkspace(saved); setName(''); setTimezone(''); setStatus('') }
    } catch (err) { if (mounted.current) setError(errMsg(err)) }
    finally { if (mounted.current) setBusy(false) }
  }
  return (
    <section className="card stack" aria-label="Workspace metadata">
      <div className="af-page-header">
        <p className="eyebrow">Workspace settings</p>
        <h2>Workspace settings</h2>
      </div>
      {error ? <p className="alert" role="alert">{error}</p> : null}
      {!workspace ? (
        <>
          <p role="status">Loading Admin workspace metadata...</p>
          <button className="btn btn-secondary" type="button" onClick={() => setRevision((value) => value + 1)}>Retry workspace metadata</button>
        </>
      ) : (
        <>
          <p className="meta">{workspace.name || workspace.id} / {workspace.status}. Metadata access is not employee membership.</p>
          <form className="form-row" onSubmit={update}>
            <label>New workspace display name<input value={name} onChange={(event) => setName(event.target.value)} placeholder={workspace.name || ''} maxLength={255} /></label>
            <label>New workspace timezone<input value={timezone} onChange={(event) => setTimezone(event.target.value)} placeholder={workspace.timezone} maxLength={64} /></label>
            <label>Workspace status<select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">Unchanged ({workspace.status})</option><option value="active">Active</option><option value="archived">Archived</option></select></label>
            <button type="submit" disabled={busy || (!name.trim() && !timezone.trim() && !status)}>Update workspace</button>
          </form>
        </>
      )}
    </section>
  )
}

function AdminOrganization({ organization, org }: { organization: Organization; org: ReturnType<typeof useOrg> }) {
  const [name, setName] = useState('')
  const [timezone, setTimezone] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)
  const mounted = useRef(false)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  async function runOrg(event: React.FormEvent) {
    event.preventDefault()
    if (busy || org.loading) return
    setBusy(true); setError(null); setSuccess(null)
    try {
      await org.updateOrganization(organization.id, { ...(name.trim() ? { name: name.trim() } : {}), ...(timezone.trim() ? { timezone: timezone.trim() } : {}) })
      if (mounted.current) { setName(''); setTimezone(''); setSuccess('Organization updated.') }
    } catch (err) { if (mounted.current) setError(errMsg(err)) }
    finally { if (mounted.current) setBusy(false) }
  }
  return (
    <section className="card stack" aria-label="Organization settings">
      <div className="af-page-header">
        <p className="eyebrow">Organization settings</p>
        <h2>Organization settings</h2>
      </div>
      {error ? <p className="alert" role="alert">{error}</p> : null}
      {success ? <p className="success" role="status">{success}</p> : null}
      <form className="form-row" onSubmit={runOrg}>
        <label>New organization name<input value={name} onChange={(event) => setName(event.target.value)} placeholder={organization.name} maxLength={255} /></label>
        <label>Timezone<input value={timezone} onChange={(event) => setTimezone(event.target.value)} placeholder={organization.timezone} maxLength={64} /></label>
        <button type="submit" disabled={busy || (!name.trim() && !timezone.trim())}>{busy ? 'Updating...' : 'Update organization'}</button>
      </form>
    </section>
  )
}

function AdminMemoryLink() {
  return (
    <section className="card stack" aria-label="Organization memory">
      <div className="af-page-header">
        <p className="eyebrow">Organization memory</p>
        <h2>Organization memory</h2>
      </div>
      <p className="meta">Manage shared business memory for this organization.</p>
      <div className="inline-actions"><Link className="btn" to="/admin/memory">Open memory management</Link></div>
    </section>
  )
}

function AdminSettings({ organization, org }: { organization: Organization; org: ReturnType<typeof useOrg> }) {
  const [selectedOrgId, setSelectedOrgId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState<string | null>(null)

  async function switchOrganization(event: React.FormEvent) {
    event.preventDefault()
    if (!selectedOrgId || selectedOrgId === organization.id || busy) return
    setBusy(true); setError(null); setSuccess(null)
    try {
      await org.selectOrganization(selectedOrgId)
      if (selectedOrgId) setSuccess('Switched organization.')
    } catch (err) { setError(err instanceof Error ? err.message : 'Organization switch failed.') }
    finally { setBusy(false) }
  }

  return (
    <section className="card stack" aria-label="Admin settings">
      <div className="af-page-header">
        <p className="eyebrow">Admin settings</p>
        <h2>Admin settings</h2>
      </div>

      <section className="card stack" aria-label="Account and security">
        <h3>Account &amp; Security</h3>
        <p className="meta">Admin account and session settings.</p>
        <div className="inline-actions"><Link className="btn btn-secondary" to="/change-password">Change password</Link></div>
      </section>

      <section className="card stack" aria-label="Organization management">
        <h3>Organization</h3>
        <p className="meta">Current organization: {organization.name}</p>

        <form className="form-row" onSubmit={switchOrganization}>
          <label>Change organization<select value={selectedOrgId ?? ''} onChange={(event) => setSelectedOrgId(event.target.value || null)} disabled={busy}><option value="">Choose organization</option>{org.organizations.filter((o) => o.id !== organization.id).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select></label>
          <button type="submit" disabled={busy || !selectedOrgId}>{busy ? 'Switching...' : 'Switch organization'}</button>
        </form>
        {error ? <p className="alert" role="alert">{error}</p> : null}
        {success ? <p className="success" role="status">{success}</p> : null}

        <div className="inline-actions"><Link className="btn btn-secondary" to="/onboarding">Create another organization</Link></div>
        <p className="meta">An Admin can manage multiple organizations using the same Admin identity. Each organization maintains its own employees, workspaces, and memory. Creating another organization does not modify this organization.</p>
      </section>
    </section>
  )
}
