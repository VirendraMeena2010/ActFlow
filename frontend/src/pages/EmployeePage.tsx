import { Link } from 'react-router-dom'
import { WorkspaceCreateForm } from '../components/WorkspaceCreateForm'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'

export function EmployeePage() {
  const org = useOrg()
  const auth = useAuth()
  const workspace = org.currentWorkspace
  return (
    <section className="page-section stack" aria-labelledby="employee-heading">
      <div className="af-page-header">
        <p className="eyebrow">Employee environment</p>
        <h1 id="employee-heading">Your workspace</h1>
        <p className="muted">{org.currentOrg?.name}. Daily operations and General Assistant use the same assigned workspace, with independent conversation histories.</p>
      </div>
      {org.error ? <p className="alert" role="alert">{org.error}</p> : null}
      <section className="card stack">
        <h2>{workspace?.name || (workspace ? 'Assigned workspace' : 'Awaiting workspace assignment')}</h2>
        {workspace ? (
          <>
            <p className="meta">{workspace.timezone} / {workspace.status}. Assignment is managed by your organization Admin.</p>
            <div className="inline-actions">
              <Link className="btn" to="/daily">Open Daily Workspace</Link>
              <Link className="btn btn-secondary" to="/assistant">Open General Assistant</Link>
              <Link className="btn btn-secondary" to="/work">Tasks and commitments</Link>
              <Link className="btn btn-secondary" to="/memory">Memory</Link>
            </div>
          </>
        ) : (
          <p className="muted">You are an employee of this organization but have no workspace assignment. Ask your Admin to assign one. Creating a workspace, when permitted, does not give you access to it.</p>
        )}
        <div><button type="button" className="btn btn-secondary" onClick={() => void org.refreshAccess()} disabled={org.loading}>Refresh assignment</button></div>
      </section>
      <WorkspaceCreateForm key={`${auth.user?.id}:${auth.sessionId}:${org.currentOrgId}:${org.access?.can_create_workspaces}`} />
      <p className="meta">Switch organizations in the header to load that organization&apos;s independent assignment. Employee identities cannot become Admin identities.</p>
    </section>
  )
}
