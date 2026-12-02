import { Component, type ReactNode } from 'react'

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() { return { failed: true } }

  render() {
    if (this.state.failed) return <section className="page-section card stack"><h1>This view could not be displayed</h1><p className="alert" role="alert">An unexpected interface error occurred. Reload to restore authorized server state. No action is assumed to have succeeded.</p><div><button type="button" className="btn" onClick={() => window.location.reload()}>Reload ActFlow</button></div></section>
    return this.props.children
  }
}
