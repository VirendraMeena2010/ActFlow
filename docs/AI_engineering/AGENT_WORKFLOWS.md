# ACTFLOW — AGENT WORKFLOWS

**Document:** AGENT_WORKFLOWS.md  
**Version:** 1.0  
**Status:** Proposed AI Workflow Specification  
**Product:** ActFlow  
**AI Orchestration:** LangGraph  
**Backend:** FastAPI + Python  
**Primary Database:** PostgreSQL + pgvector  
**Target MVP:** Q1 2027

---

# 1. PURPOSE

This document defines the operational workflows executed by ActFlow's AI subsystem.

It explains how user requests are interpreted, how appropriate workflows are selected, how business context is retrieved, how agents reason over available information, and how controlled tools are invoked.

The document establishes:

- AI workflow boundaries.
- Workflow responsibilities.
- Intent classification.
- Context retrieval.
- Daily Assistant workflows.
- General Assistant workflows.
- Morning Briefing generation.
- Meeting Preparation.
- Email intelligence.
- Email drafting.
- Task and commitment workflows.
- Approval-aware execution.
- Workflow state management.
- Error handling and recovery.

The objective is to establish predictable, modular, observable, and controllable AI workflows.

# 2. AI WORKFLOW DESIGN PRINCIPLES

ActFlow follows several foundational principles.

## 2.1 Workflow-Oriented Architecture

AI capabilities should be implemented as explicit workflows rather than one unrestricted general-purpose agent.

Each workflow should have:

- A defined purpose.
- Clearly specified inputs.
- Required context.
- Explicit processing stages.
- Authorized tools.
- Structured outputs.
- Failure conditions.

## 2.2 Shared Intelligence, Independent Conversations

Daily Assistant and General Assistant can use shared business context.

However, their conversation histories and lifecycle management remain independent.

The AI subsystem must preserve the conversation environment throughout processing.

## 2.3 Backend-Controlled Business Operations

Agents do not directly own business state.

They interact with backend capabilities through authorized interfaces.

The owning domain module validates and executes business operations.

## 2.4 Context Before Reasoning

Relevant context should be retrieved before the model performs substantial reasoning.

The system should avoid indiscriminately loading all available user information.

## 2.5 Explicit Execution Boundaries

Generating a recommendation, drafting an action, requesting approval, and executing an action are separate operations.

The AI subsystem must never treat an intention to execute as equivalent to authorization.

## 2.6 Structured Outputs

Important AI outputs should follow defined schemas.

Unstructured model responses should not directly become authoritative application records.

# 3. AI WORKFLOW ARCHITECTURE

ActFlow uses a shared AI infrastructure with multiple purpose-specific workflows.

## 3.1 Logical Components

| Component | Responsibility |
|---|---|
| AI Request Router | Selects the appropriate workflow |
| Intent Classifier | Identifies request intent |
| Context Retriever | Retrieves relevant business context |
| Context Assembler | Constructs workflow context |
| LangGraph Orchestrator | Coordinates workflow execution |
| LLM Adapter | Provides model access |
| Tool Registry | Exposes authorized capabilities |
| Output Validator | Validates structured results |
| Workflow Persistence | Maintains execution state |
| Observability Layer | Records AI processing information |

## 3.2 Workflow Categories

ActFlow workflows are divided into four categories.

**A. Conversational workflows**

- Daily Assistant.
- General Assistant.

**B. Intelligence workflows**

- Email Intelligence.
- Business Context Retrieval.
- Meeting Analysis.

**C. Scheduled workflows**

- Morning Briefing.
- Meeting Preparation.
- EOD Review.
- Weekly Retrospective.

**D. Action-oriented workflows**

- Email Drafting.
- Task Creation.
- Commitment Management.
- Calendar Modification.
- Approval Preparation.

# 4. COMMON AI REQUEST LIFECYCLE

All conversational AI workflows follow a shared processing lifecycle.

## 4.1 Workflow Input

The workflow receives:

- Authenticated user reference.
- Workspace reference.
- Conversation reference.
- Conversation environment.
- User message.
- Relevant request metadata.

The backend establishes identity and authorization before invoking the workflow.

## 4.2 Intent Classification

The system determines the primary purpose of the request.

Examples:

| Intent | Example |
|---|---|
| General discussion | Explain a business concept |
| Daily planning | What should I prioritize today? |
| Email analysis | Summarize this email |
| Meeting preparation | Prepare me for my next meeting |
| Task operation | Add a follow-up task |
| Commitment operation | Track my promise to the client |
| Email drafting | Draft a response |
| Calendar modification | Reschedule this meeting |
| Action execution | Send the approved email |

Classification should support multiple intents where necessary.

## 4.3 Context Retrieval

The selected workflow identifies the required information.

Potential sources include:

- Conversation history.
- Founder Profile.
- Business Knowledge.
- Recent Operations.
- Tasks.
- Commitments.
- Emails.
- Calendar events.

## 4.4 Reasoning

The workflow uses the assembled context to generate an answer, recommendation, or proposed operation.

## 4.5 Tool Invocation

When required, the workflow invokes authorized backend tools.

## 4.6 Validation

The system validates:

- Output schema.
- Required business information.
- Resource ownership.
- Operation eligibility.
- Tool results.

## 4.7 Completion

The workflow returns a structured result to the application.

The application handles persistence and user-facing delivery.

# 5. INTENT CLASSIFICATION WORKFLOW

## 5.1 Objective

Identify what the user wants ActFlow to accomplish.

The classifier should distinguish between conversational requests, information retrieval, intelligence generation, and business operations.

## 5.2 Input

- User message.
- Conversation environment.
- Recent conversation context.
- Relevant application metadata.

## 5.3 Processing Stages

1. Receive the user message.
2. Identify the conversation environment.
3. Analyze the message.
4. Identify the primary intent.
5. Identify secondary intents when applicable.
6. Identify relevant entities.
7. Determine whether business context is required.
8. Determine whether a tool may be necessary.
9. Return a structured classification result.

## 5.4 Classification Output

The classification result should contain:

- Primary intent.
- Secondary intents.
- Relevant entities.
- Required context categories.
- Suggested workflow.
- Potential tool requirements.
- Confidence information.

## 5.5 Important Rule

Intent classification does not authorize an operation.

For example, identifying an intent to send an email only determines that an email execution workflow may be required.

It does not authorize sending.

# 6. DAILY ASSISTANT WORKFLOW

## 6.1 Objective

Provide contextual assistance inside a particular Daily Workspace.

The Daily Assistant helps the founder reason about the day's activities, including meetings, emails, tasks, commitments, and priorities.

## 6.2 Workflow Inputs

- User message.
- Daily Workspace ID.
- Daily conversation ID.
- Local workspace date.
- Relevant conversation history.

## 6.3 Context Requirements

The workflow may retrieve:

- Today's calendar events.
- Priority emails.
- Pending tasks.
- Outstanding commitments.
- Meeting preparation information.
- Daily operational context.
- Relevant founder preferences.

Context retrieval depends on the user's request.

For example, a question about an upcoming meeting does not require retrieving every email in the mailbox.

## 6.4 Processing Lifecycle

1. Receive user message.
2. Validate Daily Workspace ownership.
3. Load Daily conversation history.
4. Classify intent.
5. Retrieve relevant daily context.
6. Retrieve relevant shared business memory.
7. Assemble context.
8. Execute reasoning.
9. Invoke authorized tools when necessary.
10. Validate response.
11. Return result to Conversation Management.

## 6.5 Example

User:

"What should I focus on before my 2 PM meeting?"

The workflow:

1. Identifies a daily planning request.
2. Retrieves today's calendar.
3. Identifies the 2 PM meeting.
4. Retrieves meeting preparation.
5. Checks related tasks and commitments.
6. Retrieves relevant previous discussions.
7. Produces a prioritized recommendation.

The response should be grounded in available information rather than inventing missing preparation details.

# 7. GENERAL ASSISTANT WORKFLOW

## 7.1 Objective

Provide persistent, topic-independent business assistance outside the Daily Workspace.

The General Assistant is designed for broader discussions that do not need to belong to a particular operational day.

Examples:

- Business strategy.
- Product decisions.
- Long-term planning.
- Business problem analysis.
- General founder discussions.
- Understanding business opportunities.

## 7.2 Context Requirements

The workflow can access:

- General conversation history.
- Founder Profile memory.
- Business Knowledge memory.
- Relevant Recent Operations.
- Relevant business records when requested.

It must not automatically inherit a Daily Workspace conversation transcript.

## 7.3 Processing Lifecycle

1. Receive user message.
2. Validate General Assistant conversation.
3. Load its conversation history.
4. Classify intent.
5. Retrieve relevant shared business memory.
6. Retrieve additional business records if necessary.
7. Assemble context.
8. Execute reasoning.
9. Invoke authorized tools when required.
10. Validate response.
11. Return result.

## 7.4 Environment Isolation

General Assistant conversations remain independent of:

- Daily Workspace identity.
- Daily conversation history.
- Daily system-generated conversations.

Shared business context remains accessible subject to authorization and relevance.

# 8. MORNING BRIEFING WORKFLOW

## 8.1 Objective

Generate a structured overview of the founder's upcoming day.

**Trigger:** 8:00 AM local time.

**Execution:** Background worker.

**Priority:** P0.

## 8.2 Required Context

- Today's calendar.
- Priority emails.
- Pending tasks.
- Outstanding commitments.
- Pending approvals.
- Relevant business context.

## 8.3 Processing Lifecycle

1. Scheduler identifies the user.
2. Workspace timezone is resolved.
3. Current Daily Workspace is retrieved.
4. Existing briefing state is checked.
5. Daily operational information is retrieved.
6. Relevant records are assembled.
7. AI generates the briefing.
8. Output is validated.
9. Morning Briefing conversation is created or updated according to the defined lifecycle policy.
10. Result becomes available in Daily Workspace.

## 8.4 Expected Output

The briefing should contain:

**Today's Schedule**
- Meetings.
- Important events.
- Time-sensitive activities.

**Priority Emails**
- Important messages.
- Pending responses.
- Time-sensitive communication.

**Tasks and Commitments**
- Important pending work.
- Outstanding obligations.
- Approaching deadlines.

**Recommended Priorities**
- Suggested focus areas.
- Potential conflicts.
- Important preparation requirements.

## 8.5 Output Requirements

The briefing must:

- Distinguish facts from recommendations.
- Reference actual business records.
- Avoid duplicate generation.
- Clearly indicate unavailable data sources.
- Avoid inventing meetings or commitments.

# 9. MEETING PREPARATION WORKFLOW

## 9.1 Objective

Prepare the founder before an upcoming meeting.

**Trigger:** 30 minutes before the meeting.

**Execution:** Background worker.

## 9.2 Required Context

- Calendar event details.
- Participants.
- Related contacts.
- Relevant email history.
- Previous meeting discussions where available.
- Outstanding commitments.
- Related tasks.
- Business memory.

## 9.3 Processing Stages

**Stage 1 — Event Identification**

Identify the meeting and validate its scheduled time.

**Stage 2 — Participant Resolution**

Identify available participant information and related contacts.

**Stage 3 — Historical Context Retrieval**

Retrieve relevant emails and previous discussions.

**Stage 4 — Operational Context Retrieval**

Identify outstanding tasks and commitments associated with the meeting.

**Stage 5 — AI Analysis**

Generate a structured preparation document.

**Stage 6 — Conversation Creation**

Create or update the system-initialized Meeting Preparation conversation in the correct Daily Workspace.

## 9.4 Expected Output

- Meeting overview.
- Participant information.
- Previous discussion summary.
- Relevant email history.
- Outstanding commitments.
- Related tasks.
- Important discussion points.
- Suggested questions.

## 9.5 Failure Conditions

Potential failures:

- Calendar event unavailable.
- Participant information unavailable.
- Gmail synchronization incomplete.
- Relevant historical information missing.
- LLM provider unavailable.

The workflow should generate a partial preparation when sufficient information exists rather than failing unnecessarily.

# 10. EMAIL INTELLIGENCE WORKFLOW

## 10.1 Objective

Convert raw email information into structured business intelligence.

The workflow processes synchronized email records and extracts information useful to the founder.

## 10.2 Initial Classification

The initial email categories are:

1. Awaiting Founder Action.
2. Awaiting External Action.
3. Informational.

## 10.3 Processing Lifecycle

1. Receive newly synchronized email.
2. Normalize email content.
3. Extract sender, recipient, subject, and timestamp.
4. Retrieve relevant thread information.
5. Classify email.
6. Generate a concise summary.
7. Identify possible required actions.
8. Identify potential commitments.
9. Associate relevant business context.
10. Validate structured output.
11. Persist intelligence results.

## 10.4 Expected Output

The workflow should produce:

- Email category.
- Summary.
- Important entities.
- Potential action items.
- Relevant deadlines when explicitly supported.
- Related business context.
- Processing confidence.

## 10.5 Commitment Extraction Boundary

AI task and commitment extraction from conversations is implemented as a reviewable suggestion workflow. Extraction identifies potential tasks and commitments from user messages, but it must not silently create authoritative obligations: every extracted item is persisted as a pending suggestion and becomes a task or commitment only after explicit user approval through the extraction approval endpoints.

Extracted items are validated as structured model output, deduplicated against existing pending suggestions and work records, scoped to the requesting workspace and organization, and bound to their source conversation message. Users can edit, approve, reject, or dismiss suggestions before any authoritative record is created.

# 11. EMAIL DRAFTING WORKFLOW

## 11.1 Objective

Generate contextual email drafts.

## 11.2 Required Inputs

- User request.
- Recipient information.
- Relevant email thread.
- Business context.
- Desired communication objective.

## 11.3 Processing Lifecycle

1. Receive drafting request.
2. Identify recipient.
3. Retrieve relevant email thread.
4. Retrieve relevant business context.
5. Determine communication objective.
6. Generate draft.
7. Validate recipient and content fields.
8. Return structured draft.
9. Persist draft when applicable.

## 11.4 Expected Output

- Recipient.
- Subject.
- Message body.
- Relevant references.
- Draft status.

## 11.5 Execution Boundary

Drafting does not execute sending.

Sending requires a separate approval and execution lifecycle.

# 12. TASK MANAGEMENT WORKFLOW

## 12.1 Objective

Allow the assistant to create, retrieve, and update tasks through authorized backend capabilities.

## 12.2 Task Creation

1. Identify task creation intent.
2. Extract task description.
3. Identify deadline when provided.
4. Identify priority when provided.
5. Identify related project or context.
6. Validate required information.
7. Construct structured task proposal.
8. Invoke Task Management.
9. Persist task.
10. Return task confirmation.

## 12.3 Task Retrieval

1. Identify requested task scope.
2. Validate user ownership.
3. Retrieve matching records.
4. Apply filters.
5. Present results.

## 12.4 Task Updates

1. Identify target task.
2. Verify ownership.
3. Determine requested change.
4. Validate the change.
5. Invoke Task Management.
6. Persist update.
7. Return updated status.

The task domain remains responsible for lifecycle enforcement.

# 13. COMMITMENT MANAGEMENT WORKFLOW

## 13.1 Objective

Help the founder identify and track business obligations.

## 13.2 Commitment Identification

Potential sources:

- Direct user statements.
- Email discussions.
- Meeting discussions.
- User-confirmed AI suggestions.

## 13.3 Processing Lifecycle

1. Identify potential commitment.
2. Extract responsible parties.
3. Identify the obligation.
4. Identify deadline if available.
5. Identify associated context.
6. Determine confidence and missing information.
7. Generate a structured proposal.
8. Obtain user confirmation where required.
9. Invoke Commitment Management.
10. Persist the commitment.
11. Return the result.

## 13.4 Commitment and Task Separation

A commitment represents an obligation.

A task represents work performed to fulfill an obligation.

The AI workflow must preserve this distinction.

A commitment may be associated with multiple tasks.

# 14. CALENDAR INTELLIGENCE WORKFLOW

## 14.1 Objective

Help the founder understand and manage calendar activities.

## 14.2 Calendar Analysis

The workflow may:

- Summarize upcoming meetings.
- Identify schedule conflicts.
- Retrieve event details.
- Prepare meeting context.
- Recommend scheduling changes.

## 14.3 Calendar Modification Proposal

1. Receive modification request.
2. Identify target event.
3. Retrieve current event details.
4. Interpret requested changes.
5. Validate proposed time and event information.
6. Generate a structured proposal.
7. Present the proposed modification.
8. Wait for explicit approval.

## 14.4 Execution

After approval, the backend verifies the operation and delegates execution to Calendar Management.

The agent cannot bypass this process.

# 15. APPROVAL-AWARE TOOL EXECUTION WORKFLOW

## 15.1 Objective

Ensure that AI-generated business actions remain under user control.

## 15.2 Tool Categories

**Read-only tools**

Examples:

- Retrieve tasks.
- Retrieve calendar events.
- Search emails.
- Retrieve business memories.

**Internal mutation tools**

Examples:

- Create a task.
- Update a task.
- Create a confirmed commitment.

**Externally consequential tools**

Examples:

- Send email.
- Modify calendar events.

Each tool must have explicitly defined authorization and execution requirements.

## 15.3 Proposed Action Lifecycle

1. Agent identifies an operation.
2. Agent prepares structured arguments.
3. Backend validates arguments.
4. Backend creates an approval request if required.
5. User reviews the proposed operation.
6. User approves or rejects.
7. Backend verifies approval.
8. Backend checks execution eligibility.
9. Owning domain module executes the operation.
10. Result is recorded.
11. Audit information is persisted.

## 15.4 Approval Requirements

Approval must be:

- Explicit.
- Associated with the intended operation.
- Associated with the intended user.
- Bound to the approved payload.
- Valid at execution time.
- Non-reusable after successful execution.

## 15.5 Agent Restrictions

Agents must not:

- Approve their own operations.
- Modify approved payloads.
- Execute unauthorized operations.
- Bypass domain validation.
- Reuse expired approvals.
- Treat generated text as proof of user consent.

# 16. LANGGRAPH WORKFLOW STATE

Each workflow should maintain a structured state representation.

## 16.1 Common Workflow State

The common state may contain:

- Workflow identifier.
- User reference.
- Workspace reference.
- Conversation reference.
- Environment type.
- User input.
- Intent classification.
- Retrieved context.
- Intermediate reasoning results.
- Tool requests.
- Tool execution results.
- Validation results.
- Final response.
- Workflow status.
- Error information.

## 16.2 State Management Principles

- State must be specific to a workflow execution.
- Sensitive data must be handled appropriately.
- Checkpoint persistence should follow explicit retention policies.
- Authoritative business information remains in PostgreSQL.
- Workflow state must not bypass application authorization.
- Repeated workflow execution must not duplicate business operations.

## 16.3 Workflow Statuses

| Status | Meaning |
|---|---|
| Pending | Waiting to execute |
| Running | Currently processing |
| Waiting for Approval | User action required |
| Completed | Successfully finished |
| Failed | Processing failed |
| Cancelled | Execution cancelled |

# 17. WORKFLOW ERROR HANDLING

## 17.1 Classification Errors

If intent classification fails:

- Use a safe conversational fallback where appropriate.
- Request clarification only when essential.
- Do not execute uncertain operations.

## 17.2 Context Retrieval Errors

If one context source fails:

- Preserve available context.
- Identify missing sources.
- Continue only if sufficient information exists.

## 17.3 LLM Errors

Handle:

- Provider unavailability.
- Request timeout.
- Rate limiting.
- Invalid structured output.
- Context length limitations.

## 17.4 Tool Errors

Handle:

- Invalid arguments.
- Unauthorized access.
- Missing resources.
- Domain validation failures.
- External provider errors.

## 17.5 Execution Uncertainty

If an external action's outcome is unknown, the workflow must not blindly repeat it.

The application must reconcile the external operation before retrying.

# 18. AI WORKFLOW EVALUATION

Workflows must be evaluated for correctness and reliability.

## 18.1 Evaluation Dimensions

| Dimension | What it measures |
|---|---|
| Intent Accuracy | Correct workflow selection |
| Retrieval Relevance | Relevance of retrieved context |
| Context Grounding | Use of available evidence |
| Output Quality | Response usefulness |
| Structured Output Accuracy | Schema compliance |
| Tool Selection Accuracy | Correct tool selection |
| Execution Safety | Compliance with authorization boundaries |
| Latency | Workflow processing duration |
| Token Efficiency | Model resource consumption |

## 18.2 Evaluation Framework

DeepEval is the proposed evaluation framework.

Evaluation should use representative datasets for each important workflow.

## 18.3 Workflow-Specific Testing

Examples:

- Daily planning requests.
- General business questions.
- Meeting preparation.
- Email classification.
- Email drafting.
- Task creation.
- Commitment identification.
- Approval verification.

## 18.4 Evaluation Principles

- Separate model quality from application correctness.
- Test failures as well as successful workflows.
- Evaluate retrieved context independently.
- Test unauthorized tool attempts.
- Maintain regression datasets.
- Track quality changes across model and prompt versions.

# 19. WORKFLOW SECURITY

AI workflows must operate within application-defined security boundaries.

Requirements:

1. Authenticate users before processing protected requests.
2. Validate workspace ownership.
3. Enforce conversation isolation.
4. Restrict business context retrieval.
5. Use explicit tool permissions.
6. Validate tool arguments.
7. Treat external content as untrusted.
8. Require approval for protected external actions.
9. Prevent cross-user data access.
10. Record important workflow operations.

# 20. MVP WORKFLOW PRIORITIES

| Workflow | Priority |
|---|---|
| Daily Assistant | P0 |
| General Assistant | P0 |
| Intent Classification | P0 |
| Shared Context Retrieval | P0 |
| Morning Briefing | P0 |
| Meeting Preparation | P0 |
| Email Intelligence | P0 |
| Email Drafting | P0 |
| Task Management | P0 |
| Commitment Management | P0 |
| Approval-Aware Execution | P0 |
| Calendar Intelligence | P0 |
| EOD Review | P1 |
| Weekly Retrospective | P2 |

The priorities describe product requirements, not implementation completion.

# 21. ACCEPTANCE CRITERIA

The AI workflow subsystem is considered correctly implemented when:

1. Requests are routed to appropriate workflows.
2. Daily and General Assistant remain independent.
3. Both environments can retrieve shared authorized business context.
4. Context retrieval is relevance-aware.
5. Scheduled workflows can execute independently.
6. Meeting Preparation follows the specified trigger.
7. Email Intelligence produces structured results.
8. Email Drafting does not send messages.
9. Task operations pass through Task Management.
10. Commitment operations pass through Commitment Management.
11. Calendar modifications require appropriate approval.
12. External actions cannot bypass approval.
13. Workflow state is separate from authoritative application state.
14. Outputs are validated.
15. Failures are recorded and recoverable.
16. Workflow executions are observable.
17. Evaluation datasets cover important workflows.

# 22. RELATIONSHIP WITH OTHER DOCUMENTS

| Document | Responsibility |
|---|---|
| ARCHITECTURE.md | Overall application structure |
| SYSTEM_DESIGN.md | Operational system behavior |
| AGENT_DESIGN.md | Agent roles, boundaries and responsibilities |
| AGENT_WORKFLOWS.md | Workflow execution lifecycle |
| DATABASE_SCHEMA.md | Persistent data structures |
| API_SPECIFICATION.md | API contracts |
| INTEGRATION_DESIGN.md | External provider integration |
| MEMORY_ARCHITECTURE.md | Memory retrieval and management |
| GUARDRAILS.md | AI and tool safety |
| OBSERVABILITY.md | AI and application observability |
| EVALUATION.md | AI evaluation methodology |

## 23. FRAMEWORK MIGRATION STATUS

ActFlow's AI infrastructure has been migrated from custom implementations to established frameworks:

| Capability | Framework | Custom Code Retained |
|---|---|---|
| LLM Gateway | LiteLLM 1.108.2 | Authorization, workspace isolation, usage persistence |
| Model Integration | LangChain 1.4.9 | Prompt templates, business logic |
| Workflow Orchestration | LangGraph 1.2.20 | Business rules, approval gates |
| Content Safety | Guardrails AI 0.11.0 | Tenant isolation, action permissions |
| Observability | Langfuse 5.2.0 | Structured logging (structlog) |
| Evaluation | Ragas 0.4.3 | Deterministic unit tests |

### Framework Boundaries

*LiteLLM* handles provider abstraction, model routing, fallback, retry, timeout, rate limiting, and token/cost tracking. ActFlow retains authorization, workspace/tenant isolation, usage persistence, and product policies.

*LangChain* provides the `ActFlowChatModel` (LangChain-compatible chat model backed by LiteLLM) and `ExtractionChain` (structured output extraction with Pydantic parsing). Application-specific authorization and tenant isolation remain outside LangChain.

*LangGraph* provides stateful, checkpointed workflow graphs for multi-step AI operations such as task/commitment extraction. Fail-closed guardrail decisions terminate workflows with errors rather than proceeding.

*Guardrails AI* provides content safety (prompt injection, PII, toxicity) and structured output enforcement. ActFlow's custom validators run first; Guardrails AI is chained after in a fail-closed manner.

*Langfuse* provides tracing for LLM calls, guardrail decisions, and workflow steps. Disabled when credentials are not configured.

*Ragas* provides evaluation metrics (faithfulness, answer relevancy, context precision, recall). Degrades gracefully to a no-op when dependency conflicts prevent import.

# 23. NEXT DOCUMENT (RENUMBERED: 24)

**Next file: `AGENT_DESIGN.md`**

Canonical destination:

`docs/03 · AI engineering/AGENT_DESIGN.md`

The next document will define the internal agent architecture, including:

- Agent responsibilities.
- Agent boundaries.
- Shared versus specialized agents.
- Agent orchestration.
- Tool permissions.
- Agent communication.
- Workflow ownership.
- State management.
- Agent lifecycle.
- Failure isolation.

**End of AGENT_WORKFLOWS.md**