import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { ApiRequestError } from '../services/api'
import { actionClient } from '../services/actionClient'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'
import type { ActionProposal, ActionStatus } from '../types/actions'
import { ACTION_STATUS_LABELS } from '../types/actions'
import type { Organization, Workspace } from '../types/api'

const PAGE_SIZE = 50
const STATUS_FILTERS: { value: ActionStatus | ''; label: string }[] = [
  { value: '', label: 'All' },
  { value: 'pending', label: 'Pending' },
  { value: 'approved', label: 'Approved' },
  { value: 'completed', label: 'Completed' },
  { value: 'failed', label: 'Failed' },
  { value: 'uncertain', label: 'Uncertain' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'expired', label: 'Expired' },
]
const ACTION_LABELS: Record<string, string> = {
  'gmail.send_email': 'Send email',
  'gmail.create_draft': 'Create email draft',
  'calendar.create_event': 'Create calendar event',
  'calendar.update_event': 'Update calendar event',
  'calendar.cancel_event': 'Cancel calendar event',
}
const EMAIL_PARAMETER_LABELS: Record<string, string> = { to: 'To', cc: 'CC', bcc: 'BCC', reply_to_message_id: 'Reply to message', thread_id: 'Thread' }

type ReviewOperation = 'approve' | 'reject' | 'execute'
type Confirmation = { proposalId: string; operation: ReviewOperation; version: number }
type RefreshContext = { proposalId: string; operation: ReviewOperation; stale: boolean }

function errorMessage(error: unknown): string {
  if (error instanceof ApiRequestError || error instanceof Error) return error.message
  return 'The proposal could not be updated. Please try again.'
}

function isVersionConflict(error: unknown): boolean {
  if (!(error instanceof ApiRequestError) || error.status !== 409) return false
  return error.detail.includes('stale_proposal_version') || /version mismatch/i.test(error.detail)
}

function formatTime(value: string | null): string {
  if (!value) return 'Not available'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function actionLabel(actionType: string): string {
  return ACTION_LABELS[actionType] ?? 'Unrecognized action type'
}

function parameterLabel(value: string): string {
  if (EMAIL_PARAMETER_LABELS[value]) return EMAIL_PARAMETER_LABELS[value]
  return value.replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/[_-]+/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

function ReadableValue({ value }: { value: unknown }) {
  if (value === null) return <span>Null</span>
  if (typeof value === 'string') return <span className="proposal-value">{value.length ? value : 'Empty value'}</span>
  if (typeof value === 'number' || typeof value === 'boolean') return <span>{String(value)}</span>
  if (Array.isArray(value)) {
    if (value.length === 0) return <span>Empty list</span>
    return <ol className="proposal-value-list">{value.map((item, index) => <li key={index}><ReadableValue value={item} /></li>)}</ol>
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>)
    if (entries.length === 0) return <span>Empty object</span>
    return <dl className="proposal-nested-values">{entries.map(([key, nested]) => <div key={key}><dt>{parameterLabel(key)}</dt><dd><ReadableValue value={nested} /></dd></div>)}</dl>
  }
  return <span>Unsupported value</span>
}

function ReadableFields({ title, values }: { title: string; values: Record<string, unknown> | null }) {
  if (values === null) return <p className="meta">None</p>
  const entries = Object.entries(values)
  if (entries.length === 0) return <p className="meta">No values.</p>
  return <dl className="proposal-fields" aria-label={title}>{entries.map(([key, value]) => <div key={key}><dt>{parameterLabel(key)}</dt><dd><ReadableValue value={value} /></dd></div>)}</dl>
}

export function ApprovalsPage() {
  const auth = useAuth()
  const org = useOrg()
  const workspace = org.currentWorkspace

  if (auth.loading || org.orgsLoading || org.workspacesLoading) {
    return <section className="page-section"><h1>Approvals</h1><p className="muted" role="status">Loading approvals context...</p></section>
  }

  if (!auth.user || !org.currentOrg || !workspace || org.currentOrg.status !== 'active' || workspace.status !== 'active' || workspace.organization_id !== org.currentOrg.id) {
    return <section className="page-section stack"><h1>Approvals</h1><p className="muted">Approvals require an active organization and your assigned active workspace.</p><Link className="btn" to="/employee">View assignment</Link></section>
  }

  return <ApprovalsWorkspace key={`${auth.user.id}:${org.currentOrg.id}:${workspace.id}`} organization={org.currentOrg} workspace={workspace} />
}

function ApprovalsWorkspace({ organization, workspace }: { organization: Organization; workspace: Workspace }) {
  const [status, setStatus] = useState<ActionStatus | ''>('')
  const [revision, setRevision] = useState(0)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [result, setResult] = useState<{ key: string; items: ActionProposal[]; error: string | null } | null>(null)
  const [detail, setDetail] = useState<{ key: string; proposal: ActionProposal | null; error: string | null } | null>(null)
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null)
  const [busyProposalId, setBusyProposalId] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<{ proposalId: string; kind: 'success' | 'error' | 'caution'; message: string } | null>(null)
  const [staleProposalId, setStaleProposalId] = useState<string | null>(null)
  const [reReviewRequiredId, setReReviewRequiredId] = useState<string | null>(null)
  const [refreshFailedId, setRefreshFailedId] = useState<string | null>(null)
  const [refreshContext, setRefreshContext] = useState<RefreshContext | null>(null)
  const actionRequest = useRef<AbortController | null>(null)
  const detailRequest = useRef<AbortController | null>(null)
  const refreshRequest = useRef<AbortController | null>(null)
  const mounted = useRef(false)
  const selectedIdRef = useRef(selectedId)
  const requestKeyRef = useRef('')
  const requestKey = JSON.stringify([organization.id, workspace.id, status, revision])
  const detailKey = `${requestKey}:${selectedId ?? ''}`
  const loading = result?.key !== requestKey
  const proposals = loading ? [] : result.items
  const error = loading ? null : result.error
  const detailLoading = !!selectedId && detail?.key !== detailKey
  const selected = detail?.key === detailKey ? detail.proposal : null
  const detailError = detail?.key === detailKey ? detail.error : null
  const staleMessage = selectedId && staleProposalId === selectedId ? 'This proposal changed. Review the updated parameters.' : null
  const requiresReReview = !!selectedId && reReviewRequiredId === selectedId
  const currentFeedback = selectedId && feedback?.proposalId === selectedId ? feedback : null

  useEffect(() => {
    requestKeyRef.current = requestKey
    selectedIdRef.current = selectedId
  }, [requestKey, selectedId])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      detailRequest.current?.abort()
      refreshRequest.current?.abort()
      actionRequest.current?.abort()
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    const options = { ...(status ? { status } : {}), limit: PAGE_SIZE, offset: 0 }
    actionClient.list(organization.id, options, controller.signal).then((page) => {
      if (controller.signal.aborted) return
      // Defense in depth: never render another organization's proposal, even if the API response is unexpected.
      const authorizedItems = page.items.filter((proposal) => proposal.organization_id === organization.id)
      setResult({ key: requestKey, items: authorizedItems, error: null })
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setResult({ key: requestKey, items: [], error: errorMessage(cause) })
    })
    return () => controller.abort()
  }, [organization.id, workspace.id, status, revision, requestKey])

  useEffect(() => {
    if (!selectedId) return
    const controller = new AbortController()
    detailRequest.current?.abort()
    detailRequest.current = controller
    actionClient.get(organization.id, selectedId, controller.signal).then((proposal) => {
      if (controller.signal.aborted) return
      if (proposal.organization_id !== organization.id) {
        setDetail({ key: detailKey, proposal: null, error: 'Proposal not found in this organization.' })
        return
      }
      setDetail({ key: detailKey, proposal, error: null })
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setDetail({ key: detailKey, proposal: null, error: errorMessage(cause) })
    })
    return () => {
      controller.abort()
      if (detailRequest.current === controller) detailRequest.current = null
    }
  }, [organization.id, selectedId, requestKey, detailKey])

  useEffect(() => () => {
    refreshRequest.current?.abort()
  }, [selectedId, requestKey])

  function updateProposal(updated: ActionProposal, key: string) {
    setResult((previous) => {
      if (!previous || previous.key !== key) return previous
      const matchesFilter = !status || updated.status === status
      const items = previous.items.filter((item) => item.id !== updated.id)
      return { ...previous, items: matchesFilter ? [updated, ...items] : items }
    })
    if (selectedIdRef.current === updated.id && requestKeyRef.current === key) {
      setDetail({ key: `${key}:${updated.id}`, proposal: updated, error: null })
    }
  }

  async function refreshProposal(proposalId: string, key: string, operation: ReviewOperation, stale: boolean): Promise<boolean> {
    if ((stale || operation === 'execute') && selectedIdRef.current === proposalId) {
      setReReviewRequiredId(proposalId)
      setConfirmation(null)
      setFeedback(null)
    }
    setRefreshContext({ proposalId, operation, stale })
    const controller = new AbortController()
    refreshRequest.current?.abort()
    refreshRequest.current = controller
    try {
      const latest = await actionClient.get(organization.id, proposalId, controller.signal)
      if (!mounted.current || controller.signal.aborted || requestKeyRef.current !== key || selectedIdRef.current !== proposalId) return false
      if (latest.id !== proposalId || latest.organization_id !== organization.id) {
        throw new Error('The refreshed proposal did not match the selected proposal.')
      }
      updateProposal(latest, key)
      setRefreshFailedId(null)
      if (selectedIdRef.current === proposalId) {
        setStaleProposalId(stale && operation !== 'execute' ? proposalId : null)
        const needsReview = stale && latest.status === 'pending' || operation === 'execute'
        setReReviewRequiredId(needsReview ? proposalId : null)
        setConfirmation(null)
        if (operation === 'execute') {
          const message = latest.status === 'approved'
            ? stale
              ? 'This proposal changed. Review the updated proposal before execution.'
              : 'The proposal changed. Review the updated proposal before execution.'
            : `This proposal is now ${ACTION_STATUS_LABELS[latest.status]}. Review its current status before taking further action.`
          setFeedback({ proposalId, kind: 'error', message })
        } else if (stale) {
          setFeedback(null)
        } else {
          setFeedback({ proposalId, kind: 'error', message: `This proposal is now ${ACTION_STATUS_LABELS[latest.status]}. Review its current status.` })
        }
      }
      return true
    } catch (cause) {
      if (mounted.current && !controller.signal.aborted && requestKeyRef.current === key && selectedIdRef.current === proposalId) {
        setStaleProposalId(stale && operation !== 'execute' ? proposalId : null)
        setRefreshFailedId(proposalId)
        setReReviewRequiredId(proposalId)
        setConfirmation(null)
        setRefreshContext({ proposalId, operation, stale })
        const message = operation === 'execute'
          ? `The latest proposal could not be loaded. Further action is blocked until it is refreshed. ${errorMessage(cause)}`
          : `The proposal changed, but the latest version could not be loaded. ${errorMessage(cause)}`
        setFeedback({ proposalId, kind: 'error', message })
      }
      return false
    } finally {
      if (refreshRequest.current === controller) refreshRequest.current = null
    }
  }

  async function submitDecision() {
    const proposal = selected
    const pendingConfirmation = confirmation
    if (!proposal || !pendingConfirmation || busyProposalId || actionRequest.current) return
    const eligibleStatus = pendingConfirmation.operation === 'execute' ? 'approved' : 'pending'
    if (proposal.id !== pendingConfirmation.proposalId || proposal.status !== eligibleStatus || proposal.version_number !== pendingConfirmation.version) return
    if (requiresReReview) return

    const controller = new AbortController()
    actionRequest.current = controller
    setBusyProposalId(proposal.id)
    setFeedback(null)
    try {
      if (pendingConfirmation.operation === 'approve') {
        const response = await actionClient.approve(organization.id, proposal.id, { expected_version: proposal.version_number }, controller.signal)
        if (!mounted.current || controller.signal.aborted) return
        const updated: ActionProposal = {
          ...proposal,
          status: response.status,
          approved_at: response.approved_at,
          approved_by: response.approved_by,
          approval_parameters: response.approval_parameters,
          version_number: response.version_number,
        }
        updateProposal(updated, requestKey)
        setFeedback({ proposalId: proposal.id, kind: 'success', message: 'Proposal approved. The displayed proposal parameters were bound to this approval.' })
      } else {
        if (pendingConfirmation.operation === 'reject') {
          const updated = await actionClient.reject(organization.id, proposal.id, proposal.version_number, controller.signal)
          if (!mounted.current || controller.signal.aborted) return
          updateProposal(updated, requestKey)
          setFeedback({ proposalId: proposal.id, kind: 'success', message: 'Proposal rejected.' })
        } else {
          const response = await actionClient.execute(organization.id, proposal.id, proposal.version_number, controller.signal)
          if (!mounted.current || controller.signal.aborted) return
          if (response.id !== proposal.id) throw new Error('The execution response did not match the selected proposal.')
          if (response.status !== 'completed' && response.status !== 'failed' && response.status !== 'uncertain') {
            throw new Error('The execution response did not include a terminal outcome.')
          }
          const updated: ActionProposal = {
            ...proposal,
            status: response.status,
            execution_result: response.execution_result,
            executed_at: response.executed_at,
            error_message: response.error_message,
            version_number: response.version_number,
          }
          updateProposal(updated, requestKey)
          setFeedback(response.status === 'completed'
            ? { proposalId: proposal.id, kind: 'success', message: 'The approved action completed.' }
            : response.status === 'uncertain'
              ? null
              : { proposalId: proposal.id, kind: 'error', message: response.error_message ?? 'The approved action failed.' })
        }
      }
      setConfirmation(null)
    } catch (cause) {
      if (!mounted.current || controller.signal.aborted) return
      setConfirmation(null)
      if (pendingConfirmation.operation === 'execute') {
        const stale = cause instanceof ApiRequestError && cause.status === 409 && isVersionConflict(cause)
        await refreshProposal(proposal.id, requestKey, 'execute', stale)
      } else if (cause instanceof ApiRequestError && cause.status === 409) {
        await refreshProposal(proposal.id, requestKey, pendingConfirmation.operation, isVersionConflict(cause))
      } else if (cause instanceof ApiRequestError && cause.status === 410) {
        await refreshProposal(proposal.id, requestKey, pendingConfirmation.operation, false)
      } else {
        setFeedback({ proposalId: proposal.id, kind: 'error', message: errorMessage(cause) })
      }
    } finally {
      if (actionRequest.current === controller) actionRequest.current = null
      if (mounted.current && !controller.signal.aborted) setBusyProposalId(null)
    }
  }

  function startConfirmation(operation: ReviewOperation) {
    if (!selected || busyProposalId || requiresReReview) return
    if (operation === 'execute' ? selected.status !== 'approved' : selected.status !== 'pending') return
    setFeedback(null)
    setConfirmation({ proposalId: selected.id, operation, version: selected.version_number })
  }

  function selectProposal(proposalId: string) {
    detailRequest.current?.abort()
    refreshRequest.current?.abort()
    setSelectedId(proposalId)
    setConfirmation(null)
    setFeedback(null)
    setStaleProposalId(null)
    setReReviewRequiredId(null)
    setRefreshFailedId(null)
    setRefreshContext(null)
  }

  return (
    <section className="page-section stack approvals-page" aria-labelledby="approvals-heading">
      <div className="af-page-header">
        <p className="eyebrow">Controlled actions</p>
        <h1 id="approvals-heading">Approvals</h1>
        <p className="muted">Review action proposals belonging to {organization.name}. Approval binds the exact proposal parameters displayed here.</p>
      </div>
      <div className="card">
        <p className="meta">Organization: {organization.name}. Assigned workspace: {workspace.name || workspace.id}.</p>
      </div>
      <nav className="inline-actions" aria-label="Filter action proposals by status">
        {STATUS_FILTERS.map((filter) => <button
          key={filter.value || 'all'}
          type="button"
          className={`btn ${status === filter.value ? '' : 'btn-secondary'}`}
          aria-pressed={status === filter.value}
          onClick={() => { setStatus(filter.value); setSelectedId(null); setConfirmation(null) }}
        >{filter.label}</button>)}
      </nav>
      <section className="card stack" aria-label="Action proposals" aria-busy={loading}>
        {loading ? <p className="muted" role="status">Loading action proposals...</p> : null}
        {error ? <div className="stack"><p className="alert" role="alert">{error}</p><button type="button" className="btn btn-secondary" onClick={() => setRevision((value) => value + 1)}>Retry loading proposals</button></div> : null}
        {!loading && !error && proposals.length === 0 ? <p className="muted">No action proposals yet.</p> : null}
        {!loading && !error && proposals.length > 0 ? <ul className="list" aria-label="Action proposal list">
          {proposals.map((proposal) => <li key={proposal.id} className={`list-item ${proposal.id === selectedId ? 'active' : ''}`}>
            <div>
              <strong>{actionLabel(proposal.action_type)}</strong> <code>{proposal.action_type}</code>
              <p className="meta">Status: {ACTION_STATUS_LABELS[proposal.status]}</p>
              <p className="meta">Created: <time dateTime={proposal.created_at}>{formatTime(proposal.created_at)}</time></p>
              <button type="button" className="btn btn-secondary" aria-pressed={proposal.id === selectedId} onClick={() => selectProposal(proposal.id)}>
                {proposal.id === selectedId ? 'Selected for review' : 'Review proposal'}
              </button>
            </div>
          </li>)}
        </ul> : null}
      </section>
      <section className="card stack" aria-label="Proposal details" aria-busy={detailLoading}>
        {!selectedId ? <><h2>Proposal details</h2><p className="muted">Select a proposal to inspect its complete details and parameters.</p></> : null}
        {detailLoading ? <p className="muted" role="status">Loading proposal details...</p> : null}
        {detailError ? <div className="stack"><p className="alert" role="alert">{detailError}</p><button type="button" className="btn btn-secondary" onClick={() => setRevision((value) => value + 1)}>Refresh proposals</button></div> : null}
        {selected ? <>
          <h2>{actionLabel(selected.action_type)}</h2>
          {actionLabel(selected.action_type) === 'Unrecognized action type' ? <p className="meta">Unrecognized action type: <code>{selected.action_type}</code></p> : <p className="meta">Action type: <code>{selected.action_type}</code></p>}
          <dl className="proposal-fields" aria-label="Proposal metadata">
            <div><dt>Status</dt><dd className={`proposal-status proposal-status-${selected.status}`}>{ACTION_STATUS_LABELS[selected.status]}</dd></div>
            <div><dt>Created</dt><dd><time dateTime={selected.created_at}>{formatTime(selected.created_at)}</time></dd></div>
            <div><dt>Expires</dt><dd>{selected.expires_at ? <time dateTime={selected.expires_at}>{formatTime(selected.expires_at)}</time> : 'No expiry provided'}</dd></div>
            <div><dt>Version</dt><dd>{selected.version_number}</dd></div>
          </dl>
          <h3>Exact proposed parameters</h3>
          <ReadableFields title="Action parameters" values={selected.action_parameters} />
          {selected.execution_result !== null ? <><h3>Execution result</h3><ReadableFields title="Execution result" values={selected.execution_result} /></> : null}
          {selected.status === 'uncertain' ? <p className="execution-uncertain" role="status">The provider did not confirm the outcome. Do not assume it failed or succeeded.</p> : null}
          {selected.error_message !== null ? <><h3>Error message</h3><p className="proposal-value">{selected.error_message || 'Empty value'}</p></> : null}
          {staleMessage ? <p className="alert" role="alert">{staleMessage}</p> : null}
          {currentFeedback ? <p className={currentFeedback.kind === 'success' ? 'success' : currentFeedback.kind === 'caution' ? 'execution-uncertain' : 'alert'} role={currentFeedback.kind === 'error' ? 'alert' : 'status'}>{currentFeedback.message}</p> : null}
          {selected.status !== 'pending' && selected.status !== 'approved' ? <p className="meta">This proposal is currently {ACTION_STATUS_LABELS[selected.status]}. Approve and Reject are available only while pending; execution is available only while approved.</p> : null}
          {requiresReReview ? <div className="stack" aria-label="Review changed proposal">
            <p className="meta">Review the refreshed proposal details and status before taking further action. A new confirmation is required.</p>
            {refreshFailedId === selected.id
              ? <button type="button" className="btn btn-secondary" onClick={() => void refreshProposal(selected.id, requestKey, refreshContext?.operation ?? 'execute', refreshContext?.stale ?? false)}>Retry loading updated proposal</button>
              : <button type="button" className="btn btn-secondary" onClick={() => { setReReviewRequiredId(null); setStaleProposalId(null); setFeedback(null); setConfirmation(null); setRefreshContext(null) }}>{refreshContext?.operation === 'execute' ? 'I reviewed the updated proposal' : 'I reviewed the updated parameters'}</button>}
          </div> : null}
          {selected.status === 'pending' && !requiresReReview ? <div className="inline-actions" aria-label="Pending proposal actions">
            <button type="button" className="btn" disabled={!!busyProposalId} onClick={() => startConfirmation('approve')}>Approve</button>
            <button type="button" className="btn btn-secondary" disabled={!!busyProposalId} onClick={() => startConfirmation('reject')}>Reject</button>
          </div> : null}
          {selected.status === 'approved' && !requiresReReview ? <div className="inline-actions" aria-label="Approved proposal actions">
            <button type="button" className="btn" disabled={!!busyProposalId} onClick={() => startConfirmation('execute')}>Execute approved action</button>
          </div> : null}
          {confirmation?.proposalId === selected.id ? <section className="card stack" aria-label={`Confirm proposal ${confirmation.operation}`}>
            <h3>{confirmation.operation === 'execute' ? 'Confirm execution' : `Confirm ${confirmation.operation === 'approve' ? 'approval' : 'rejection'}`}</h3>
            {confirmation.operation === 'execute'
              ? <p>You are about to execute <code>{selected.action_type}</code>: {actionLabel(selected.action_type)}. This performs the action shown in the approved parameters above. Review them before confirming.</p>
              : <p>This {confirmation.operation} applies to the exact action parameters currently displayed above. The proposal is version {confirmation.version}. Review the values before confirming.</p>}
            <div className="inline-actions">
              <button type="button" className={confirmation.operation === 'reject' ? 'btn btn-danger' : 'btn'} disabled={!!busyProposalId || selected.status !== (confirmation.operation === 'execute' ? 'approved' : 'pending') || confirmation.version !== selected.version_number} onClick={() => void submitDecision()}>
                {busyProposalId === selected.id ? `${confirmation.operation === 'execute' ? 'Executing' : confirmation.operation === 'approve' ? 'Approving' : 'Rejecting'} proposal...` : `Confirm ${confirmation.operation}`}
              </button>
              <button type="button" className="btn btn-secondary" disabled={!!busyProposalId} onClick={() => setConfirmation(null)}>Cancel</button>
            </div>
          </section> : null}
        </> : null}
      </section>
    </section>
  )
}
