import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { conversationClient } from '../services/conversationClient'
import { MemoryForm } from '../features/memory/MemoryForm'
import { WorkForm } from '../features/work/WorkForm'
import { ExtractionReview } from '../features/extraction/ExtractionReview'
import { useAuth } from '../state/authContext'
import { useOrg } from '../state/orgContext'
import type { Conversation, ConversationMessage, Organization, Workspace } from '../types/api'
import type { WorkKind } from '../types/work'

const errMsg = (error: unknown) => error instanceof Error ? error.message : 'Conversation request failed.'

export function GeneralAssistantPage() {
  const org = useOrg()
  const auth = useAuth()
  const workspace = org.currentWorkspace
  if (auth.loading || org.accessLoading || org.orgsLoading || org.workspacesLoading) return <p role="status">Loading assistant context...</p>
  if (!auth.user || !org.currentOrg || !workspace || workspace.organization_id !== org.currentOrg.id || org.access?.environment !== 'employee') return <section className="page-section stack"><h1>General Assistant</h1><p className="muted">General Assistant requires your assigned workspace, independently of Daily initialization.</p><div><Link className="btn" to="/employee">View assignment</Link></div></section>
  return <section className="page-section stack"><div className="af-page-header"><p className="eyebrow">General Assistant</p><h1>{workspace.name || 'Workspace conversations'}</h1><p className="muted">General conversations are independent of Daily conversations and use the same assigned workspace. History is never combined.</p></div><ConversationPanel key={`${auth.user.id}:${auth.sessionId}:${org.currentOrg.id}:${org.currentOrg.status}:${workspace.id}:${workspace.status}`} userId={auth.user.id} organization={org.currentOrg} workspace={workspace} /></section>
}

export interface DailyConversationListState {
  conversations: Conversation[]
  loading: boolean
  error: string | null
}

export function DailyConversations({ userId, organization, workspace, dailyWorkspaceId, operationalDate, selectConversationId, revision, onConversationListChange }: { userId: string; organization: Organization; workspace: Workspace; dailyWorkspaceId: string; operationalDate: string; selectConversationId?: string | null; revision?: number; onConversationListChange?: (state: DailyConversationListState) => void }) {
  return <section className="stack" aria-label="Date-bound daily conversations"><h2>Daily conversations / {operationalDate}</h2><p className="meta">Only conversations associated with this initialized operational day. General Assistant history remains separate.</p><ConversationPanel key={`${userId}:${organization.id}:${workspace.id}:${dailyWorkspaceId}:${revision ?? 0}`} userId={userId} organization={organization} workspace={workspace} dailyWorkspaceId={dailyWorkspaceId} selectConversationId={selectConversationId} onConversationListChange={onConversationListChange} /></section>
}

interface ConversationPanelProps {
  userId: string
  organization: Organization
  workspace: Workspace
  dailyWorkspaceId?: string
  selectConversationId?: string | null
  onConversationListChange?: (state: DailyConversationListState) => void
}

function ConversationPanel({ userId, organization, workspace, dailyWorkspaceId, selectConversationId, onConversationListChange }: ConversationPanelProps) {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [listLoading, setListLoading] = useState(true)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [revision, setRevision] = useState(0)
  const listRequest = useRef<AbortController | null>(null)
  const createRequest = useRef<AbortController | null>(null)
  const selection = useRef(0)
  const mounted = useRef(false)
  const active = organization.status === 'active' && workspace.status === 'active'

  function matches(conversation: Conversation) {
    return conversation.organization_id === organization.id && conversation.workspace_id === workspace.id && (dailyWorkspaceId
      ? conversation.daily_workspace_id === dailyWorkspaceId && ['daily_user', 'daily_system'].includes(conversation.conversation_type) && (conversation.conversation_type === 'daily_system' ? conversation.created_by === null : conversation.created_by === userId)
      : conversation.conversation_type === 'general' && !conversation.daily_workspace_id && conversation.created_by === userId)
  }

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; listRequest.current?.abort(); createRequest.current?.abort() }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    listRequest.current = controller
    setListLoading(true); setError(null)
    onConversationListChange?.({ conversations: [], loading: true, error: null })
    conversationClient.list(workspace.id, dailyWorkspaceId ? undefined : 'general', dailyWorkspaceId, controller.signal).then((items) => {
      if (!mounted.current || controller.signal.aborted) return
      const authorized = items.filter(matches)
      setConversations(authorized)
      onConversationListChange?.({ conversations: authorized, loading: false, error: null })
      setSelectedId((current) => selectConversationId && authorized.some((item) => item.id === selectConversationId) ? selectConversationId : authorized.some((item) => item.id === current) ? current : authorized[0]?.id ?? null)
    }).catch((err) => {
      if (mounted.current && !controller.signal.aborted) {
        const message = errMsg(err)
        setError(message)
        onConversationListChange?.({ conversations: [], loading: false, error: message })
      }
    }).finally(() => { if (mounted.current && !controller.signal.aborted) setListLoading(false) })
    return () => controller.abort()
  }, [workspace.id, dailyWorkspaceId, revision, onConversationListChange])
  useEffect(() => {
    if (selectConversationId && conversations.some((item) => item.id === selectConversationId)) {
      setSelectedId(selectConversationId)
    }
  }, [selectConversationId, conversations])

  async function create() {
    if (!active || createRequest.current || listLoading) return
    const controller = new AbortController()
    createRequest.current = controller
    const selectedAtStart = selection.current
    listRequest.current?.abort()
    setCreating(true); setError(null)
    try {
      const created = await conversationClient.create({ workspace_id: workspace.id, conversation_type: dailyWorkspaceId ? 'daily_user' : 'general', ...(dailyWorkspaceId ? { daily_workspace_id: dailyWorkspaceId } : {}) }, controller.signal)
      if (!mounted.current || controller.signal.aborted) return
      if (!matches(created)) throw new Error('The created conversation does not match this account and environment. Refresh conversations.')
      setConversations((current) => [created, ...current.filter((item) => item.id !== created.id)])
      if (selection.current === selectedAtStart) setSelectedId(created.id)
    } catch (err) { if (mounted.current && !controller.signal.aborted) setError(errMsg(err)) }
    finally { if (createRequest.current === controller) createRequest.current = null; if (mounted.current && !controller.signal.aborted) setCreating(false) }
  }

  const selected = conversations.find((item) => item.id === selectedId) ?? null
  return <div className="stack">{!active ? <p className="alert">This workspace is archived. Conversation history is inspectable but new conversations and messages are unavailable.</p> : null}{error ? <p className="alert" role="alert">{error}</p> : null}<div className="split conversation-layout"><aside className="card stack"><h2>Conversations</h2><div className="inline-actions"><button type="button" className="btn" onClick={() => void create()} disabled={!active || creating || listLoading}>{creating ? 'Creating...' : 'New conversation'}</button><button type="button" className="btn btn-secondary" disabled={creating || listLoading} onClick={() => setRevision((value) => value + 1)}>Refresh conversations</button></div>{listLoading ? <p className="meta" role="status">Loading conversations...</p> : null}{!listLoading && !error && !conversations.length ? <p className="muted">No conversations yet. Start one to talk with ActFlow.</p> : null}<ul className="list" aria-label={dailyWorkspaceId ? 'Daily conversations' : 'General conversations'}>{conversations.map((item) => <li key={item.id} className={`list-item ${item.id === selectedId ? 'active' : ''}`}><button type="button" className="btn btn-secondary" aria-pressed={item.id === selectedId} onClick={() => { selection.current += 1; setSelectedId(item.id) }}>{item.title || 'Untitled conversation'}</button></li>)}</ul></aside>{selected ? <ConversationSession key={selected.id} conversation={selected} userId={userId} organization={organization} workspace={workspace} active={active} general={!dailyWorkspaceId} onSubmitted={(message) => setConversations((items) => items.map((item) => item.id === selected.id ? { ...item, title: item.title || message.content.slice(0, 80) } : item))} /> : <div className="card"><p className="muted">Select or create a conversation to view messages.</p></div>}</div></div>
}

function ConversationSession({ conversation, userId, organization, workspace, active, general, onSubmitted }: { conversation: Conversation; userId: string; organization: Organization; workspace: Workspace; active: boolean; general: boolean; onSubmitted: (message: ConversationMessage) => void }) {
  const org = useOrg()
  const candidateIds = org.workspaceMembers.filter((member) => member.organization_id === organization.id && member.workspace_id === workspace.id && member.status === 'active' && member.role === 'member').map((member) => member.user_id)
  const [messages, setMessages] = useState<ConversationMessage[]>([])
  const [loading, setLoading] = useState(true)
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [uncertain, setUncertain] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [generationError, setGenerationError] = useState<string | null>(null)
  const [revision, setRevision] = useState(0)
  const [memorySource, setMemorySource] = useState<ConversationMessage | null>(null)
  const [workSource, setWorkSource] = useState<{ message: ConversationMessage; kind: WorkKind } | null>(null)
  const [reviewSuggestions, setReviewSuggestions] = useState(false)
  const [success, setSuccess] = useState<string | null>(null)
  const mounted = useRef(false)
  const sendRequest = useRef<AbortController | null>(null)

  useEffect(() => { mounted.current = true; return () => { mounted.current = false; sendRequest.current?.abort() } }, [])
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    conversationClient.listMessages(conversation.id, controller.signal).then((items) => {
      if (!mounted.current || controller.signal.aborted) return
      setMessages(items.filter((item) => item.conversation_id === conversation.id && item.organization_id === organization.id).sort((a, b) => a.sequence_number - b.sequence_number))
      setUncertain(false)
      setError(null)
    }).catch((err) => { if (mounted.current && !controller.signal.aborted) setError(errMsg(err)) })
      .finally(() => { if (mounted.current && !controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [conversation.id, organization.id, revision])

  function canReview(message: ConversationMessage) {
    return active && general && conversation.created_by === userId && message.sender_type === 'user' && message.sender_id === userId && message.status === 'completed' && !!message.content.trim()
  }

  async function send(event: React.FormEvent) {
    event.preventDefault()
    if (!active || loading || uncertain || sendRequest.current || !draft.trim()) return
    const controller = new AbortController()
    sendRequest.current = controller
    setSending(true); setError(null); setGenerationError(null)
    try {
      const result = await conversationClient.sendMessage(conversation.id, draft.trim(), controller.signal)
      if (!mounted.current || controller.signal.aborted) return
      if (result.conversation_id !== conversation.id || [result.user_message, result.assistant_message].some((item) => item.conversation_id !== conversation.id || item.organization_id !== organization.id)) throw new Error('Message response context mismatch. Refresh messages to reconcile the result.')
      setDraft('')
      setMessages((items) => [...items.filter((item) => item.id !== result.user_message.id && item.id !== result.assistant_message.id), result.user_message, result.assistant_message].sort((a, b) => a.sequence_number - b.sequence_number))
      onSubmitted(result.user_message)
      setGenerationError(result.generation_error)
    } catch (err) {
      if (!mounted.current || controller.signal.aborted) return
      setError(`${errMsg(err)} Delivery may be uncertain. Refresh and review message history before manually retrying; no automatic resend occurs.`)
      setUncertain(true)
    } finally { if (sendRequest.current === controller) sendRequest.current = null; if (mounted.current && !controller.signal.aborted) setSending(false) }
  }

  const formContext = { userId, organizationId: organization.id, workspaceId: workspace.id, organizationName: organization.name, workspaceName: workspace.name || workspace.id }
  return <div className="stack"><section className="card stack" aria-label="Conversation messages"><div className="inline-actions"><h2>{conversation.title || 'Untitled conversation'}</h2><button type="button" className="btn btn-secondary" onClick={() => { setMemorySource(null); setWorkSource(null); setReviewSuggestions(false); setRevision((value) => value + 1) }} disabled={sending || loading}>Refresh messages</button></div>{loading ? <p className="meta" role="status">Loading messages...</p> : null}{error ? <p className="alert" role="alert">{error}</p> : null}{!loading && !messages.length ? <p className="muted">No messages yet. Send the first one below.</p> : null}<ol className="message-list">{messages.map((message) => <li key={message.id} className={`message-item message-${message.sender_type} message-${message.status}`}><p className="meta">{message.sender_type}{message.status !== 'completed' ? ` / ${message.status}` : ''}</p><p>{message.content || (message.status === 'failed' ? 'The assistant could not respond.' : 'Pending response')}</p>{canReview(message) ? <div className="inline-actions"><button type="button" className="btn btn-secondary" onClick={() => { setMemorySource(message); setSuccess(null) }}>Remember</button><button type="button" className="btn btn-secondary" onClick={() => { setWorkSource({ message, kind: 'task' }); setSuccess(null) }}>Create task</button><button type="button" className="btn btn-secondary" onClick={() => { setWorkSource({ message, kind: 'commitment' }); setSuccess(null) }}>Create commitment</button><button type="button" className="btn btn-secondary" onClick={() => setReviewSuggestions(true)}>Review work suggestions</button></div> : null}</li>)}</ol>{generationError ? <p className="alert" role="alert">Assistant generation failed: {generationError}. Your user message remains saved.</p> : null}<form className="form-row" onSubmit={send}><label>Message<textarea value={draft} onChange={(event) => setDraft(event.target.value)} rows={3} disabled={!active || sending || loading} maxLength={20000} required /></label><button type="submit" disabled={!active || loading || sending || uncertain || !draft.trim()}>{sending ? 'Sending...' : 'Send'}</button></form></section>{memorySource && canReview(memorySource) ? <MemoryForm {...formContext} workspaceActive={active} sourceMessage={{ id: memorySource.id, content: memorySource.content }} onCancel={() => setMemorySource(null)} onSaved={() => { setMemorySource(null); setSuccess('Memory saved after your review. The original conversation is unchanged.') }} /> : null}{workSource && canReview(workSource.message) ? <WorkForm {...formContext} kind={workSource.kind} sourceMessage={{ id: workSource.message.id, content: workSource.message.content }} onCancel={() => setWorkSource(null)} onSaved={() => { const kind = workSource.kind; setWorkSource(null); setSuccess(`${kind === 'task' ? 'Task' : 'Commitment'} created pending after your review. No related lifecycle was changed. The original conversation is unchanged.`) }} /> : null}{reviewSuggestions && active && general ? <ExtractionReview conversationId={conversation.id} {...formContext} timezone={workspace.timezone} candidateIds={candidateIds} candidatesLoading={org.workspaceMembersLoading} onWorkCreated={() => setSuccess('Reviewed suggestion approved. Its work record is available in Tasks and commitments.')} /> : null}{success ? <p className="success" role="status">{success}</p> : null}</div>
}
