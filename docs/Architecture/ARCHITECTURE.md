# ActFlow — System Architecture

**Document:** System Architecture  
**Version:** 1.0  
**Product:** ActFlow  
**Target Release:** Q1 2027  
**Architecture Style:** Modular Monolith  
**Status:** Architecture Specification

---

# 1. Architecture Overview

## 1.1 Purpose

This document defines the technical architecture of ActFlow.

It describes:

- Overall system structure.
- Frontend and backend responsibilities.
- Backend module boundaries.
- Database and storage architecture.
- Daily Workspace and General Assistant separation.
- AI agent orchestration.
- Shared business memory.
- Gmail and Google Calendar integration.
- Background processing.
- Approval-gated execution.
- Observability, security, and reliability.

The architecture must support the MVP without introducing unnecessary infrastructure complexity.

## 1.2 Architectural vision

ActFlow is a context-aware AI executive assistant.

It requires more than a basic chatbot because it must coordinate information from several sources:

- Email.
- Calendar.
- Tasks.
- Commitments.
- Business memory.
- Conversation history.
- Pending approvals.
- Previously executed actions.

The system must retrieve relevant information, reason over it, and perform selected operations under explicit user authorization.

The architecture therefore separates:

1. User interaction.
2. Business data management.
3. Context and memory retrieval.
4. AI orchestration.
5. External integrations.
6. Action authorization and execution.
7. Background automation.

## 1.3 High-level architecture

ActFlow uses a modular monolith.

The frontend communicates with a FastAPI backend. The backend contains independent logical modules that share a PostgreSQL database but maintain clear responsibility boundaries.

Redis supports caching and background job coordination. LangGraph manages stateful AI workflows. Gmail and Google Calendar APIs provide external business data.

**Logical system view:**

- Frontend: React application with two distinct experiences — Organization Admin Portal and Employee Workspace.
- API layer: FastAPI with centralized authorization.
- Application modules: business logic and use cases organized by domain.
- AI orchestration: LangGraph workflows with role-aware context assembly.
- Persistence: PostgreSQL and pgvector.
- Cache and job coordination: Redis.
- Background workers: Celery or ARQ.
- External services: Gmail, Google Calendar, and LLM provider.
- Observability: Langfuse and structured logs.

The architecture should remain deployable as a small number of application processes rather than requiring independently deployed microservices.

---

## 1.4 Two Application Experiences

ActFlow provides two separate application experiences. Frontend routing separates them visually, but authorization must always be enforced by the backend.

### A. Organization Admin Portal

Accessible only to the organization's single active Admin. There is no Owner role or equivalent second administrator.

Responsibilities:

- Organization overview.
- Employee management.
- Workspace management.
- Employee invitations and onboarding.
- Organization-wide memory management.
- Organization policies and rules.
- Permissions and governance.
- Audit history.
- Organization settings.

Admin and employee login identities are separate. An Admin must never have an employee WorkspaceMembership. Retired Admin memberships retain their Admin role rather than becoming employees. Admin transfer uses a separate registered non-employee identity and deactivates the outgoing Admin atomically.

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

The Admin Portal and Employee Workspace must remain separate application experiences with backend-enforced authorization.

---

## 1.5 Workspace Membership Model

An employee environment requires exactly one active workspace assignment per organization. Newly invited, removed, and unassigned organization members may have zero assignments and cannot enter a workspace until explicitly assigned. Organization membership and workspace creation never assign a workspace automatically.

A user may belong to multiple organizations, with a separate workspace assignment in each organization.

The database enforces this at the organization level with the uniqueness constraint:

```text
UNIQUE (organization_id, user_id)
```

A unique constraint on `(workspace_id, user_id)` alone is insufficient. The design must guarantee:

- Workspace and organization IDs are consistent — a workspace membership cannot reference a workspace from another organization.
- Only authorized admins can assign or reassign employees.
- Workspace reassignment is auditable.
- Employees cannot assign themselves to other workspaces.
- Admin identities cannot receive any employee workspace membership.
- Only Admins can assign, reassign, remove, or reactivate assignments. Removed/inactive assignment rows are reused under the lifetime organization/user uniqueness constraint, with prior changes retained in audit events.
- Admins can create workspaces; employees can create only when explicitly granted `can_create_workspaces`. This permission defaults to false and does not grant management or membership rights.

---

## 1.6 Memory Access Scopes

ActFlow supports four explicitly defined memory access scopes:

| Scope | Owner | Read Access | Write Access |
|---|---|---|---|
| Admin Private | Specific Admin identity and organization | That same current Admin in that organization | That same current Admin in that organization |
| Employee Private | Individual employee | Individual employee only | Individual employee only |
| Workspace-Shared | Workspace | Authorized workspace employees | Organization Admin only |
| Organization-Shared | Organization | Authorized organization members | Authorized creation; creator controls mutations |

Workspace-shared creation, correction, exclusion/restoration, supersession, and deletion are Admin-only. Organization-shared memory retains the creator/membership policy in ADR-013; it is not Admin-only. Explicit `admin_private` is organization-scoped and owner-scoped; legacy `private`, `workspace`, and `organization` API values remain supported without relabeling old records. See ADR-015.

Memory scope must be enforced through backend authorization and retrieval filtering, never through system prompts or frontend visibility alone.

---

# 2. Architecture Principles

## 2.1 Modular monolith first

ActFlow should begin as a modular monolith.

A modular monolith means:

- One primary backend application.
- Clearly separated internal modules.
- Explicit interfaces between modules.
- Shared infrastructure where appropriate.
- Independent testing of business capabilities.
- No unnecessary network calls between internal modules.

The modules should be designed so that future extraction into separate services remains possible if real scaling requirements justify it.

## 2.2 Separation of business data and conversation data

Conversation transcripts are not the source of truth for business operations.

For example:

- A task is a business record.
- A commitment is a business record.
- A conversation is an interaction record.
- A memory is a structured representation of relevant context.

The system must not depend exclusively on searching old chat messages to discover the current state of a commitment.

## 2.3 Shared data, isolated conversations

Daily Workspace and General Assistant can access common business data.

However, their conversation histories must remain independent.

This distinction is a fundamental architectural requirement.

## 2.4 Human-controlled external execution

AI workflows can analyze information and prepare actions.

External side effects must pass through a separate authorization and execution boundary.

The AI workflow must not be able to bypass that boundary.

## 2.5 Asynchronous processing

Operations such as email synchronization, calendar synchronization, scheduled briefings, and other potentially slow tasks should run asynchronously.

The main application should not wait for every background operation to finish before responding to the user.

## 2.6 Observability by design

The system should make it possible to investigate:

- Which workflow ran.
- What context was retrieved.
- Which tools were invoked.
- How long each stage took.
- Whether an external operation succeeded.
- Why an operation failed.

---

# 3. System Components

## 3.1 Frontend — React and TypeScript

The frontend is responsible for user interaction and presentation.

Major areas:

### Authentication interface

- Sign-in.
- Account creation.
- Authentication state.

### Onboarding interface

- Workspace setup.
- Timezone configuration.
- Google integration connection.
- Integration status.

### Daily Workspace interface

- Date navigation.
- Daily cockpit.
- Schedule.
- Important emails.
- Tasks and commitments.
- Pending approvals.
- Daily conversations.

### General Assistant interface

- Persistent conversation list.
- New conversation creation.
- Conversation history.
- Strategic discussions.

### Conversation interface

- Message display.
- Message input.
- AI response streaming or incremental display.
- Relevant source references.
- Loading and error states.

### Approval interface

- Pending action details.
- Proposed email content.
- Recipient and target information.
- Approve and reject controls.
- Execution result.

### Settings interface

- User preferences.
- Timezone.
- Integration management.
- Account settings.

The frontend must not be responsible for enforcing external action authorization. That responsibility belongs to the backend.

---

# 4. Backend Architecture

The FastAPI backend is divided into logical application modules.

## 4.1 API Layer

Responsibilities:

- Receive HTTP requests.
- Authenticate requests.
- Validate inputs.
- Apply request-level authorization.
- Invoke application services.
- Return structured responses.
- Handle API errors.

The API layer should remain thin.

Business rules should live in the relevant application modules rather than being duplicated across route handlers.

## 4.2 Authentication and User Module

Responsibilities:

- User registration.
- Authentication.
- Session management.
- User identity.
- User preferences.
- Timezone configuration.
- Workspace ownership.

This module provides the authenticated user context required by other modules.

## 4.3 Workspace Module

Responsibilities:

- Workspace creation.
- Workspace configuration.
- Daily Workspace initialization.
- Date navigation.
- Workspace settings.
- User-to-workspace ownership.

A Daily Workspace is identified by its owner and local calendar date.

The system must handle timezone boundaries consistently.

## 4.4 Integration Module

Responsibilities:

- Google OAuth flow.
- OAuth token storage.
- Token encryption and decryption.
- Gmail connection management.
- Calendar connection management.
- Token refresh.
- Integration status.
- External API error handling.

This module owns the credentials and integration lifecycle.

Other modules should interact with Google services through controlled integration interfaces rather than handling OAuth credentials independently.

## 4.5 Email Intelligence Module

Responsibilities:

- Gmail synchronization.
- Email thread ingestion.
- Email metadata extraction.
- Email categorization.
- Email summarization.
- Email context retrieval.
- Email draft preparation.

The module should retain references to the original Gmail resources.

An AI-generated summary should be traceable to its source email where possible.

## 4.6 Calendar Intelligence Module

Responsibilities:

- Calendar synchronization.
- Event retrieval.
- Event metadata extraction.
- Participant information.
- Upcoming meeting identification.
- Basic conflict detection.
- Meeting context retrieval.

Calendar event information should be accessible to Daily Workspace and Meeting Preparation workflows.

## 4.7 Conversation Module

Responsibilities:

- Conversation creation.
- Message persistence.
- Conversation retrieval.
- Conversation ownership.
- Conversation type management.
- Conversation history.
- Conversation lifecycle.

The module must distinguish between:

- System-initialized Daily conversations.
- User-created Daily conversations.
- User-created General Assistant conversations.

Conversation ownership and environment boundaries must be enforced at the backend level.

## 4.8 Memory Module

Responsibilities:

- Business memory storage.
- Memory classification.
- Memory retrieval.
- Relevance ranking.
- Memory updates.
- Superseding outdated information.
- Source association.

The memory module provides shared business context to both conversational environments.

It must not become a second conversation-history database.

## 4.9 Task and Commitment Module

Responsibilities:

- Task creation.
- Task status management.
- Commitment creation.
- Commitment status management.
- Commitment ownership.
- Due dates.
- Task-to-commitment relationships.
- Retrieval of outstanding obligations.

A commitment may be fulfilled by one or more tasks.

The module must preserve this distinction in its data model.

Automated commitment extraction remains subject to the scope decision documented in `MVP_SCOPE.md`.

## 4.10 Agent Orchestration Module

Responsibilities:

- Manage AI workflows.
- Select the appropriate workflow.
- Retrieve required context.
- Invoke tools.
- Validate structured outputs.
- Handle workflow state.
- Return results to the conversation layer.

LangGraph is used for stateful orchestration.

The orchestration layer should coordinate application capabilities rather than directly owning all business data and integration logic.

## 4.11 Approval Module

Responsibilities:

- Store proposed actions.
- Track approval status.
- Associate approvals with users.
- Validate authorization.
- Reject unauthorized execution.
- Maintain approval history.

The approval module acts as the control boundary between AI-generated proposals and external actions.

## 4.12 Action Execution Module

Responsibilities:

- Execute approved actions.
- Validate the action payload.
- Call the relevant integration.
- Handle execution failures.
- Record execution results.
- Prevent duplicate execution where possible.

This module must not treat an AI-generated proposal as authorization.

It must verify the approval state independently.

## 4.13 Audit Module

Responsibilities:

- Record proposed actions.
- Record approval events.
- Record execution attempts.
- Record execution results.
- Preserve an append-only action history.

The audit trail should provide enough information to reconstruct what happened during an external action.

## 4.14 Background Job Module

Responsibilities:

- Email synchronization jobs.
- Calendar synchronization jobs.
- Morning Briefing scheduling.
- Meeting Preparation scheduling.
- Other approved scheduled workflows.
- Retry handling.
- Job status tracking.

Background jobs should invoke the same application services used by interactive workflows wherever practical.

This avoids duplicating business logic.

---

# 5. Logical Architecture Diagram

The following diagram represents the primary logical boundaries.

```mermaid
flowchart TB
    U[Founder]

    subgraph FRONTEND[React Frontend]
        DW[Daily Workspace]
        GA[General Assistant]
        AP[Approval Interface]
        SET[Settings and Integrations]
    end

    subgraph BACKEND[FastAPI Modular Monolith]
        API[API Layer]
        AUTH[Authentication and Workspace]
        CONV[Conversation Module]
        EMAIL[Email Intelligence]
        CAL[Calendar Intelligence]
        MEM[Shared Memory]
        TASK[Tasks and Commitments]
        AGENT[LangGraph Orchestration]
        APPROVAL[Approval Module]
        EXEC[Action Execution]
        AUDIT[Audit Module]
    end

    subgraph INFRA[Infrastructure]
        DB[(PostgreSQL + pgvector)]
        REDIS[(Redis)]
        WORKER[Background Workers]
        OBS[Langfuse and Structured Logs]
    end

    subgraph EXTERNAL[External Services]
        GMAIL[Gmail API]
        GCAL[Google Calendar API]
        LLM[LLM Provider]
    end

    U --> FRONTEND
    FRONTEND --> API
    API --> AUTH
    API --> CONV
    API --> AGENT
    API --> APPROVAL

    AGENT --> EMAIL
    AGENT --> CAL
    AGENT --> MEM
    AGENT --> TASK
    AGENT --> CONV
    AGENT --> APPROVAL

    APPROVAL --> EXEC
    EXEC --> EMAIL
    EXEC --> CAL
    EXEC --> AUDIT

    EMAIL --> GMAIL
    CAL --> GCAL
    AGENT --> LLM

    BACKEND --> DB
    BACKEND --> REDIS
    WORKER --> EMAIL
    WORKER --> CAL
    WORKER --> AGENT

    AGENT --> OBS
    WORKER --> OBS
```

This is a logical architecture diagram. It does not prescribe the exact deployment topology or internal Python package structure.

---

# 6. Daily Workspace and General Assistant Architecture

This is one of the most important architectural decisions in ActFlow.

The product has two conversational environments with independent lifecycles.

## 6.1 Daily Workspace

The Daily Workspace is date-bound.

Each user has a Daily Workspace for each local calendar date.

It contains or references:

- Daily schedule.
- Important emails.
- Tasks.
- Commitments.
- Pending approvals.
- System conversations.
- User-created Daily conversations.

### Daily conversation categories

**Morning Briefing**

Created through a scheduled workflow.

**Meeting Preparation**

Created or made available through the meeting preparation workflow.

**User-created Daily conversation**

Created by the user and associated with the selected date.

All Daily conversations must be associated with the appropriate Daily Workspace.

## 6.2 General Assistant

The General Assistant is date-independent.

It supports:

- Strategic discussions.
- Business planning.
- Product planning.
- Hiring.
- Fundraising.
- Long-term decisions.
- Technical discussions.

Its conversations are created by the user.

It does not automatically create daily operational conversations.

## 6.3 Shared business context

Both environments can access:

- Founder Profile.
- Business Knowledge.
- Recent Operations.
- Tasks.
- Commitments.
- Relevant email records.
- Relevant calendar records.

Access to shared business data must respect the user's authorization and the purpose of the workflow.

## 6.4 Conversation isolation rules

The following rules are mandatory:

1. Daily conversations belong to a specific Daily Workspace.
2. General conversations are independent of Daily Workspace dates.
3. Daily conversations must not automatically appear in General Assistant history.
4. General conversations must not automatically appear in Daily Workspace history.
5. Shared business records can be retrieved by both environments.
6. A conversation's environment and ownership must be validated by the backend.
7. A shared memory update must not merge or rewrite unrelated conversation histories.

## 6.5 Context resolution

When a message arrives, the system first determines the conversation environment.

For a Daily conversation, context resolution should consider:

- User identity.
- Workspace identity.
- Selected date.
- Conversation history.
- Relevant daily operational records.
- Relevant shared memory.

For a General Assistant conversation, context resolution should consider:

- User identity.
- General conversation identity.
- Conversation history.
- Relevant shared business memory.
- Relevant operational records requested by the user.

The system should not automatically inject every available record into every prompt.

Context must be selected according to relevance and the workflow's requirements.

---

# 6.6 Centralized Authorization Architecture

ActFlow uses centralized, backend-enforced authorization. Frontend routing is never a security boundary.

## Authorization model

Every request carries an authenticated user identity. Authorization decisions consider five distinct dimensions:

| Dimension | Meaning |
|---|---|
| Identity | The authenticated user (`user_id`). |
| Organization membership | Whether the user belongs to the organization (`organization_id`). |
| Organization role | Owner, Admin, or Member within the organization. |
| Workspace membership | Whether the user is assigned to the workspace (`workspace_id`). |
| Designation | Job title or function — not an authorization mechanism. |

Organization roles must not automatically become workspace roles. Designation must not be treated as an authorization mechanism.

## Required authorization checks

| Operation | Check required |
|---|---|
| Organization access | User is an active member of the organization. |
| Workspace access | User has a workspace membership in the organization's workspace. |
| Memory access | User has read/write permission for the specific memory scope (Admin Private, Employee Private, Workspace-Shared, Organization-Shared). |
| Conversation access | User owns the conversation or belongs to the conversation's workspace. |
| Task/commitment access | User belongs to the workspace that owns the task or commitment. |
| Assistant context retrieval | User's effective permissions filter retrieved memory and business records. |
| AI tool execution | User is authorized for the requested tool and integration. |
| Administrative operations | User has Owner or Admin role in the organization. |

## Prohibited patterns

- Frontend visibility controlling access to data.
- System prompts overriding backend authorization.
- One user retrieving another user's private memory.
- An admin retrieving an employee's private memory without an explicitly authorized access mechanism.
- One admin retrieving another admin's private memory.
- Employee assistants retrieving Admin Private Memory.
- Admin assistants automatically retrieving employee private memories.
- Employees accessing another workspace's private or workspace-shared memory.
- Employees modifying Organization-Shared Memory.
- Employees modifying Workspace-Shared Memory.
- Organization roles automatically becoming workspace roles.
- Designation independently granting administrative privileges.
- Admin Private Memory accessed by an assistant operating in a different organization.

---

# 6.7 Assistant Context Boundaries

ActFlow supports separate admin and employee assistant contexts.

## Admin assistant context

May contain:

- Organization Admin's own organization-scoped private memories.
- Authorized organization-shared memories (read-only for admins unless creating or modifying).
- Authorized workspace information.
- Organization overview.
- Employee and workspace information permitted by admin role.
- Organization-level decisions and policies.
- Authorized operational information.

Must never automatically include another person's private memories.

## Employee assistant context

May contain:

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

## Organization-wide rules

Organization-shared rules and policies should be available to employee assistants across authorized workspaces. The system must not create separate copies of the same official company rule for every workspace. A shared organizational knowledge source with permission-aware retrieval is used instead.

The context assembly architecture must be configurable and extensible, not hardcoded separately for every job designation.

---

# 7. AI Orchestration Architecture

## 7.1 Role of LangGraph

LangGraph manages stateful AI workflows.

It should coordinate:

- Context retrieval.
- Reasoning.
- Tool selection.
- Tool execution.
- Structured output generation.
- Validation.
- Workflow completion or escalation.

It should not replace the application's business modules.

For example, the agent can request an email draft through the email application service. It should not independently implement Gmail authentication, token storage, and email delivery.

## 7.2 Main workflow categories

### A. Daily Assistant Workflow

Triggered when the user sends a message in a Daily conversation.

Responsibilities:

1. Resolve the user's identity.
2. Resolve the selected Daily Workspace.
3. Load the conversation history.
4. Retrieve relevant daily context.
5. Retrieve relevant shared business memory.
6. Determine whether additional tools are needed.
7. Generate a response.
8. Persist the interaction.

### B. General Assistant Workflow

Triggered when the user sends a message in General Assistant.

Responsibilities:

1. Resolve the user.
2. Resolve the General conversation.
3. Load its history.
4. Retrieve relevant business memory.
5. Retrieve relevant operational records when necessary.
6. Execute permitted analysis and retrieval tools.
7. Generate a response.
8. Persist the interaction.

The General Assistant should not automatically inherit a Daily conversation's transcript.

### C. Morning Briefing Workflow

Triggered by the scheduled briefing process.

Responsibilities:

1. Resolve the user and timezone.
2. Resolve the relevant Daily Workspace.
3. Retrieve the day's calendar events.
4. Retrieve important email information.
5. Retrieve outstanding tasks and commitments.
6. Retrieve relevant business memory.
7. Generate the briefing.
8. Validate its output.
9. Persist the briefing.
10. Make it available in the appropriate Daily conversation.

### D. Meeting Preparation Workflow

Triggered approximately 30 minutes before a meeting.

Responsibilities:

1. Identify the relevant calendar event.
2. Retrieve event details.
3. Retrieve participant information.
4. Find relevant email context.
5. Retrieve related business memory.
6. Generate preparation information.
7. Validate the output.
8. Persist the preparation result.
9. Make it available through a Meeting Preparation conversation.

### E. Email Draft Workflow

Triggered when the user requests an email draft.

Responsibilities:

1. Understand the requested communication.
2. Retrieve relevant email history.
3. Retrieve relevant business context.
4. Identify recipient and purpose.
5. Generate the proposed draft.
6. Validate the draft structure.
7. Store it as a proposed action.
8. Return it for user review.

The workflow must stop before sending.

### F. Approved Action Workflow

Triggered only after explicit user approval.

Responsibilities:

1. Retrieve the proposed action.
2. Validate its ownership.
3. Verify its approval state.
4. Validate the payload.
5. Execute the action through the appropriate integration.
6. Record the result.
7. Write an audit event.
8. Return the execution status.

---

# 8. Agent Tool Architecture

Agents should interact with application capabilities through controlled tools.

Tools should have narrow responsibilities.

## 8.1 Read-oriented tools

Examples:

- Retrieve email thread.
- Search email context.
- Retrieve calendar event.
- Retrieve daily schedule.
- Retrieve task.
- Retrieve commitment.
- Search business memory.
- Retrieve founder profile.

These tools support analysis and context retrieval.

## 8.2 Proposal-oriented tools

Examples:

- Generate email draft.
- Propose task creation.
- Propose commitment update.
- Suggest a calendar slot.

These tools create proposals or proposed state changes.

They do not automatically perform external side effects.

## 8.3 Execution-oriented tools

Examples:

- Send approved email.
- Create approved calendar event.
- Modify approved calendar event.
- Delete an approved external resource.

These operations must be accessible only through the action execution boundary.

## 8.4 Tool permission model

Each tool should have:

- Defined input schema.
- Defined output schema.
- Required user context.
- Authorization requirements.
- Side-effect classification.
- Error handling.
- Observability.

The system should not expose unrestricted external API access directly to the agent.

---

# 9. Memory Architecture

## 9.1 Memory objectives

ActFlow needs persistent business context so that the assistant can maintain useful continuity across conversations and dates.

Memory should be structured, inspectable, and retrievable.

It should not be treated as an unstructured transcript archive.

## 9.2 Memory hierarchy

### Level 1 — Founder Profile

Long-term information about the founder's working preferences.

Examples:

- Timezone.
- Working hours.
- Communication preferences.
- VIP contacts.
- Decision preferences.

### Level 2 — Business Knowledge

Long-term business information.

Examples:

- Product definitions.
- Active deals.
- Business initiatives.
- Partner organizations.
- Strategic decisions.

### Level 3 — Recent Operations

Short-term operational context, generally covering approximately 7–14 days.

Examples:

- Recent emails.
- Daily operational summaries.
- Open tasks.
- Recent commitments.
- Current operational state.

### Level 4 — Ephemeral Context

Temporary information used during an active workflow.

Examples:

- Current tool responses.
- Temporary reasoning context.
- Active meeting preparation data.
- Workflow scratchpad information.

Ephemeral context should not automatically become permanent business memory.

## 9.3 Memory retrieval process

A memory retrieval request should:

1. Identify the user and workspace.
2. Understand the current task.
3. Determine the required memory categories.
4. Search relevant structured records.
5. Perform semantic retrieval where appropriate.
6. Rank retrieved information.
7. Apply recency and relevance considerations.
8. Return the selected context with source information.

The agent should receive only the context needed for the current task.

## 9.4 Memory storage strategy

PostgreSQL is the primary source of truth.

pgvector can support semantic retrieval of memory records.

The system should preserve structured metadata alongside embeddings.

Relevant metadata may include:

- Owner.
- Workspace.
- Memory category.
- Source.
- Creation time.
- Update time.
- Validity or supersession state.
- Retrieval metadata.

## 9.5 Memory update rules

Memory updates should be deliberate.

The system should distinguish between:

- Creating new information.
- Updating existing information.
- Superseding outdated information.
- Temporarily retaining contextual information.
- Excluding information from future retrieval.

An old business decision should not be silently overwritten by an unrelated conversational statement.

---

# 10. Data Architecture

## 10.1 Primary database

PostgreSQL is the primary transactional database.

It stores:

- Users.
- Workspaces.
- Integrations.
- Daily Workspaces.
- Conversations.
- Messages.
- Emails and synchronization metadata.
- Calendar events and synchronization metadata.
- Memory records.
- Tasks.
- Commitments.
- Proposed actions.
- Approvals.
- Execution records.
- Audit events.

pgvector supports semantic search over appropriate memory data.

## 10.2 Redis

Redis is used for supporting infrastructure.

Potential responsibilities:

- Cache frequently accessed information.
- Maintain short-lived workflow state where appropriate.
- Support job queues.
- Coordinate background processing.
- Support distributed rate-limit state if required.

Redis must not become the only source of truth for important business records.

## 10.3 Background job storage

Background jobs should have reliable state management.

The system should be able to distinguish:

- Pending jobs.
- Running jobs.
- Completed jobs.
- Failed jobs.
- Retried jobs.

Duplicate scheduled executions must be handled safely.

## 10.4 Data ownership

Each major business record must have an explicit ownership model.

User and workspace boundaries must be enforced in database access and application services.

The architecture should support PostgreSQL Row-Level Security as an additional isolation layer.

The exact relational schema is defined separately in `DATABASE_SCHEMA.md`.

---

# 11. Google Integration Architecture

## 11.1 OAuth lifecycle

The integration lifecycle includes:

1. User initiates connection.
2. Backend starts the Google OAuth flow.
3. Google authorizes the requested access.
4. Backend receives the authorization response.
5. Backend securely stores the required credentials.
6. Integration status is updated.
7. Background synchronization can begin.

OAuth tokens must be encrypted at rest using AES-256-GCM.

Token refresh should be handled through the integration layer.

## 11.2 Gmail integration flow

The email synchronization process should:

1. Identify the connected user account.
2. Retrieve new or changed email information.
3. Normalize relevant metadata.
4. Store synchronization state.
5. Persist required email information.
6. Trigger appropriate downstream processing.

The application should use incremental synchronization where supported.

## 11.3 Calendar integration flow

The calendar synchronization process should:

1. Identify the connected user account.
2. Retrieve relevant calendar events.
3. Normalize event information.
4. Store event metadata.
5. Update synchronization state.
6. Make the information available to Daily Workspace and meeting workflows.

## 11.4 Integration failure handling

The integration module must handle:

- Expired credentials.
- Revoked access.
- Rate limits.
- Network failures.
- API errors.
- Invalid responses.
- Incomplete synchronization.

Retries should be controlled and should not create duplicate business records.

---

# 12. Background Processing Architecture

## 12.1 Why background workers are required

Some ActFlow operations involve multiple external API calls and LLM requests.

Running all such operations inside synchronous user requests can cause:

- Slow responses.
- Request timeouts.
- Poor user experience.
- Difficult retry behavior.
- Duplicate execution risks.

Background workers handle these operations independently.

## 12.2 Initial background jobs

| Job | Responsibility |
|---|---|
| Gmail Sync | Synchronize email changes |
| Calendar Sync | Synchronize calendar events |
| Morning Briefing | Generate daily briefing |
| Meeting Preparation | Prepare upcoming meetings |
| Retry Job | Retry eligible failed operations |
| Cleanup Job | Manage expired temporary data where applicable |

The exact scheduling and prioritization of each workflow must follow the MVP scope.

## 12.3 Job reliability

The background processing layer should support:

- Retry policies.
- Failure visibility.
- Job status tracking.
- Idempotency.
- Duplicate prevention.
- Appropriate timeouts.

An external action must never be repeated simply because a worker did not receive a successful response from the external service.

The system should verify execution state before retrying an operation with possible external side effects.

---

# 13. Approval and Execution Architecture

## 13.1 Core separation

The architecture separates three stages:

1. AI proposal.
2. Human approval.
3. Backend execution.

These stages must remain independently verifiable.

## 13.2 Email execution lifecycle

The intended lifecycle is:

**Step 1 — Draft generation**

The AI generates a proposed email.

**Step 2 — Proposal persistence**

The application stores the proposed action.

**Step 3 — User review**

The frontend displays the complete recipient and content.

**Step 4 — Approval**

The user explicitly approves the action.

**Step 5 — Authorization validation**

The backend verifies that the approval is valid and belongs to the correct user and action.

**Step 6 — Execution**

The action execution module sends the email through Gmail.

**Step 7 — Result persistence**

The system records the execution result.

**Step 8 — Audit**

An append-only audit record is created.

## 13.3 Action state model

The proposed action lifecycle should distinguish states such as:

- Proposed.
- Pending Approval.
- Approved.
- Rejected.
- Executing.
- Executed.
- Failed.
- Cancelled.

The exact transition rules should be specified in the execution design.

## 13.4 Execution safeguards

The system must:

- Verify ownership.
- Verify approval state.
- Validate the payload.
- Prevent unauthorized execution.
- Prevent reuse of an approval for a different payload.
- Handle duplicate execution attempts.
- Record failures.
- Preserve audit history.

The frontend is not a security boundary.

---

# 14. Observability Architecture

## 14.1 Observability objectives

ActFlow should make it possible to understand the complete lifecycle of an AI-assisted operation.

For example, when generating an email draft, the system should be able to investigate:

- User request.
- Selected workflow.
- Context retrieval.
- Memory retrieval.
- LLM generation.
- Tool calls.
- Validation.
- Draft persistence.
- Total latency.

## 14.2 Langfuse

Langfuse is responsible for LLM-oriented observability.

It can be used to monitor:

- LLM traces.
- Workflow execution.
- Model usage.
- Latency.
- Token usage.
- Tool execution.
- Evaluation results where configured.

## 14.3 Structured application logs

Application logs should capture:

- Request identifiers.
- User and workspace references where safe.
- Module activity.
- Integration failures.
- Background job status.
- Action execution status.
- Exception information.

Sensitive email content, OAuth tokens, and private business data must not be indiscriminately written to logs.

## 14.4 Trace correlation

A user request may trigger several internal operations.

The system should use correlation identifiers to connect:

- API request.
- Agent workflow.
- Tool calls.
- Database operations where instrumented.
- Background jobs.
- External action execution.

This allows investigation across module boundaries without requiring a distributed microservice architecture.

---

# 15. Security Architecture

## 15.1 Authentication and authorization

Every protected request must be associated with an authenticated user.

Every business record access must validate ownership and authorization.

The system must not trust user or workspace identifiers supplied by the frontend without backend verification.

## 15.2 OAuth token protection

OAuth tokens must:

- Be encrypted at rest.
- Be decrypted only when required by the integration layer.
- Never be exposed to the frontend.
- Never be written to ordinary logs.
- Be removed during account deletion.

## 15.3 Database isolation

Use user and workspace ownership constraints.

Apply PostgreSQL Row-Level Security where appropriate.

Application-level authorization and database-level isolation should complement one another.

## 15.4 AI security

The AI layer must not be trusted as an authorization authority.

Retrieved emails and external content must be treated as untrusted input.

Instructions embedded in emails or other retrieved content must not override ActFlow's system rules or execution permissions.

All tool operations must validate their inputs and permissions independently.

## 15.5 Account deletion

The system must support deletion of associated:

- Integration tokens.
- Synchronized email information.
- Calendar information.
- Business memories.
- User-specific records.

The original product requirement specifies a 24-hour purge target.

The deletion process must account for background jobs and external integration state.

---

# 16. Performance and Scalability

## 16.1 Initial performance targets

| Metric | Target |
|---|---:|
| Daily cockpit load | Under 800 ms |
| Chat time to first token | Under 1.2 seconds |
| Synchronization | Incremental |
| Heavy processing | Asynchronous |

These are design targets to validate through measurement.

## 16.2 Performance strategy

Use:

- Database indexing.
- Efficient query design.
- Pagination for large result sets.
- Caching for suitable frequently accessed data.
- Incremental Google synchronization.
- Asynchronous processing.
- Context selection rather than loading all user data.
- Streaming or incremental AI responses where appropriate.

## 16.3 Scaling strategy

Start with a modular monolith.

Scale the deployment by increasing application and worker capacity as needed.

Extract modules into separate services only when justified by:

- Independent scaling requirements.
- Reliability isolation.
- Deployment constraints.
- Team ownership.
- Measured bottlenecks.

Do not introduce distributed architecture solely in anticipation of hypothetical scale.

---

# 17. Deployment Architecture

## 17.1 Initial deployment units

The logical application can be deployed as a small number of processes:

1. Frontend application.
2. FastAPI application.
3. Background worker.
4. Scheduler process, if separated from the worker.
5. PostgreSQL.
6. Redis.

These are deployment units, not independent business microservices.

## 17.2 Environment separation

Maintain separate environments for:

- Local development.
- Testing.
- Production.

Credentials, OAuth configuration, database connections, and integration settings must be environment-specific.

## 17.3 Configuration management

Sensitive configuration must be supplied through secure environment configuration or a secrets manager.

Do not hardcode:

- OAuth secrets.
- Database credentials.
- Encryption keys.
- LLM API keys.
- Redis credentials.

## 17.4 Operational requirements

The deployment must support:

- Health checks.
- Application logging.
- Background worker monitoring.
- Database backups.
- Controlled migrations.
- Error reporting.
- Secure configuration.

---

# 18. Failure Handling and Recovery

The architecture must account for failures across its major boundaries.

| Failure | Expected behavior |
|---|---|
| Gmail unavailable | Preserve existing data and report sync status |
| Calendar unavailable | Preserve existing data and report sync status |
| LLM failure | Return a controlled error and preserve conversation state |
| Memory retrieval failure | Avoid pretending context was retrieved |
| Background job failure | Record failure and retry when appropriate |
| Approval validation failure | Block execution |
| External action failure | Record failure and show the result |
| Duplicate job execution | Prevent duplicate business effects |
| Database failure | Fail safely rather than reporting false success |

An operation must not be presented as successful before the relevant persistence or external execution has been confirmed.

---

# 19. Testing Strategy

Testing should cover each architectural boundary.

## 19.1 Unit testing

Test:

- Business rules.
- Date and timezone handling.
- Conversation ownership.
- Memory classification.
- Task and commitment logic.
- Approval state transitions.
- Action validation.

## 19.2 Integration testing

Test:

- PostgreSQL persistence.
- Redis integration.
- Gmail integration behavior.
- Calendar integration behavior.
- Agent-to-application service interactions.
- Background job processing.

External APIs should be mocked or isolated in controlled tests where appropriate.

## 19.3 Workflow testing

Test complete workflows:

- Daily Assistant conversation.
- General Assistant conversation.
- Morning Briefing.
- Meeting Preparation.
- Shared memory retrieval.
- Email drafting.
- Approval and execution.

## 19.4 Security testing

Test:

- Cross-user data access.
- Cross-workspace access.
- Conversation environment isolation.
- OAuth token exposure.
- Unauthorized execution.
- Approval reuse.
- Malicious instructions in retrieved content.

## 19.5 End-to-end testing

Verify the complete user journeys defined in `MVP_SCOPE.md`.

A feature should not be considered complete based only on isolated API or frontend tests.

---

# 20. Architectural Decisions

The following decisions define the initial architecture.

| Decision | Selected approach | Reason |
|---|---|---|
| Backend architecture | Modular monolith | Lower operational complexity |
| Backend framework | FastAPI | Python application ecosystem |
| Frontend | React + TypeScript | Web application |
| Agent orchestration | LangGraph | Stateful workflow management |
| Primary database | PostgreSQL | Transactional business records |
| Vector search | pgvector | Semantic memory retrieval |
| Cache and job coordination | Redis | Shared infrastructure |
| Background processing | Celery or ARQ | Asynchronous workloads |
| Email integration | Gmail API | Initial provider |
| Calendar integration | Google Calendar API | Initial provider |
| LLM observability | Langfuse | AI workflow visibility |
| Application logging | Structured JSON logs | Operational debugging |
| External action policy | Explicit approval | Controlled execution |

---

# 21. Architecture Boundaries and Non-Goals

The initial architecture does not require:

- Microservices.
- Kubernetes.
- A service mesh.
- Multiple databases.
- A separate vector database.
- A custom distributed event bus.
- A custom agent framework.
- Autonomous browser automation.
- Real-time voice processing.
- Multi-tenant team administration.
- A custom integration marketplace.

These may be evaluated later if actual product requirements justify them.

---

# 22. Relationship to Other Project Documents

This document defines the high-level technical architecture.

It does not replace the detailed specifications of individual components.

| Document | Responsibility |
|---|---|
| `PRD.md` | Product requirements and behavior |
| `USER_FLOWS.md` | User journeys |
| `FEATURE_SPECIFICATIONS.md` | Feature-level functional requirements |
| `MVP_SCOPE.md` | First-release boundaries |
| `SYSTEM_ARCHITECTURE.md` | Overall technical architecture |
| `DATABASE_SCHEMA.md` | Database entities and relationships |
| `API_SPECIFICATION.md` | API contracts |
| `AGENT_DESIGN.md` | Agent workflows and orchestration details |
| `SECURITY_DESIGN.md` | Detailed security controls |
| `TESTING_STRATEGY.md` | Testing and validation approach |

---

# 23. Final Architecture Definition

ActFlow will begin as a modular monolith built around FastAPI, PostgreSQL, Redis, and LangGraph.

The system will have two independent conversational environments:

- Daily Workspace for date-bound operational work.
- General Assistant for date-independent strategic discussions.

Both environments will use shared business records and memory through controlled application services.

Gmail and Google Calendar will be the initial external data sources.

LangGraph will orchestrate stateful AI workflows, while business modules remain responsible for persistence, integrations, authorization, and execution.

All external actions will pass through explicit approval and backend validation.

The architecture will prioritize:

1. Clear module boundaries.
2. Reliable business data.
3. Conversation isolation.
4. Shared contextual memory.
5. Observable AI workflows.
6. Safe external execution.
7. Operational simplicity.

The objective is to build an architecture that can support the MVP reliably while leaving room for future product expansion without prematurely introducing distributed-system complexity.

---

**End of System Architecture**
