import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { ApiRequestError } from '../../services/api'
import { emailClient } from '../../services/emailClient'
import type { CategorizedEmail, DraftPurpose, DraftResponse, GenerateDraftPayload, ProposeSendPayload } from '../../types/email'

export interface DraftComposerProps {
  sourceEmail: CategorizedEmail
  organizationId: string
  workspaceId: string
  onClose: () => void
}

const PURPOSES: { value: DraftPurpose; label: string }[] = [
  { value: 'acknowledge', label: 'Acknowledge' },
  { value: 'answer', label: 'Answer' },
  { value: 'decline', label: 'Decline' },
  { value: 'delegate', label: 'Delegate' },
  { value: 'schedule', label: 'Schedule' },
  { value: 'follow_up', label: 'Follow up' },
]

function explicitAddress(value: string | null): string {
  if (!value) return ''
  const angleAddress = value.match(/<\s*([^<>\s]+@[^<>\s]+)\s*>/)
  const address = (angleAddress?.[1] ?? (value.trim().includes(' ') ? '' : value.trim())).trim()
  return /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/.test(address) ? address : ''
}

function replySubject(subject: string | null): string {
  const value = subject?.trim() ?? ''
  if (!value) return ''
  return /^re\s*:/i.test(value) ? value : `Re: ${value}`
}

function parseAddresses(value: string, label: string): string[] {
  const addresses = value.split(/[\n,;]+/).map((item) => item.trim()).filter(Boolean)
  if (addresses.length > 50) throw new Error(`${label} can contain no more than 50 addresses.`)
  const pattern = /^(?:[A-Z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Z0-9!#$%&'*+/=?^_`{|}~-]+)*)@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+$/i
  for (const address of addresses) {
    if (address.length > 320 || !pattern.test(address) || address.split('@')[0].includes('..')) {
      throw new Error(`Enter valid email addresses in ${label}.`)
    }
  }
  return addresses
}

function safeFailure(error: unknown, operation: 'generation' | 'proposal'): string {
  const fallback = operation === 'generation'
    ? 'The draft could not be generated. Your inputs are unchanged; please retry.'
    : 'The approval proposal could not be created. No email was sent; please review and retry.'
  if (!(error instanceof ApiRequestError)) {
    if (error instanceof Error && (error.message.startsWith('The approval service returned an unexpected proposal.') || error.message.startsWith('The generated reply did not match the selected source email.'))) return error.message
    return fallback
  }
  if (operation === 'proposal' && error.status === 0) {
    return 'The proposal request could not be confirmed. No email is sent by proposal creation; check Approvals before retrying in case a pending proposal was created.'
  }
  if (error.status === 502 || error.status === 503 || error.status === 504 || error.status === 0) {
    return operation === 'generation'
      ? 'Draft generation is temporarily unavailable. Your inputs are unchanged; please retry.'
      : 'The approval service is temporarily unavailable. No email is sent by proposal creation; check Approvals before retrying.'
  }
  if (error.status === 401 || error.status === 403) {
    return operation === 'generation'
      ? 'You are not authorized to generate this draft. Your inputs are unchanged.'
      : 'You are not authorized to request this approval. No email was sent.'
  }
  if (error.status === 422) {
    return operation === 'generation'
      ? 'The draft request was not accepted. Check the purpose and key points, then retry.'
      : 'The proposal values were not accepted. Review recipient, subject, and body, then retry.'
  }
  return fallback
}

export function DraftComposer(props: DraftComposerProps) {
  const key = `${props.organizationId}:${props.workspaceId}:${props.sourceEmail.id}:${props.sourceEmail.thread_id ?? ''}`
  return <DraftComposerSession key={key} {...props} />
}

function DraftComposerSession({ sourceEmail, organizationId, workspaceId, onClose }: DraftComposerProps) {
  const [to, setTo] = useState(explicitAddress(sourceEmail.sender))
  const [cc, setCc] = useState('')
  const [subject, setSubject] = useState(replySubject(sourceEmail.subject))
  const [purpose, setPurpose] = useState<DraftPurpose>('acknowledge')
  const [keyPoints, setKeyPoints] = useState('')
  const [body, setBody] = useState('')
  const [generated, setGenerated] = useState(false)
  const [busy, setBusy] = useState<'generation' | 'proposal' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [proposalId, setProposalId] = useState<string | null>(null)
  const request = useRef<AbortController | null>(null)
  const mounted = useRef(false)
  const subjectEdited = useRef(false)
  const helpId = useId()

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; request.current?.abort() }
  }, [])

  function generationPayload(): GenerateDraftPayload {
    const messageId = sourceEmail.id.trim()
    if (!messageId || messageId.length > 255) throw new Error('A valid source message ID is required to generate a reply.')
    if ((sourceEmail.sender?.length ?? 0) > 320) throw new Error('The source sender information is too long to use as draft context.')
    if ((sourceEmail.subject?.length ?? 0) > 500) throw new Error('The source subject is too long to use as draft context.')
    const points = keyPoints.split('\n').map((point) => point.trim()).filter(Boolean)
    if (points.length > 10) throw new Error('Enter no more than 10 key points.')
    if (points.some((point) => point.length > 500)) throw new Error('Each key point must be 500 characters or fewer.')
    return {
      original_email: {
        message_id: messageId,
        ...(sourceEmail.sender ? { sender: sourceEmail.sender } : {}),
        ...(sourceEmail.subject ? { subject: sourceEmail.subject } : {}),
        body_preview: sourceEmail.snippet ?? '',
        ...(sourceEmail.received_at ? { received_at: sourceEmail.received_at } : {}),
      },
      purpose,
      tone: 'professional',
      key_points: points,
      max_length: 500,
    }
  }

  function proposalPayload(): ProposeSendPayload {
    const recipients = parseAddresses(to, 'To')
    if (recipients.length === 0) throw new Error('Enter at least one recipient email address.')
    const copies = parseAddresses(cc, 'CC')
    if (!subject.trim() || subject.length > 300) throw new Error('Subject must contain 1 to 300 characters.')
    if (!body.trim() || body.length > 50000) throw new Error('Body must contain 1 to 50000 characters.')
    return {
      organization_id: organizationId,
      workspace_id: workspaceId,
      to: recipients,
      cc: copies,
      bcc: [],
      subject,
      body,
      ...(sourceEmail.id.trim() && sourceEmail.id.length <= 255 ? { reply_to_message_id: sourceEmail.id.trim() } : {}),
      ...(sourceEmail.thread_id?.trim() && sourceEmail.thread_id.length <= 255 ? { thread_id: sourceEmail.thread_id.trim() } : {}),
    }
  }

  async function generate(event: React.FormEvent) {
    event.preventDefault()
    if (busy || request.current || proposalId) return
    if (generated && !window.confirm('Replace the current draft body with a newly generated draft? Your current edits will be discarded.')) return
    setError(null)
    let payload: GenerateDraftPayload
    try { payload = generationPayload() } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Check the draft inputs and retry.')
      return
    }
    const controller = new AbortController()
    request.current = controller
    setBusy('generation')
    try {
      const result: DraftResponse = await emailClient.generateDraft(payload, controller.signal)
      if (!mounted.current || controller.signal.aborted) return
      if (result.reply_to_message_id !== sourceEmail.id.trim()) throw new Error('The generated reply did not match the selected source email. Review the email and retry.')
      setBody(result.body)
      if (!generated && !subjectEdited.current) setSubject(result.subject)
      setGenerated(true)
    } catch (cause) {
      if (mounted.current && !controller.signal.aborted) setError(safeFailure(cause, 'generation'))
    } finally {
      if (request.current === controller) request.current = null
      if (mounted.current && !controller.signal.aborted) setBusy(null)
    }
  }

  async function requestApproval() {
    if (busy || request.current || proposalId || !generated) return
    setError(null)
    let payload: ProposeSendPayload
    try { payload = proposalPayload() } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Review recipient, subject, and body before requesting approval.')
      return
    }
    const controller = new AbortController()
    request.current = controller
    setBusy('proposal')
    try {
      const proposal = await emailClient.proposeSend(payload, controller.signal)
      if (!mounted.current || controller.signal.aborted) return
      if (!proposal.id || proposal.status !== 'pending' || proposal.action_type !== 'gmail.send_email' || proposal.organization_id !== organizationId || proposal.workspace_id !== workspaceId || proposal.approval_required !== true) {
        throw new Error('The approval service returned an unexpected proposal. No email was sent; refresh Approvals before taking further action.')
      }
      setProposalId(proposal.id)
    } catch (cause) {
      if (mounted.current && !controller.signal.aborted) setError(safeFailure(cause, 'proposal'))
    } finally {
      if (request.current === controller) request.current = null
      if (mounted.current && !controller.signal.aborted) setBusy(null)
    }
  }

  return <section className="card stack email-draft-composer" aria-label="Draft email reply">
    <div className="inline-actions"><h2>Draft a reply</h2><button type="button" className="btn btn-secondary" onClick={onClose} disabled={!!busy}>Close composer</button></div>
    <p className="meta">Replying to: {sourceEmail.subject?.trim() || '(no subject)'} · {sourceEmail.sender?.trim() || 'Sender unavailable'}</p>
    <p className="meta">Generating a draft does not send an email. Requesting approval creates a pending proposal only; it does not approve or send it.</p>
    {error ? <p className="alert" role="alert">{error}</p> : null}
    {proposalId ? <section className="stack" aria-label="Approval proposal created">
      <p className="success" role="status">Pending approval proposal created: <code>{proposalId}</code>.</p>
      <p>Review and approve in Approvals — the email is not sent until you approve it there.</p>
      <p className="meta">Actual execution still requires a connected account with Gmail send permission. An approved proposal may fail with <code>insufficient_permission</code> if that permission is unavailable.</p>
      <Link className="btn" to="/approvals">Review proposal in Approvals</Link>
    </section> : <>
      <form className="form-row" aria-label="Generate email draft" onSubmit={(event) => void generate(event)}>
        <fieldset className="stack" disabled={!!busy}>
          <div className="grid-2">
            <label>Purpose<select value={purpose} onChange={(event) => setPurpose(event.target.value as DraftPurpose)}>{PURPOSES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
            <label>To<input type="text" inputMode="email" value={to} onChange={(event) => setTo(event.target.value)} maxLength={320} autoComplete="email" aria-describedby={`${helpId}-to`} /></label>
          </div>
          <p className="meta" id={`${helpId}-to`}>{to ? 'Recipient address was found explicitly in the source sender metadata; verify it before requesting approval.' : 'No reliable sender address was available. Enter and verify the recipient address yourself.'}</p>
          <label>CC (optional; separate addresses with commas or new lines)<input value={cc} onChange={(event) => setCc(event.target.value)} maxLength={17000} /></label>
          <label>Subject<input value={subject} onChange={(event) => { subjectEdited.current = true; setSubject(event.target.value) }} maxLength={300} /></label>
          <label>Purpose details / key points (optional; one per line)<textarea value={keyPoints} onChange={(event) => setKeyPoints(event.target.value)} rows={3} maxLength={5009} aria-describedby={`${helpId}-points`} /></label>
          <p className="meta" id={`${helpId}-points`}>Up to 10 points, each 1–500 characters. The email body preview is provided as untrusted draft context only.</p>
          {sourceEmail.id.trim() ? <button type="submit" disabled={!!busy}>{busy === 'generation' ? 'Generating draft...' : generated ? 'Generate draft again' : 'Generate draft'}</button> : <p className="alert" role="alert">A source message ID is missing; a reply draft cannot be generated for this email.</p>}
        </fieldset>
      </form>
      {generated ? <section className="stack" aria-label="Review generated draft">
        <h3>Review and edit draft</h3>
        <label>Draft body<textarea value={body} onChange={(event) => setBody(event.target.value)} rows={10} maxLength={50000} required aria-describedby={`${helpId}-body`} /></label>
        <p className="meta" id={`${helpId}-body`}>Review the full message, recipient, CC, and subject. Your edits are used in the proposal. Generating a replacement requires your explicit confirmation.</p>
        <p className="meta">Requesting approval creates a pending proposal for review. Nothing is sent until you review and approve it in Approvals.</p>
        <button type="button" onClick={() => void requestApproval()} disabled={!!busy}>{busy === 'proposal' ? 'Requesting approval...' : 'Request send approval'}</button>
      </section> : null}
    </>}
  </section>
}
