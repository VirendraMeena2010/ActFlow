import { BrowserRouter, Link, NavLink, Outlet, Route, Routes } from 'react-router-dom'

import { EnvironmentDestination, ProtectedRoute } from './components/ProtectedRoute'
import { ErrorBoundary } from './components/ErrorBoundary'
import { BrandMark } from './components/BrandMark'
import { NavIcon } from './components/NavIcon'
import { EmployeePage } from './pages/EmployeePage'
import { OnboardingPage } from './pages/OnboardingPage'
import { AuditPage } from './pages/AuditPage'
import { LoginPage } from './pages/LoginPage'
import { RegisterPage } from './pages/RegisterPage'
import { PasswordChangePage } from './pages/PasswordChangePage'
import { DailyWorkspacePage } from './pages/DailyWorkspacePage'
import { HomePage } from './pages/HomePage'
import { GeneralAssistantPage } from './pages/GeneralAssistantPage'
import { OrganizationsPage } from './pages/OrganizationsPage'
import { MemoryPage } from './pages/MemoryPage'
import { OAuthCallbackPage } from './pages/OAuthCallbackPage'
import { WorkPage } from './pages/WorkPage'
import { ApprovalsPage } from './pages/ApprovalsPage'
import { NotificationPanel } from './features/notifications/NotificationPanel'
import { AuthProvider } from './state/authProvider'
import { OrgProvider } from './state/orgProvider'
import { useAuth } from './state/authContext'
import { useOrg } from './state/orgContext'

import './index.css'

function AppHeader() {
  const { user, logout, error } = useAuth()
  const org = useOrg()
  const orgLabel = org.currentOrg ? ` · ${org.currentOrg.name}` : ''
  const isEmployee = org.access?.environment === 'employee'

  const employeeNav = (
    <>
      <NavLink to="/employee" end className="nav-link"><NavIcon name="home" />My workspace</NavLink>
      <NavLink to="/daily" className="nav-link"><NavIcon name="daily" />Daily Workspace</NavLink>
      <NavLink to="/assistant" className="nav-link"><NavIcon name="assistant" />Assistant</NavLink>
      <NavLink to="/memory" className="nav-link"><NavIcon name="memory" />Memory</NavLink>
      <NavLink to="/work" className="nav-link"><NavIcon name="work" />Work</NavLink>
      <NavLink to="/approvals" className="nav-link">Approvals</NavLink>
    </>
  )

  const signOut = user ? (
    <div className="app-header-actions">
      {isEmployee ? <NotificationPanel organizationId={org.currentOrgId} /> : null}
      <button type="button" className="sign-out" onClick={logout}>Sign out</button>
    </div>
  ) : error && localStorage.getItem('actflow_token') ? (
    <div className="app-header-actions"><button type="button" className="sign-out" onClick={logout}>Sign out locally</button></div>
  ) : null

  return (
    <header className="app-header">
      <div className="app-header-brand">
        <NavLink className="brand" to="/">
          <BrandMark />ActFlow{orgLabel}
        </NavLink>
      </div>
      <nav aria-label="Primary navigation" className="app-header-nav">
        {user ? (
          <>
            {isEmployee ? employeeNav : null}
          </>
        ) : (
          <>
            <NavLink to="/login" className="nav-link">Sign in</NavLink>
            <NavLink to="/register" className="nav-link">Register</NavLink>
          </>
        )}
      </nav>
      {signOut}
    </header>
  )
}

function AppLayout() {
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <AppHeader />
      <main className="app-content" id="main-content" tabIndex={-1}>
        <ErrorBoundary><Outlet /></ErrorBoundary>
      </main>
    </div>
  )
}

function App() {
  return (
    <AuthProvider>
      <OrgProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<ErrorBoundary><HomePage /></ErrorBoundary>} />
            <Route path="/login" element={<ErrorBoundary><LoginPage /></ErrorBoundary>} />
            <Route path="/register" element={<ErrorBoundary><RegisterPage /></ErrorBoundary>} />
            <Route element={<AppLayout />}>
              <Route path="/start" element={<ProtectedRoute><EnvironmentDestination /></ProtectedRoute>} />
              <Route path="/change-password" element={<ProtectedRoute><PasswordChangePage /></ProtectedRoute>} />
              <Route path="/onboarding" element={<ProtectedRoute><OnboardingPage /></ProtectedRoute>} />
              <Route path="/admin" element={<ProtectedRoute environment="admin"><OrganizationsPage /></ProtectedRoute>} />
              <Route path="/admin/overview" element={<ProtectedRoute environment="admin"><OrganizationsPage /></ProtectedRoute>} />
              <Route path="/admin/workspaces" element={<ProtectedRoute environment="admin"><OrganizationsPage /></ProtectedRoute>} />
              <Route path="/admin/employees" element={<ProtectedRoute environment="admin"><OrganizationsPage /></ProtectedRoute>} />
              <Route path="/admin/organization" element={<ProtectedRoute environment="admin"><OrganizationsPage /></ProtectedRoute>} />
              <Route path="/admin/settings" element={<ProtectedRoute environment="admin"><OrganizationsPage /></ProtectedRoute>} />
              <Route path="/admin/memory" element={<ProtectedRoute environment="admin"><MemoryPage /></ProtectedRoute>} />
              <Route path="/admin/audit" element={<ProtectedRoute environment="admin"><AuditPage /></ProtectedRoute>} />
              <Route path="/employee" element={<ProtectedRoute environment="employee"><EmployeePage /></ProtectedRoute>} />
                <Route
                  path="/daily"
                  element={
                    <ProtectedRoute environment="employee" workspaceRequired>
                      <DailyWorkspacePage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/assistant"
                  element={
                    <ProtectedRoute environment="employee" workspaceRequired>
                      <GeneralAssistantPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/memory"
                  element={
                    <ProtectedRoute environment="employee" workspaceRequired>
                      <MemoryPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/work"
                  element={
                    <ProtectedRoute environment="employee" workspaceRequired>
                      <WorkPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/approvals"
                  element={
                    <ProtectedRoute environment="employee" workspaceRequired>
                      <ApprovalsPage />
                    </ProtectedRoute>
                  }
                />
                <Route
                  path="/organizations"
                  element={
                    <ProtectedRoute>
                      <EnvironmentDestination />
                    </ProtectedRoute>
                  }
                />
                <Route path="/integrations/google/callback" element={<ProtectedRoute environment="employee"><OAuthCallbackPage /></ProtectedRoute>} />
                <Route path="*" element={<section className="page-section stack"><h1>Page not found</h1><p className="muted">This ActFlow route does not exist.</p><div><Link className="btn" to="/start">Return to your environment</Link></div></section>} />
            </Route>
          </Routes>
        </BrowserRouter>
      </OrgProvider>
    </AuthProvider>
  )
}

export default App
