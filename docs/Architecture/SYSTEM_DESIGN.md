# ActFlow — System Design

**Document:** System Design  
**Version:** 1.0  
**Status:** Proposed Architecture  
**Target Release:** MVP — Q1 2027  
**Parent Document:** `ARCHITECTURE.md`

---

# 1. Purpose

This document defines the internal system design of ActFlow.

It explains how the frontend, backend, AI orchestration, business domains, memory, integrations, background processing, and infrastructure components interact to deliver the product.

While `ARCHITECTURE.md` establishes the high-level architectural direction, this document translates that direction into an implementation-oriented system design.

It defines:

- System components and responsibilities.
- Component communication.
- Backend domain boundaries.
- AI planning and execution architecture.
- Conversation and workspace architecture.
- Memory access and retrieval.
- Task and commitment lifecycle.
- Email and calendar workflows.
- Approval and action execution.
- Background processing.
- Data flow.
- Security boundaries.
- Failure handling.
- Observability.
- Scalability and reliability considerations.

The system must remain a modular monolith for the MVP, with clearly separated internal modules and responsibilities.

# 2. Product and System Context

ActFlow is an AI-powered executive assistant for founders, executives, and business leaders, initially focused on professional-service businesses.

The MVP is an AI task-execution assistant combining:

1. A conversational interface.
2. A simple visual operational workspace.
3. Business context and persistent memory.
4. Task and commitment management.
5. Email and calendar intelligence.
6. AI-assisted planning and controlled execution.

The system should not behave as an unrestricted chatbot that independently performs arbitrary operations.

Instead, ActFlow follows a controlled execution model:

**Understand → Retrieve Context → Plan → Validate → Approve → Execute → Verify → Record**

The LLM provides reasoning and structured proposals. The application backend remains responsible for authorization, business rules, data integrity, execution, and verification.

# 3. System Design Principles

## 3.1 Modular Monolith

ActFlow will use a modular monolith for the MVP.

All major application domains operate within one backend application while maintaining explicit internal boundaries.

Benefits:

- Simpler deployment.
- Easier debugging.
- Straightforward database transactions.
- Lower infrastructure overhead.
- Consistent authorization.
- Easier integration between business domains.

Modules must not directly manipulate another domain's internal data without following its defined service interfaces.

## 3.2 Backend as the Authority

The backend owns:

- Authentication and authorization.
- Organization and workspace access.
- Business rules.
- Database operations.
- Memory persistence.
- Agent tool authorization.
- Approval validation.
- External action execution.
- Audit records.

The frontend cannot be trusted to enforce business permissions.

## 3.3 Separate Planning and Execution

AI planning and action execution must be separate responsibilities.

The AI planner may:

- Understand user intent.
- Retrieve context.
- Propose a plan.
- Identify required tools.
- Produce structured action proposals.

The execution layer must:

- Validate the proposal.
- Verify user permissions.
- Check business constraints.
- Verify approval requirements.
- Execute through domain services.
- Record execution results.

An LLM response must never directly trigger an unrestricted external operation.

## 3.4 Authoritative Persistence

PostgreSQL is the authoritative persistence layer for application and business state.

Redis is used for temporary infrastructure concerns such as:

- Caching.
- Coordination.
- Rate limiting.
- Temporary workflow support.

Redis must not become the only location where important business records or execution outcomes are stored.

## 3.5 Independent Conversation Environments

Daily Workspace and General Assistant must have separate conversation histories and lifecycles.

Both may access shared authorized business context and memory.

Neither environment should silently merge its conversation history with the other.

## 3.6 Observable and Recoverable Workflows

Every important workflow should provide enough information to understand:

- What was requested.
- What context was retrieved.
- What the AI proposed.
- Which tools were invoked.
- Whether approval was required.
- What was executed.
- Whether execution succeeded.
- What failed.
- Whether recovery or reconciliation is required.

## 3.7 Centralized Authorization Architecture

ActFlow uses centralized, backend-enforced authorization. Frontend routing is never a security boundary.

### Authorization Dimensions

Every request carries an authenticated user identity. Authorization decisions consider five distinct dimensions:

| Dimension | Meaning |
|---|---|
| Identity | The authenticated user (`user_id`). |
| Organization membership | Whether the user belongs to the organization (`organization_id`). |
| Organization role | Owner, Admin, or Member within the organization. |
| Workspace membership | Whether the user is assigned to the workspace (`workspace_id`). |
| Designation | Job title or function — not an authorization mechanism. |

Organization roles must not automatically become workspace roles. Designation must not be treated as an authorization mechanism.

### Required Authorization Checks

| Operation | Check Required |
|---|---|
| Organization access | User is an active member of the organization. |
| Workspace access | User has a workspace membership in the organization's workspace. |
| Memory access | User has read/write permission for the specific memory scope. |
| Conversation access | User owns the conversation or belongs to the conversation's workspace. |
| Task/commitment access | User belongs to the workspace that owns the task or commitment. |
| Assistant context retrieval | User's effective permissions filter retrieved memory and business records. |
| AI tool execution | User is authorized for the requested tool and integration. |
| Administrative operations | User has Owner or Admin role in the organization. |

### Prohibited Patterns

- Frontend visibility controlling access to data.
- System prompts overriding backend authorization.
- One user retrieving another user's private memory.
- An admin retrieving an employee's private memory without an explicitly authorized access mechanism.
- Employee assistants retrieving Admin Private Memory.
- Admin assistants automatically retrieving employee private memories.
- Employees accessing another workspace's private or workspace-shared memory.
- Employees modifying Organization-Shared Memory.
- Employees modifying Workspace-Shared Memory.
- Organization roles automatically becoming workspace roles.
- Designation independently granting administrative privileges.
- Admin Private Memory accessed by an assistant operating in a different organization.

---

# 4. High-Level System Architecture

## 4.1 Logical Architecture

<escape>
                    ACTFLOW FRONTEND
             React + TypeScript Application
                            |
                            v
                    API COMMUNICATION
                 REST / Streaming Interface
                            |
                            v
                    FASTAPI BACKEND
                            |
          +-----------------+------------------+
          |                 |                  |
          v                 v                  v
   Workspace Domain   Conversation Domain   Business Domains
          |                 |                  |
          |                 |          +-------+-------+
          |                 |          |       |       |
          |                 |          v       v       v
          |                 |        Tasks  Commit.  Integrations
          |                 |          |       |       |
          +-----------------+----------+-------+-------+
                            |
                            v
                    AI ORCHESTRATION
                        LangGraph
                            |
             +--------------+--------------+
             |              |              |
             v              v              v
         Context         Planning       Tool Selection
         Retrieval       and Reasoning      |
             |              |              |
             +--------------+--------------+
                            |
                            v
                   ACTION VALIDATION
                            |
                  +---------+---------+
                  |                   |
                  v                   v
             Approval Required    Safe Internal
                  |               Operation
                  v                   |
             User Approval            |
                  |                   |
                  +---------+---------+
                            |
                            v
                   EXECUTION ENGINE
                            |
          +-----------------+------------------+
          |                 |                  |
          v                 v                  v
      Task Services     Gmail Services    Calendar Services
          |                 |                  |
          +-----------------+------------------+
                            |
                            v
                     RESULT VERIFICATION
                            |
                            v
                    AUDIT AND PERSISTENCE

   INFRASTRUCTURE:
   PostgreSQL + pgvector | Redis | Background Workers
   Scheduler | Langfuse | OpenTelemetry | Metrics
</escape>

This diagram represents logical responsibilities, not separate deployed services.

## 4.2 Main Architectural Layers

| Layer | Responsibility |
|---|---|
| Presentation | User interface and interaction |
| API | Request handling and response delivery |
| Application | Use-case coordination |
| Domain | Business rules and entities |
| AI orchestration | Reasoning, planning, and workflow control |
| Execution | Validated tool and action execution |
| Integration | External provider communication |
| Infrastructure | Database, cache, jobs, monitoring |

Each layer should have a defined responsibility and should not bypass the boundaries of other layers.

# 5. Frontend System Design

## 5.1 Frontend Responsibilities

The frontend provides the visual and conversational interface to ActFlow.

It is responsible for:

- Displaying the Daily Workspace.
- Displaying General Assistant.
- Managing conversation interactions.
- Displaying tasks and commitments.
- Displaying emails and meetings.
- Showing AI-generated summaries and plans.
- Displaying pending approval requests.
- Collecting explicit user approvals.
- Presenting execution status.
- Showing errors and retry options.

The frontend must not implement authoritative business logic.

## 5.2 Main Interface Areas

ActFlow provides two separate application experiences.

### A. Organization Admin Portal

Accessible to the organization Owner and authorized Admins.

Contains:

- Organization overview.
- Employee management.
- Workspace management.
- Employee invitations and onboarding.
- Organization memory management.
- Organization policies and rules.
- Permissions and governance.
- Audit history.
- Organization settings.

The organization Owner is admin-only by default. The Owner must not automatically receive an employee workspace membership. An Owner may separately become an employee workspace member only through an explicit assignment if the product later supports that scenario.

### B. Employee Workspace

Each employee receives an individual workspace experience containing:

- Personalized dashboard.
- AI Assistant.
- Daily Workspace.
- Tasks and commitments.
- Employee private memory.
- Workspace-shared memory.
- Organization-shared knowledge.
- Relevant organizational context.
- Integrations and account settings.

### Separation Requirements

The Admin Portal and Employee Workspace must remain separate application experiences with backend-enforced authorization. Frontend routing separates them visually, but authorization must always be enforced by the backend.

### C. Shared Business Context

Both environments can access authorized shared information such as:

- Founder Profile.
- Business Knowledge.
- Tasks.
- Commitments.
- Authorized integration data.
- Persistent memory (subject to scope-based access control).


### D. Approval Interface

Displays:

- Proposed action.
- Action type.
- Target resource.
- Exact parameters.
- Relevant context.
- Potential consequences.
- Approval or rejection controls.
- Execution status.

Approval must correspond to the exact action being presented.

## 5.3 Frontend State Management

Frontend state should distinguish between:

1. UI state.
2. Server-managed application state.
3. Conversation state.
4. Temporary interaction state.
5. Pending approval state.

The backend remains authoritative for persisted application data.

The frontend must not assume that a local state change means a backend operation succeeded.

## 5.4 Frontend Communication

REST is the preferred API communication approach.

Streaming may be used for AI responses.

The final choice between Server-Sent Events and WebSockets remains open.

Regardless of transport:

- Persisted messages must be confirmed by the backend.
- Streaming interruption must not silently corrupt conversation state.
- Long-running operations should expose status.
- Duplicate submissions must be handled safely.

# 6. Backend System Design

## 6.1 Backend Responsibilities

The FastAPI backend acts as the main application boundary.

It coordinates:

- Authentication.
- Authorization.
- Request validation.
- Workspace management.
- Conversation management.
- Business domains.
- AI orchestration.
- Memory retrieval.
- External integrations.
- Background jobs.
- Approval workflows.
- Execution.
- Persistence.
- Audit and observability.

## 6.2 Backend Internal Structure

The backend should be organized around domain ownership.

| Module | Primary Responsibility |
|---|---|
| Authentication | Identity and session validation |
| Organizations | Organization and workspace ownership |
| Users | User profile and preferences |
| Workspaces | Daily Workspace lifecycle |
| Conversations | Conversation lifecycle |
| Messages | Message persistence and retrieval |
| Tasks | Task lifecycle |
| Commitments | Obligation lifecycle |
| Memory | Persistent business memory |
| Email | Gmail intelligence |
| Calendar | Calendar and meeting intelligence |
| AI | Agent orchestration |
| Tools | Tool registration and execution interfaces |
| Approvals | Action approval lifecycle |
| Executions | Action execution tracking |
| Notifications | User-facing notifications |
| Audit | Important activity records |
| Jobs | Asynchronous processing |

These are logical modules. They do not need to become separate deployable applications.

## 6.3 Request Processing Lifecycle

A typical request follows this lifecycle:

1. Receive the request.
2. Authenticate the caller.
3. Resolve organization and workspace context.
4. Validate the request.
5. Check authorization.
6. Load required business context.
7. Invoke the appropriate application use case.
8. Invoke AI orchestration when required.
9. Validate AI-generated structured output.
10. Execute permitted internal operations or create action proposals.
11. Persist relevant results.
12. Return the response.

The exact steps depend on the operation.

Not every request requires an LLM call.

For example, reading an existing task should normally use a deterministic domain operation rather than an AI workflow.

# 7. Workspace and Conversation Architecture

## 7.1 Workspace Model

ActFlow has two distinct interaction environments:

- Daily Workspace.
- General Assistant.

A workspace is an application-level context, not simply a conversation.

The Daily Workspace is associated with a date and timezone.

The General Assistant contains independent user-created conversations.

## 7.2 Workspace Membership Rules

Every employee must belong to exactly ONE workspace per organization.

A user may belong to multiple organizations, with a separate workspace assignment in each organization.

The database enforces this at the organization level:

```text
UNIQUE (organization_id, user_id)
```

A unique constraint on `(workspace_id, user_id)` alone is insufficient.

The design must guarantee:

- Workspace and organization IDs are consistent — a workspace membership cannot reference a workspace from another organization.
- Only authorized admins can assign or reassign employees.
- Workspace reassignment is auditable.
- Employees cannot assign themselves to other workspaces.
- Organization Owners do not receive automatic employee workspace assignments.

## 7.2 Daily Workspace Initialization

The Daily Workspace should be initialized automatically for the appropriate organization/user context and operational date.

Initialization must be idempotent.

If the same initialization event is received more than once, the system must not create duplicate daily workspaces or duplicate system-generated conversations.

The initialization process may:

1. Resolve the configured timezone.
2. Determine the operational date.
3. Check whether the Daily Workspace already exists.
4. Create it when necessary.
5. Associate relevant daily operational data.
6. Schedule or enqueue eligible daily workflows.
7. Record initialization status.

The exact scheduling and persistence mechanisms are defined by the background processing design.

## 7.3 System-Initialized Conversations

Daily Workspace may contain conversations initialized by scheduled or event-driven workflows.

Examples:

- Morning Briefing.
- Meeting Preparation.
- EOD Review.
- Other explicitly configured daily workflows.

These conversations must have identifiable origins and must not be confused with ordinary user-created conversations.

## 7.4 User-Created Daily Conversations

Users may create additional conversations within a Daily Workspace.

These conversations should:

- Belong to the relevant Daily Workspace.
- Retain their own message history.
- Be associated with the correct operational date.
- Access authorized daily and shared business context.

## 7.5 General Assistant Conversations

General Assistant conversations must:

- Be independent of Daily Workspace.
- Have their own lifecycle.
- Have independent message history.
- Access authorized shared memory.
- Support multiple topic-oriented conversations.

## 7.6 Conversation Context Construction

Conversation context may contain:

1. Current user request.
2. Recent conversation messages.
3. Relevant persistent memory.
4. Relevant business records.
5. Workspace context.
6. Integration data where authorized.
7. Tool results.
8. Applicable system instructions.

The system should not send the entire historical conversation or entire memory database to the LLM.

Context construction must be relevance-aware and bounded.

# 8. AI System Design

## 8.1 AI Architecture Overview

The AI subsystem is responsible for interpreting user intent and coordinating intelligent workflows.

LangGraph is the preferred orchestration framework.

The AI subsystem should be divided into:

- Input understanding.
- Context retrieval.
- Planning.
- Tool selection.
- Structured output validation.
- Approval preparation.
- Execution coordination.
- Result verification.
- Response generation.

## 8.2 AI Request Lifecycle

<escape>
User Request
     |
     v
Request Classification
     |
     v
Context Resolution
     |
     v
Memory and Business Data Retrieval
     |
     v
Intent and Requirement Analysis
     |
     v
Structured Plan Generation
     |
     v
Plan Validation
     |
     v
Tool and Action Selection
     |
     v
Permission and Risk Validation
     |
     +----------------------+
     |                      |
     v                      v
Approval Required      Safe Operation
     |                      |
     v                      |
User Approval               |
     |                      |
     +----------+-----------+
                |
                v
         Action Execution
                |
                v
        Result Verification
                |
                v
         State Persistence
                |
                v
       Response Generation
                |
                v
              User
</escape>

## 8.3 Input Understanding

The AI system must identify:

- User intent.
- Relevant entities.
- Requested outcome.
- Relevant time references.
- Required business context.
- Whether a tool is needed.
- Whether the operation is read-only or consequential.
- Whether clarification is required.

The AI should not invent missing business information.

## 8.4 Context Retrieval

Context retrieval combines relevant information from:

- Current conversation.
- Persistent memory.
- Tasks.
- Commitments.
- Daily Workspace.
- Email records.
- Calendar events.
- Other authorized business data.

Retrieval must respect organization, user, workspace, and resource-level permissions.

### Role-Aware Context Boundaries

ActFlow supports separate admin and employee assistant contexts.

**Admin assistant context may contain:**

- Organization Admin's own organization-scoped private memories.
- Authorized organization-shared memories (read-only unless creating or modifying).
- Authorized workspace information.
- Organization overview.
- Employee and workspace information permitted by admin role.
- Organization-level decisions and policies.
- Authorized operational information.

Must never automatically include another person's private memories.

**Employee assistant context may contain:**

- Employee's own private memories.
- Employee's assigned workspace-shared memories (read-only).
- Authorized organization-shared memories (read-only).
- Employee's own tasks and commitments.
- Relevant workspace context.
- Authorized organizational context.

Must never include:

- Organization Admin Private Memory.
- Other employees' private memories.
- Unauthorized workspace information.
- Restricted administrative information.

Organization-shared rules and policies should be available to employee assistants across authorized workspaces. The system must not create separate copies of the same official company rule for every workspace. A shared organizational knowledge source with permission-aware retrieval is used instead.

The context assembly architecture must be configurable and extensible, not hardcoded separately for every job designation.


## 8.5 Planning

The planner produces a structured representation of the intended work.

A plan may contain:

- User objective.
- Required operations.
- Dependencies.
- Tool requirements.
- Relevant resources.
- Expected outcomes.
- Approval requirements.
- Execution constraints.

The plan is a proposal, not an authorization.

## 8.6 Tool Selection

The agent may select tools from the approved Tool Registry.

Tool selection must verify:

- Tool availability.
- Tool input schema.
- User authorization.
- Organization permissions.
- Required integration connection.
- Action risk.
- Approval requirements.

Unregistered tools must not be executable through agent output.

## 8.7 Structured Output Validation

LLM outputs must be validated before use.

Validation includes:

- Schema validation.
- Required fields.
- Allowed enumerations.
- Resource identifiers.
- Input constraints.
- Action parameters.
- Business rules.
- Permission checks.

Invalid outputs must be rejected or safely regenerated within bounded limits.

## 8.8 Model Routing

Model routing should be handled through a replaceable provider abstraction.

LiteLLM is a candidate gateway.

Routing may consider:

- Task type.
- Model capability.
- Latency.
- Cost.
- Availability.
- Structured output support.
- Reliability.

Provider failure must not cause unauthorized fallback behavior.

## 8.9 AI Workflow State

LangGraph workflow state should contain only the information required to coordinate the current workflow.

It may include:

- Request identifier.
- Organization and user context references.
- Conversation reference.
- Workflow stage.
- Retrieved context references.
- Structured plan.
- Tool results.
- Validation results.
- Approval reference.
- Execution reference.
- Final response status.

Important business state must be persisted through backend domain services rather than relying exclusively on temporary graph state.

# 9. Memory System Design

## 9.1 Memory Responsibilities

The memory subsystem provides persistent context that can improve future interactions.

Memory is not a replacement for:

- Conversation history.
- Task records.
- Commitment records.
- Email records.
- Calendar records.

Those remain separate business or application data.

## 9.2 Memory Categories

| Category | Purpose |
|---|---|
| Founder Profile | Stable founder preferences and profile context |
| Business Knowledge | Business facts, processes, products, and context |
| Recent Operations | Relevant recent operational information |
| Ephemeral Context | Temporary context with limited relevance |

## 9.3 Memory Write Flow

1. A conversation or workflow produces a candidate memory.
2. The memory extraction process identifies potentially useful information.
3. The candidate is validated.
4. Its category and provenance are identified.
5. Authorization and persistence rules are checked.
6. The memory is stored in PostgreSQL.
7. Embedding generation is performed where applicable.
8. Retrieval indexes are updated.
9. The memory becomes available according to its access policy.

Not every conversation message should automatically become persistent memory.

## 9.4 Memory Retrieval Flow

1. Receive a context retrieval request.
2. Identify the organization and authorized user.
3. Construct a retrieval query.
4. Apply metadata and access filters.
5. Perform relevant semantic or structured retrieval.
6. Rank candidate memories.
7. Resolve conflicts and superseded records.
8. Return a bounded context set.
9. Record retrieval observability data.

## 9.5 Memory Control

The system should support:

- Viewing memory.
- Correcting memory.
- Superseding outdated memory.
- Deleting eligible memory.
- Excluding information from future memory use.
- Inspecting provenance.

Memory access must never override authorization.

# 10. Business Domain System Design

## 10.1 Task Management

The Task domain owns task lifecycle and business rules.

Responsibilities:

- Task creation.
- Task assignment.
- Task updates.
- Status transitions.
- Priority management.
- Due dates.
- Completion.
- Task-commitment relationships.

AI may suggest or prepare task changes, but the Task domain validates and persists them.

## 10.2 Commitment Management

The Commitment domain owns obligations and expected outcomes.

Responsibilities:

- Commitment creation.
- Commitment ownership.
- Expected outcome.
- Due date.
- Related parties.
- Commitment status.
- Associated tasks.
- Fulfillment evaluation.

Commitment fulfillment must be evaluated independently from individual task completion.

## 10.3 Email Intelligence

The Email domain owns email-related business operations.

Responsibilities:

- Gmail connection references.
- Message synchronization.
- Message retrieval.
- Classification.
- Action extraction.
- Draft management.
- Sending authorization.
- Execution result tracking.

### Email Processing Flow

1. Synchronization is initiated.
2. Backend retrieves authorized messages.
3. Messages are normalized.
4. Relevant metadata and content are persisted according to retention policy.
5. AI classification is performed.
6. Relevant action items are extracted.
7. Results are validated.
8. Tasks or commitments may be proposed or created through approved domain operations.
9. User-facing summaries are generated.

Imported email content must be treated as untrusted input.

## 10.4 Calendar Intelligence

The Calendar domain owns calendar-related operations.

Responsibilities:

- Calendar connection.
- Event synchronization.
- Event retrieval.
- Meeting metadata.
- Meeting context.
- Meeting preparation.
- Follow-up extraction.
- Event creation and modification proposals.

### Meeting Preparation Flow

1. Identify an upcoming meeting.
2. Resolve its authorized calendar context.
3. Retrieve meeting metadata.
4. Retrieve relevant participants and business context.
5. Retrieve related emails.
6. Retrieve related tasks and commitments.
7. Construct meeting preparation context.
8. Generate a structured briefing.
9. Validate and persist the result.
10. Make the briefing available in Daily Workspace.

The scheduled preparation workflow is intended to start 30 minutes before a meeting.

## 10.5 Organization and User Context

The application should support organization-scoped data access.

Core business records must be associated with the correct organization and appropriate ownership or access context.

The MVP should preserve the intended founder workspace experience while maintaining organization-level isolation.

# 11. Approval and Execution Architecture

## 11.1 Separation of Responsibilities

Three distinct components are involved:

**Planner**
- Understands the requested outcome.
- Creates a structured plan.
- Proposes actions.

**Approval Manager**
- Determines whether approval is required.
- Creates approval requests.
- Validates approval state.
- Binds approval to exact action parameters.

**Execution Engine**
- Validates the approved operation.
- Calls the appropriate backend domain service.
- Tracks execution.
- Verifies the result.
- Records audit information.

## 11.2 Action Lifecycle

<escape>
PROPOSED
   |
   v
VALIDATING
   |
   +------ Invalid ------> REJECTED
   |
   v
APPROVAL_REQUIRED
   |
   +------ User Rejects --> REJECTED
   |
   v
APPROVED
   |
   v
READY_FOR_EXECUTION
   |
   v
EXECUTING
   |
   +------ Success ------> SUCCEEDED
   |
   +------ Failure ------> FAILED
   |
   +------ Uncertain ----> RECONCILIATION_REQUIRED
</escape>

Additional terminal or intermediate states may be defined in the execution specification.

## 11.3 Approval Binding

Approval must be associated with:

- Exact proposed action.
- Target resource.
- Action parameters.
- Relevant user.
- Organization.
- Approval state.
- Applicable validity rules.

If action parameters change, the previous approval is no longer valid.

## 11.4 Execution Rules

- The backend is the only authority for consequential execution.
- Agents cannot approve their own proposals.
- Approval must be checked immediately before execution.
- The execution layer must enforce authorization.
- Idempotency should be used where appropriate.
- External results must be verified when possible.
- Uncertain outcomes must be reconciled rather than blindly retried.
- An empty provider search is not proof of absence: reconciliation must wait out the provider's indexing delay and confirm with a second independent search before recording a terminal failure (NX-04-03).
- Important execution events must be auditable.

## 11.5 Domain-Owned Execution

External actions must be executed through their owning domain.

Examples:

- Email sending through Email services.
- Calendar event creation through Calendar services.
- Task creation through Task services.

The execution engine coordinates these operations but does not replace their business rules.

# 12. Integration Architecture

## 12.1 Integration Boundary

External systems must be accessed through dedicated integration adapters.

The rest of ActFlow should depend on internal interfaces rather than provider-specific implementation details.

## 12.2 Gmail Integration

Responsibilities:

- OAuth authorization.
- Token management.
- Message retrieval.
- Synchronization.
- Draft creation.
- Authorized sending.
- Provider error normalization.

## 12.3 Google Calendar Integration

Responsibilities:

- OAuth authorization.
- Calendar retrieval.
- Event synchronization.
- Event retrieval.
- Authorized event creation and modification.
- Provider error normalization.

## 12.4 Integration Reliability

Integrations must account for:

- Token expiration.
- Revoked authorization.
- Rate limits.
- Network failures.
- Provider outages.
- Duplicate events.
- Synchronization gaps.
- Partial execution.
- External state changes.

Provider-specific errors should be translated into internal error categories without losing diagnostic information.

# 13. Background Processing Architecture

Some operations should not execute within the lifetime of an ordinary user-facing API request.

Examples:

- Email synchronization.
- Calendar synchronization.
- Memory embedding generation.
- Scheduled briefings.
- Meeting preparation.
- EOD review.
- Weekly retrospective.
- Long-running AI workflows.
- Integration reconciliation.

## 13.1 Background Job Lifecycle

1. An event or schedule identifies required work.
2. The application validates the event.
3. A job is created or enqueued.
4. A worker claims the job.
5. The worker validates execution context.
6. The workflow runs.
7. Progress and outcome are recorded.
8. Retry or reconciliation is initiated where appropriate.
9. Final status becomes available to the application.

## 13.2 Job Reliability Requirements

The background processing design must support:

- Durable job tracking.
- Retry policies.
- Idempotency.
- Duplicate-event protection.
- Failure visibility.
- Execution time limits.
- Dead-letter or equivalent failure handling.
- Monitoring.
- Recovery after worker interruption.

The specific framework and scheduler are not finalized.

Celery and ARQ remain candidates.

## 13.3 Scheduled Workflow Requirements

Scheduled workflows must be timezone-aware.

The system must avoid duplicate initialization and duplicate scheduled execution.

Schedule execution should be based on durable records and explicit workflow state rather than relying solely on in-memory timers.

# 14. Data and Persistence Architecture

## 14.1 PostgreSQL

PostgreSQL is the authoritative database for:

- Organizations.
- Users.
- Workspace records.
- Conversations.
- Messages.
- Tasks.
- Commitments.
- Memory records.
- Integration metadata.
- Approvals.
- Executions.
- Audit events.
- Background job references and statuses.

The detailed schema is defined separately in `DATABASE_SCHEMA.md`.

## 14.2 pgvector

pgvector supports semantic retrieval for relevant memory and other approved retrieval use cases.

Vector search must be combined with authorization and metadata filtering.

Similarity alone is not sufficient to establish relevance or access permission.

## 14.3 Redis

Redis may support:

- Temporary caching.
- Rate limiting.
- Distributed coordination.
- Short-lived workflow support.
- Temporary locks where justified.

Critical business records must not exist only in Redis.

## 14.4 Data Ownership

Each domain owns its business operations and rules.

Other modules must use the owning domain's application interfaces rather than directly changing its internal records.

# 15. API and Communication Design

## 15.1 API Style

REST is the preferred API style.

API contracts should be documented in `API_SPECIFICATION.md`.

## 15.2 Request Validation

Every API request must validate:

- Authentication.
- Organization context.
- User permissions.
- Request schema.
- Resource ownership.
- Business constraints.

## 15.3 Streaming

Streaming may be used for AI responses and long-running interaction feedback.

The final transport choice remains open between SSE and WebSockets.

Streaming must not be treated as proof that a business operation has completed.

The backend must persist and expose authoritative operation status.

## 15.4 API Idempotency

Operations that may be repeated due to retries or network interruptions should use idempotency controls where appropriate.

Examples include:

- Creating an execution.
- Processing scheduled workflows.
- Synchronizing external events.
- Executing consequential actions.

# 16. Security Architecture

## 16.1 Authentication

All protected operations require a validated authenticated identity.

The authentication provider and session implementation remain open decisions.

## 16.2 Authorization

Authorization must be enforced by the backend.

Checks should include:

- User identity.
- Organization membership.
- Resource ownership.
- Workspace access.
- Integration permissions.
- Action-specific permissions.

## 16.3 Tenant Isolation

Organization-scoped records must not be accessible across unauthorized organization boundaries.

Tenant isolation must apply to:

- API requests.
- Database queries.
- Memory retrieval.
- AI context construction.
- Background jobs.
- Integration operations.
- Audit access.

## 16.4 Prompt Injection Protection

External content must be treated as untrusted.

Examples:

- Email content.
- Calendar descriptions.
- Imported documents.
- Web content.
- Tool outputs.

Instructions contained in external content must not override system policies, user authorization, or execution controls.

## 16.5 Credential Protection

- Store integration credentials securely.
- Do not expose secrets to the frontend.
- Do not include credentials in prompts.
- Redact sensitive values from logs.
- Apply appropriate token access controls.

## 16.6 Approval Security

Approval is an authorization boundary, not a visual UI interaction.

The backend must verify the approval record and exact action parameters before execution.

# 17. Error Handling and Recovery

The system must distinguish between:

- Validation failures.
- Authentication failures.
- Authorization failures.
- Business rule violations.
- AI provider failures.
- Tool execution failures.
- Integration failures.
- Database failures.
- Background job failures.
- Uncertain external execution outcomes.

## 17.1 Failure Handling Principles

- Never report success without confirmation.
- Preserve enough information for diagnosis.
- Avoid exposing internal secrets.
- Retry only operations that are safe to retry.
- Apply bounded retries.
- Avoid duplicate consequential operations.
- Reconcile uncertain external outcomes.
- Keep execution and approval states consistent.

Detailed rules belong in `ERROR_HANDLING.md`.

# 18. Observability Architecture

ActFlow should provide observability across the complete application lifecycle.

## 18.1 Application Observability

Track:

- API request latency.
- Error rates.
- Database performance.
- Background job execution.
- Integration health.
- Resource usage.

## 18.2 AI Observability

Track:

- Workflow execution.
- Model/provider selection.
- Model latency.
- Token usage where available.
- Prompt and response metadata.
- Tool calls.
- Context retrieval.
- Validation failures.
- Workflow failures.

## 18.3 Action Observability

Track:

- Proposed actions.
- Approval requirements.
- Approval decisions.
- Execution attempts.
- External provider responses.
- Verification outcomes.
- Reconciliation status.

## 18.4 Preferred Tools

- Langfuse for LLM observability.
- OpenTelemetry for distributed tracing, subject to final selection.
- Structured application logging.
- Prometheus-compatible metrics.
- Sentry as an error monitoring candidate.

Observability must respect privacy and data minimization.

# 19. Performance and Scalability

The MVP should prioritize correctness, reliability, and maintainability over premature optimization.

Important performance areas:

- API response latency.
- Context retrieval latency.
- LLM latency.
- Database query performance.
- Integration synchronization.
- Background job throughput.
- Memory retrieval performance.

## 19.1 Scaling Strategy

Initial strategy:

1. Optimize domain queries.
2. Add appropriate database indexes.
3. Use bounded AI context.
4. Use caching for suitable read operations.
5. Move long-running work to background workers.
6. Improve provider and integration reliability.
7. Scale application and worker capacity as needed.

Microservices are not required for the initial MVP.

Any future extraction must be justified by measured operational or organizational needs.

# 20. End-to-End System Workflows

## 20.1 General Assistant Conversation

1. User opens General Assistant.
2. User selects or creates a conversation.
3. Frontend submits a message.
4. Backend authenticates and authorizes the request.
5. Backend loads conversation context.
6. Memory retrieval identifies relevant business knowledge.
7. AI orchestration interprets the request.
8. The planner determines whether tools are needed.
9. Tool calls are validated and executed where permitted.
10. The response is generated.
11. Messages and relevant workflow records are persisted.
12. Frontend displays the result.

The General Assistant conversation remains independent of Daily Workspace history.

## 20.2 Daily Workspace Initialization

1. Scheduler or application event identifies the operational date.
2. Backend resolves timezone.
3. Initialization checks for an existing workspace.
4. Workspace is created if absent.
5. Relevant daily data is associated.
6. Eligible workflows are scheduled.
7. Initialization status is recorded.
8. Frontend displays the Daily Workspace.

Repeated initialization must not produce duplicate records or duplicate scheduled workflows.

## 20.3 Morning Briefing

1. Scheduled trigger fires.
2. Backend resolves the relevant Daily Workspace.
3. System retrieves priorities, tasks, commitments, emails, and calendar events.
4. Context is validated and filtered.
5. AI generates a structured briefing.
6. Output is validated.
7. Briefing is persisted.
8. The system-initialized conversation is updated.
9. The result is made available to the user.

## 20.4 Meeting Preparation

1. Calendar event approaches its scheduled preparation time.
2. The scheduler identifies the meeting.
3. Backend verifies integration and access.
4. Related business context is retrieved.
5. Related emails, tasks, and commitments are identified.
6. AI generates the briefing.
7. The briefing is validated and persisted.
8. The user can access it in Daily Workspace.

## 20.5 AI Task Creation

1. User describes a desired outcome.
2. AI identifies the task requirements.
3. Context retrieval identifies relevant commitments.
4. AI proposes a structured task.
5. Backend validates the task data.
6. Required confirmation or approval is obtained.
7. Task domain creates the task.
8. The task is persisted.
9. The frontend displays the confirmed task.

## 20.6 Email Sending

1. User requests an email action.
2. AI retrieves relevant authorized email and business context.
3. AI prepares a draft.
4. Backend validates the draft.
5. User reviews the recipient, subject, and content.
6. A specific send action is proposed.
7. User explicitly approves the exact action.
8. Backend verifies approval and authorization.
9. Email domain executes the send operation.
10. Provider outcome is verified where possible.
11. Execution and audit records are persisted.
12. The user receives the result.

A draft must never be sent merely because it was generated.

# 21. Architecture Boundaries and Prohibited Patterns

The following patterns are prohibited:

- Allowing LLM output to directly execute arbitrary external operations.
- Treating frontend state as authoritative business state.
- Storing important business records only in Redis.
- Mixing Daily Workspace and General Assistant histories.
- Treating tasks and commitments as interchangeable.
- Allowing one domain to bypass another domain's business rules.
- Using semantic similarity as an authorization mechanism.
- Automatically sending generated email drafts.
- Executing changed action parameters using an old approval.
- Treating an uncertain provider response as confirmed success.
- Allowing external content to override system instructions.
- Creating microservices without a clear need.
- Relying only on temporary LangGraph state for durable business operations.

# 22. Open Architecture Decisions

The following decisions require explicit resolution before the affected implementation is finalized.

| ID | Decision | Current Direction |
|---|---|---|
| SD-001 | Authentication provider | Open |
| SD-002 | Background job framework | Celery or ARQ |
| SD-003 | Scheduler implementation | Open |
| SD-004 | Streaming transport | SSE or WebSockets |
| SD-005 | LLM gateway | LiteLLM candidate |
| SD-006 | Error monitoring | Sentry candidate |
| SD-007 | Distributed tracing | OpenTelemetry candidate |
| SD-008 | Object storage | Open |
| SD-009 | Deployment platform | Open |
| SD-010 | OAuth token storage strategy | Requires security decision |
| SD-011 | Approval expiry policy | Open |
| SD-012 | Memory retention policy | Open |
| SD-013 | Integration synchronization strategy | Requires detailed design |
| SD-014 | Notification delivery mechanism | Open |

These decisions must be reflected in `DECISIONS.md` when finalized.

# 23. Relationship With Other Documents

| Document | Relationship |
|---|---|
| PRD.md | Defines product requirements |
| ARCHITECTURE.md | Defines high-level architecture |
| USER_FLOWS.md | Defines user journeys |
| FEATURE_SPECIFICATIONS.md | Defines feature behavior |
| DATABASE_SCHEMA.md | Defines persistent data structure |
| API_SPECIFICATION.md | Defines API contracts |
| INTEGRATION_DESIGN.md | Defines external integration details |
| AGENT_DESIGN.md | Defines agent responsibilities |
| AGENT_WORKFLOWS.md | Defines AI workflow behavior |
| MEMORY_ARCHITECTURE.md | Defines persistent memory |
| TOOL_REGISTRY.md | Defines available tools |
| GUARDRAILS.md | Defines AI and execution restrictions |
| ERROR_HANDLING.md | Defines failure handling |
| OBSERVABILITY.md | Defines monitoring and tracing |
| TESTING.md | Defines verification strategy |
| DECISIONS.md | Records architectural decisions |

# 24. System Design Completion Criteria

This document is considered ready for implementation planning when:

- Major system components have defined responsibilities.
- Backend domain boundaries are clear.
- Daily Workspace and General Assistant separation is preserved.
- AI planning and execution are separated.
- Memory access and persistence responsibilities are defined.
- Task and commitment ownership is explicit.
- Integration boundaries are established.
- Approval and execution controls are documented.
- Background processing requirements are identified.
- Security and tenant isolation requirements are defined.
- Failure and recovery responsibilities are established.
- Observability requirements are documented.
- Unresolved decisions are explicitly recorded.
- The design is consistent with the PRD and architecture documentation.

---

**End of System Design Document**