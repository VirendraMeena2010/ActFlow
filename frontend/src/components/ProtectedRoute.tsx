import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'

export function ProtectedRoute({ children, environment, workspaceRequired = false }: { children: React.ReactNode; environment?: 'admin' | 'employee'; workspaceRequired?: boolean }) {
  const auth = useAuth()
  const location = useLocation()
  if (auth.loading) return <p role="status">Restoring your session...</p>
  if (!auth.user && auth.error && localStorage.getItem('actflow_token')) return <section className="card stack"><h1>Session unavailable</h1><p className="alert" role="alert">{auth.error}</p><div className="inline-actions"><button className="btn" type="button" onClick={auth.retryRestore}>Retry session restoration</button><button className="btn btn-secondary" type="button" onClick={auth.logout}>Sign out locally</button></div></section>
  if (!auth.user) return <Navigate to="/login" replace state={{ returnTo: location.pathname === '/invitations/accept' ? `${location.pathname}${location.search}` : '/start' }} />
  if (environment) return <EnvironmentRoute environment={environment} workspaceRequired={workspaceRequired}>{children}</EnvironmentRoute>
  return <>{children}</>
}

function EnvironmentRoute({ children, environment, workspaceRequired }: { children: React.ReactNode; environment: 'admin' | 'employee'; workspaceRequired: boolean }) {
  const org = useOrg()
  if (org.accessLoading || (org.orgsLoading && !org.access)) return <p role="status">Loading organization access...</p>
  if (org.error && !org.access) return <section className="card stack"><h1>Organization unavailable</h1><p className="alert" role="alert">{org.error}</p><button className="btn" type="button" onClick={() => void org.refreshAccess()}>Retry organization access</button></section>
  if (!org.access) return <Navigate to="/onboarding" replace />
  if (org.access.environment !== environment) return <Navigate to={org.access.environment === 'admin' ? '/admin' : '/employee'} replace />
  if (workspaceRequired && !org.currentWorkspace) return <Navigate to="/employee" replace />
  return <>{children}</>
}

export function EnvironmentDestination() {
  const org = useOrg()
  if (org.accessLoading || org.orgsLoading) return <p role="status">Loading organization access...</p>
  if (org.error && !org.access) return <section className="card stack"><h1>Organization unavailable</h1><p className="alert" role="alert">{org.error}</p><button className="btn" type="button" onClick={() => void org.refreshAccess()}>Retry organization access</button></section>
  return <Navigate to={org.access?.environment === 'admin' ? '/admin' : org.access ? '/daily' : '/onboarding'} replace />
}
