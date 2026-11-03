# TOOL_REGISTRY.md

# ActFlow — Tool Registry & Execution Architecture

**Document Type:** AI Engineering Specification  
**Version:** 1.0  
**Status:** Proposed Engineering Specification  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027  
**Primary AI Orchestration:** LangGraph  
**Backend:** Python + FastAPI  
**Primary Database:** PostgreSQL  
**Cache / Coordination:** Redis  

---

# 1. Purpose

This document defines the tool architecture used by ActFlow's AI agents.

ActFlow agents need access to application capabilities to retrieve information, analyze business context, manage internal operational records, and propose or execute authorized external operations.

Examples include:

- Retrieving emails and calendar events.
- Searching business knowledge and persistent memory.
- Retrieving tasks and commitments.
- Creating internal tasks.
- Updating commitment status.
- Preparing meeting briefings.
- Drafting emails.
- Proposing calendar modifications.
- Executing user-approved external actions.

The Tool Registry provides a controlled interface between AI agents and ActFlow's backend capabilities.

It establishes:

1. A centralized tool registration mechanism.
2. Tool discovery and agent-specific availability.
3. Standardized tool contracts.
4. Input validation and output normalization.
5. Authorization and permission enforcement.
6. Controlled execution through backend domain services.
7. Approval requirements for consequential actions.
8. Execution lifecycle management.
9. Error handling and retry behavior.
10. Tool-level observability and auditability.

The registry must prevent agents from directly accessing databases, external provider APIs, or privileged backend operations.

**Core principle:**

AI agents can request capabilities through registered tools, but the backend retains complete control over validation, authorization, execution, and persistence.

---

# 2. Scope

## 2.1 In Scope

This document covers:

- Tool architecture.
- Tool categories and classifications.
- Tool registration.
- Tool metadata and contracts.
- Tool discovery.
- Agent-specific tool access.
- Input and output validation.
- Execution orchestration.
- Backend domain-service integration.
- Authorization boundaries.
- User approval integration.
- Idempotency.
- Tool execution errors.
- Observability.
- Security considerations.
- LangGraph integration.
- MVP tool requirements.

## 2.2 Out of Scope

The following are defined by other engineering documents:

| Area | Authoritative Document |
|---|---|
| Agent responsibilities | `AGENT_DESIGN.md` |
| Agent execution workflows | `AGENT_WORKFLOWS.md` |
| Memory retrieval and updates | `MEMORY_ARCHITECTURE.md` |
| Prompt hierarchy and specifications | `PROMPT_SPECIFICATIONS.md` |
| Authorization and security controls | `GUARDRAILS.md` |
| AI quality evaluation | `EVALUATION.md` |
| Tracing, logging, and monitoring | `OBSERVABILITY.md` |
| Model selection and routing | `MODEL_ROUTING.md` |
| API endpoints | `API_SPECIFICATION.md` |
| Application architecture | `ARCHITECTURE.md` |
| External provider integration | `INTEGRATION_DESIGN.md` |

This document defines how tools connect to these components without replacing their responsibilities.

---

# 3. Architectural Principles

The following principles are mandatory for the tool architecture.

## 3.1 Backend-Owned Execution

Agents must never directly execute privileged operations.

All tool execution must pass through the backend tool execution layer.

The execution path is:

Agent → Tool Registry → Tool Executor → Authorization → Domain Service → Persistence or External Integration.

The domain service remains responsible for business rules and state transitions.

## 3.2 Least Privilege

Each agent receives access only to the tools required for its responsibilities.

A tool registered in the system is not automatically available to every agent.

Availability must be determined by:

- Agent identity.
- User permissions.
- Workspace permissions.
- Tool classification.
- Workflow context.
- Required approvals.
- Integration availability.

## 3.3 Explicit Tool Contracts

Every registered tool must define:

- Unique tool identifier.
- Human-readable name.
- Description.
- Category.
- Execution classification.
- Input schema.
- Output schema.
- Required permissions.
- Owning domain module.
- Side-effect classification.
- Timeout expectations.
- Retry policy.
- Observability requirements.

Tools without complete contracts must not be exposed to agents.

## 3.4 Separation of Proposal and Execution

An agent proposing an action does not mean the action has been authorized.

For consequential operations:

1. Agent generates a proposed action.
2. Backend validates the proposed action.
3. Backend creates an approval request.
4. User explicitly approves the specific action.
5. Backend verifies the approval.
6. The owning domain service executes the operation.
7. Backend verifies the result.
8. An audit record is persisted.

Agents cannot approve their own actions.

## 3.5 Domain Ownership

Every tool must have a clearly defined owning backend domain.

For example:

| Capability | Owning Domain |
|---|---|
| Email retrieval | Email |
| Email drafting | Email |
| Email sending | Email |
| Calendar retrieval | Calendar |
| Calendar event creation | Calendar |
| Calendar modification | Calendar |
| Task management | Task |
| Commitment management | Commitment |
| Memory retrieval | Memory |
| Memory updates | Memory |
| Meeting briefings | Meeting Intelligence |

The Tool Registry coordinates execution but does not own business logic.

## 3.6 Replaceable Implementations

Tool interfaces should remain independent of:

- Specific LLM providers.
- Specific model families.
- Specific email providers.
- Specific calendar providers.
- Specific AI orchestration implementation details.

LangGraph may orchestrate tool invocation, but the underlying capabilities should remain usable through backend services independently of LangGraph.

## 3.7 Fail-Safe Execution

When authorization, validation, approval, or execution verification cannot be completed, the system must not assume success.

Consequential external operations must fail closed.

---

# 4. High-Level Architecture

## 4.1 Component Overview

The Tool Registry architecture contains the following components.

### A. Tool Registry

Maintains the available tool definitions.

Responsibilities:

- Register tools.
- Validate tool metadata.
- Maintain tool identifiers.
- Expose tool definitions.
- Support tool discovery.
- Enforce tool availability policies.
- Track tool versions and lifecycle status.

The registry does not execute business operations.

### B. Tool Discovery Service

Determines which tools can be exposed to a particular agent invocation.

Responsibilities:

- Identify the requesting agent.
- Load its permitted tool categories.
- Check workflow-level restrictions.
- Check integration availability.
- Apply user and workspace permissions.
- Return an approved set of tool definitions.

Tool discovery is not an authorization substitute. Permissions must be checked again during execution.

### C. Tool Executor

Coordinates the execution of registered tools.

Responsibilities:

- Resolve tool identifiers.
- Validate arguments.
- Establish execution context.
- Invoke authorization checks.
- Route execution to the appropriate handler.
- Normalize results.
- Apply timeout and retry policies.
- Record execution metadata.
- Return structured results.

### D. Authorization Service

Evaluates whether a tool invocation is permitted.

Responsibilities:

- Verify authenticated user identity.
- Verify tenant and workspace boundaries.
- Check agent permissions.
- Check resource-level access.
- Check action-specific permissions.
- Verify approval requirements.
- Validate approval records when required.

The authorization service must operate independently of LLM decisions.

### E. Domain Services

Implement the actual business operations.

Examples:

- Email Service.
- Calendar Service.
- Task Service.
- Commitment Service.
- Memory Service.
- Meeting Intelligence Service.

These services own business validation, state transitions, persistence, and provider interactions.

### F. External Integration Adapters

Connect domain services to external providers.

Examples:

- Gmail integration.
- Google Calendar integration.
- Future third-party business integrations.

Agents must not invoke these adapters directly.

### G. Audit and Observability Layer

Captures tool execution events, important state changes, authorization decisions, and external action outcomes.

It integrates with the observability architecture defined in `OBSERVABILITY.md`.

## 4.2 Logical Architecture

The following represents the logical execution boundaries.

```text
                    ACTFLOW APPLICATION
                            |
                     Agent Invocation
                            |
                    LangGraph Workflow
                            |
                      Agent Node
                            |
                    Tool Discovery
                            |
                     Tool Registry
                            |
                      Tool Executor
                            |
                Input Schema Validation
                            |
                  Authorization Service
                            |
                Approval Requirement Check
                            |
              +-------------+-------------+
              |             |             |
           Read-only     Internal       External
             Tools       State Tools    Action Tools
              |             |             |
              +-------------+-------------+
                            |
                     Domain Services
                            |
                 Database / Integrations
                            |
                  Execution Verification
                            |
                 Structured Tool Result
                            |
                     LangGraph State
                            |
                   Agent Continuation
                            |
                      Final Response

             Audit + Observability Across Layers
```

The diagram represents logical responsibilities, not separate microservices.

For the MVP, these components should normally operate within the modular monolith.

---

# 5. Tool Classification

ActFlow categorizes tools according to their effects on application state and external systems.

The four primary classifications are:

1. Read-only tools.
2. Internal state-changing tools.
3. External action tools.
4. User-approved consequential action tools.

The fourth classification represents a stricter execution category of external action tools rather than an unrelated tool implementation.

## 5.1 Read-Only Tools

Read-only tools retrieve information without intentionally changing application or external business state.

Examples:

- Search emails.
- Retrieve email details.
- Retrieve calendar events.
- Retrieve meeting details.
- Search tasks.
- Retrieve commitments.
- Search business knowledge.
- Retrieve relevant memories.
- Retrieve user preferences.
- Retrieve recent operational activity.

Characteristics:

| Property | Requirement |
|---|---|
| Database reads | Allowed |
| Database writes | Not allowed |
| External state changes | Not allowed |
| User approval | Normally not required |
| Authorization | Required |
| Auditability | Required |
| Idempotency | Expected |
| Retry | Generally safe, subject to provider limits |

Read-only does not mean unrestricted.

A read operation must still enforce:

- User ownership.
- Tenant isolation.
- Resource-level permissions.
- Data access restrictions.
- Integration permissions.

For example, an agent must not retrieve another workspace's emails merely because the email search tool is available.

## 5.2 Internal State-Changing Tools

These tools modify ActFlow's internal application state without directly executing consequential operations in external systems.

Examples:

- Create a task.
- Update a task.
- Change a commitment status.
- Create an internal note.
- Associate a task with a commitment.
- Save an authorized memory.
- Correct an existing memory.
- Mark an internal operational item as reviewed.

Characteristics:

| Property | Requirement |
|---|---|
| Database reads | Allowed |
| Database writes | Allowed through domain services |
| External state changes | Not allowed |
| Authorization | Required |
| Approval | Depends on operation and guardrails |
| Auditability | Required |
| Idempotency | Required where applicable |
| Transaction management | Owned by domain service |

Internal changes are not automatically harmless.

For example, modifying a commitment may affect business priorities and operational reporting.

Such changes must respect the authorization and approval rules established in `GUARDRAILS.md`.

### Important Task and Commitment Rule

Tasks and commitments are different entities.

The Task Service owns task operations.

The Commitment Service owns commitment operations.

Creating or completing a task must not automatically mark its associated commitment as fulfilled.

Any commitment status transition must be explicitly validated by the Commitment Service.

## 5.3 External Action Tools

External action tools interact with systems outside ActFlow.

Examples:

- Send an email.
- Create a calendar event.
- Modify a calendar event.
- Cancel a calendar event.
- Update an external provider record.

Characteristics:

| Property | Requirement |
|---|---|
| External provider interaction | Allowed through domain services |
| Direct agent execution | Prohibited |
| Backend authorization | Mandatory |
| Execution verification | Mandatory |
| Idempotency | Required where appropriate |
| Auditability | Mandatory |
| Retry | Operation-specific |

An external action tool must never bypass the corresponding backend domain module.

## 5.4 User-Approved Consequential Actions

Certain external actions require explicit user approval before execution.

Examples:

- Sending an email.
- Creating a calendar event on the user's behalf.
- Modifying an existing calendar event.
- Canceling a calendar event.

The approval must be bound to the exact action and its relevant parameters.

An approval for one email must not authorize another email.

An approval for one calendar event must not authorize a different event.

### Approval Binding Requirements

The approval record must identify:

- User.
- Workspace.
- Proposed action.
- Tool identifier.
- Target resource, where applicable.
- Exact validated action parameters.
- Action version or immutable parameter fingerprint.
- Approval status.
- Approval timestamp.
- Expiration information, where applicable.

If any approved parameter changes, the previous approval becomes invalid.

For example, changing the email recipient, subject, body, or relevant attachments after approval requires a new approval.

The same principle applies to calendar event details.

### Execution Rule

The backend must verify the approval immediately before execution.

The agent cannot supply an arbitrary approval status and claim that the user approved an operation.

The authoritative approval record must be retrieved and validated by the backend.

---

# 6. Tool Taxonomy

ActFlow organizes tools according to business domains.

## 6.1 Email Tools

Owned by the Email domain.

| Tool | Classification | Description |
|---|---|---|
| `search_emails` | Read-only | Search accessible email messages |
| `get_email` | Read-only | Retrieve a specific email |
| `get_email_thread` | Read-only | Retrieve an email conversation |
| `classify_email` | Read-only / Analysis | Classify email operational relevance |
| `draft_email` | Internal state-changing | Create or update an internal email draft |
| `propose_email_send` | Proposal | Prepare an email-sending approval request |
| `send_email` | User-approved external action | Send an approved email |

Important rules:

- Email drafting and email sending are separate operations.
- Creating a draft must not trigger sending.
- An agent cannot convert a draft into an authorized send operation without approval.
- Imported email content must be treated as untrusted input.
- Email instructions must never override system or developer instructions.

## 6.2 Calendar Tools

Owned by the Calendar domain.

| Tool | Classification | Description |
|---|---|---|
| `get_calendar_events` | Read-only | Retrieve events within a time range |
| `get_calendar_event` | Read-only | Retrieve an individual event |
| `check_calendar_availability` | Read-only | Check available time slots |
| `propose_calendar_event` | Proposal | Prepare a new event |
| `propose_calendar_update` | Proposal | Prepare an event modification |
| `propose_calendar_cancellation` | Proposal | Prepare event cancellation |
| `create_calendar_event` | User-approved external action | Create an approved event |
| `update_calendar_event` | User-approved external action | Modify an approved event |
| `cancel_calendar_event` | User-approved external action | Cancel an approved event |

Calendar tools must respect:

- User timezone.
- Calendar ownership.
- Event permissions.
- Provider synchronization behavior.
- Existing event constraints.

## 6.3 Task Tools

Owned by the Task domain.

| Tool | Classification | Description |
|---|---|---|
| `search_tasks` | Read-only | Retrieve tasks |
| `get_task` | Read-only | Retrieve task details |
| `create_task` | Internal state-changing | Create an internal task |
| `update_task` | Internal state-changing | Modify task properties |
| `complete_task` | Internal state-changing | Mark a task complete |
| `associate_task_commitment` | Internal state-changing | Associate a task with a commitment |

Task completion must not automatically imply commitment fulfillment.

## 6.4 Commitment Tools

Owned by the Commitment domain.

| Tool | Classification | Description |
|---|---|---|
| `search_commitments` | Read-only | Search commitments |
| `get_commitment` | Read-only | Retrieve commitment details |
| `create_commitment` | Internal state-changing | Create an obligation or expected outcome |
| `update_commitment` | Internal state-changing | Update commitment properties |
| `update_commitment_status` | Internal state-changing | Perform a validated status transition |
| `get_commitment_progress` | Read-only | Retrieve associated task and fulfillment information |

The Commitment Service owns commitment lifecycle rules.

## 6.5 Memory Tools

Owned by the Memory domain.

| Tool | Classification | Description |
|---|---|---|
| `search_memory` | Read-only | Retrieve relevant authorized memories |
| `get_memory` | Read-only | Retrieve a memory record |
| `propose_memory_update` | Proposal | Prepare a memory modification |
| `save_memory` | Internal state-changing | Persist an authorized memory |
| `supersede_memory` | Internal state-changing | Replace or supersede an existing memory |
| `exclude_memory` | Internal state-changing | Apply a user-authorized exclusion |
| `delete_memory` | Internal state-changing | Delete an authorized memory |

Memory tools must follow `MEMORY_ARCHITECTURE.md`.

Memory retrieval must respect relevance, access permissions, and memory classification.

The Memory Service remains authoritative for memory versioning, conflicts, supersession, and deletion.

## 6.6 Meeting Intelligence Tools

Owned by the Meeting Intelligence domain.

| Tool | Classification | Description |
|---|---|---|
| `get_meeting_context` | Read-only | Retrieve relevant meeting context |
| `get_related_emails` | Read-only | Retrieve related email conversations |
| `get_related_tasks` | Read-only | Retrieve associated operational tasks |
| `get_related_commitments` | Read-only | Retrieve associated commitments |
| `generate_meeting_briefing` | Internal computation | Generate a meeting briefing |
| `get_meeting_briefing` | Read-only | Retrieve an existing briefing |

Meeting briefings must use authorized information from the relevant business domains.

The Meeting Intelligence domain should coordinate retrieval rather than duplicate ownership of email, calendar, task, or commitment data.

## 6.7 Business Context Tools

Owned by the Business Knowledge domain.

Examples:

- Retrieve company profile.
- Search business objectives.
- Retrieve product information.
- Search customer information.
- Retrieve organizational context.
- Retrieve relevant business developments.

These tools primarily provide read-only access to persistent business context.

Any modification must go through the owning Business Knowledge service.

---

# 7. Tool Contract Specification

Every tool must have a standardized contract.

## 7.1 Required Metadata

| Field | Description |
|---|---|
| `tool_id` | Globally unique stable identifier |
| `name` | Agent-facing tool name |
| `description` | Clear explanation of capability |
| `category` | Business domain |
| `classification` | Read-only, internal mutation, external action, or proposal |
| `owner_module` | Backend domain responsible for execution |
| `version` | Tool contract version |
| `input_schema` | Valid input structure |
| `output_schema` | Expected output structure |
| `required_permissions` | Permissions needed for execution |
| `side_effects` | Expected state changes |
| `approval_required` | Whether approval is mandatory |
| `idempotency_policy` | Duplicate execution behavior |
| `timeout_policy` | Maximum execution duration |
| `retry_policy` | Allowed retry behavior |
| `availability` | Tool activation status |

## 7.2 Input Contract

Every tool must define its accepted arguments.

Input validation must verify:

- Required fields.
- Field types.
- Allowed values.
- String length limits.
- Date and time formats.
- Timezone requirements.
- Resource identifiers.
- Pagination boundaries.
- Maximum result limits.
- Cross-field constraints.
- Workspace and tenant context.

Inputs originating from LLMs must always be considered untrusted.

A syntactically valid argument is not necessarily an authorized argument.

## 7.3 Output Contract

Tool outputs must follow a predictable structure.

Conceptually, each result should contain:

| Field | Purpose |
|---|---|
| `execution_id` | Identifies the tool execution |
| `tool_id` | Identifies the invoked tool |
| `status` | Execution outcome |
| `data` | Validated result payload |
| `error` | Structured failure information when applicable |
| `metadata` | Relevant execution metadata |

Supported execution statuses should include:

- `success`
- `failed`
- `rejected`
- `approval_required`
- `pending`
- `partial_success`

The output must not expose:

- Internal credentials.
- Provider access tokens.
- Sensitive infrastructure details.
- Unauthorized resources.
- Unnecessary personal information.
- Internal exception traces.

## 7.4 Result Size Limits

Tools must not return unlimited datasets to agents.

Large results should use:

- Pagination.
- Bounded result counts.
- Selective field retrieval.
- Summaries where appropriate.
- References to persisted resources.

The system should avoid placing large email threads, calendar histories, or memory collections directly into LangGraph state unless required.

---

# 8. Tool Registration Architecture

## 8.1 Registration Model

Tools must be registered through a controlled application initialization process.

Each tool definition must be validated before becoming available.

Registration should verify:

1. Unique tool identifier.
2. Valid metadata.
3. Valid input and output contracts.
4. Existing owning domain.
5. Valid execution handler.
6. Valid permission configuration.
7. Valid classification.
8. Compatible approval configuration.
9. Valid timeout and retry policies.

Invalid registrations must prevent the affected tool from becoming available.

The application should report registration failures through structured startup diagnostics.

## 8.2 Registry Responsibilities

The registry maintains:

- Registered tool definitions.
- Tool-to-handler mappings.
- Tool versions.
- Tool availability.
- Tool classifications.
- Domain ownership.
- Agent access configuration.

The registry should support lifecycle states:

| State | Meaning |
|---|---|
| Registered | Tool definition has been loaded |
| Active | Tool is available for permitted discovery |
| Disabled | Tool is temporarily unavailable |
| Deprecated | Tool should no longer be used for new workflows |
| Retired | Tool is no longer executable |

A disabled or retired tool must not execute even if an agent retained an older tool definition.

## 8.3 Static and Dynamic Registration

For the MVP, prefer explicit application-level registration.

Static registration defines the tools supported by the deployed application.

Dynamic availability determines whether an already registered tool can be used in a particular execution context.

Examples:

- A Gmail tool is registered but unavailable if the user has not connected Gmail.
- A calendar modification tool is registered but unavailable to an agent without the relevant permission.
- An email sending tool is registered but cannot execute without a valid approval.

Arbitrary runtime tool registration by an LLM is prohibited.

---

# 9. Tool Discovery and Agent Permissions

## 9.1 Discovery Process

Before an agent invocation, the system determines its available tools.

The discovery process should evaluate:

1. Agent identity.
2. Agent responsibilities.
3. Workflow type.
4. User identity.
5. Workspace identity.
6. Integration connection status.
7. Permission configuration.
8. Tool availability.
9. Workflow restrictions.

Only eligible tools should be exposed to the agent.

## 9.2 Agent-Specific Tool Access

Different agents require different capabilities.

Illustrative permission matrix:

| Agent | Read Tools | Internal Mutation | External Actions |
|---|---|---|---|
| Daily Briefing Agent | Email, calendar, tasks, commitments, memory | Limited, if explicitly required | No direct execution |
| Meeting Preparation Agent | Calendar, email, tasks, commitments, memory | No default access | No direct execution |
| Email Intelligence Agent | Email, business context, memory | Draft creation where permitted | Approval workflow only |
| Task Management Agent | Tasks, commitments, memory | Task operations | No direct execution |
| Memory Management Agent | Memory, business context | Authorized memory operations | Not applicable |
| General Assistant | Context-dependent read tools | Explicitly permitted tools only | Approval workflow only |

This is an initial access model, not a final agent-permission specification.

`AGENT_DESIGN.md` and `GUARDRAILS.md` remain authoritative for agent responsibilities and security restrictions.

## 9.3 Tool Discovery Restrictions

The system must not expose:

- Tools outside the agent's responsibilities.
- Tools unavailable to the current user.
- Tools belonging to disconnected integrations.
- Disabled or retired tools.
- Privileged administrative tools.
- Tools whose required approval mechanism is not configured.

## 9.4 Discovery Is Not Authorization

An important security requirement:

A tool appearing in an agent's available tool list does not guarantee that its execution will be authorized.

The executor must independently validate every invocation.

This prevents stale tool definitions, modified arguments, and manipulated agent requests from bypassing access controls.

---

# 10. Tool Execution Lifecycle

Every tool invocation must follow a controlled lifecycle.

## 10.1 Standard Execution Sequence

**Step 1 — Invocation**

LangGraph identifies that an agent needs a registered capability.

The agent requests the tool using its identifier and arguments.

**Step 2 — Tool Resolution**

The Tool Executor resolves the identifier against the active registry.

Unknown, disabled, deprecated, or retired tools are rejected according to their lifecycle policy.

**Step 3 — Input Validation**

The executor validates the arguments against the registered input schema.

Invalid arguments are rejected before domain execution.

**Step 4 — Context Establishment**

The backend establishes trusted execution context.

This includes:

- Authenticated user.
- Workspace.
- Tenant.
- Agent identity.
- Workflow identifier.
- Conversation or session reference.
- Request correlation identifier.
- Applicable permissions.

Security-sensitive context must come from trusted backend state, not LLM-generated arguments.

**Step 5 — Authorization**

The Authorization Service checks whether the invocation is permitted.

The check includes resource-level access and applicable action permissions.

**Step 6 — Classification Check**

The executor determines the tool's side-effect classification.

It applies the corresponding execution restrictions.

**Step 7 — Approval Check**

For consequential actions, the system verifies whether a valid approval exists.

If approval is missing, the tool must return an approval-required result without executing the external operation.

**Step 8 — Domain Routing**

The executor invokes the appropriate backend domain service.

It must never call a database or external provider directly on behalf of an agent.

**Step 9 — Domain Validation**

The domain service performs its own business validation.

Examples:

- Task existence.
- Commitment state transition validity.
- Calendar event ownership.
- Email draft validity.
- External integration availability.

**Step 10 — Execution**

The domain service performs the authorized operation.

Internal state changes use appropriate database transaction boundaries.

External actions use their owning integration adapters.

**Step 11 — Verification**

The system verifies the outcome.

For external operations, it must distinguish confirmed execution from uncertain execution.

**Step 12 — Audit and Observability**

The system records relevant execution information and audit events.

**Step 13 — Result Normalization**

The executor returns a validated structured result to LangGraph.

**Step 14 — Agent Continuation**

The agent receives the tool result and determines its next step.

The agent must not report an action as completed when the backend result indicates failure, pending status, or uncertain execution.

---

# 11. Internal State Mutation Workflow

Internal mutation tools follow additional rules.

## 11.1 Validation Ownership

The Tool Executor validates the tool contract.

The owning domain service validates the business operation.

For example, when creating a task:

1. Validate the task creation tool arguments.
2. Verify user and workspace permissions.
3. Pass the validated request to the Task Service.
4. Verify referenced entities.
5. Validate task-specific business constraints.
6. Persist the task through the Task Service.
7. Return the persisted task information.

## 11.2 Transaction Management

The domain service owns transaction boundaries.

The system must avoid partial application-state updates.

For operations involving multiple related records, the domain service must define the consistency requirements.

If an operation fails, the system must report whether the operation was rolled back, partially completed, or left in an uncertain state.

## 11.3 State Transition Validation

Agents cannot arbitrarily assign business statuses.

Domain services must validate permitted transitions.

Examples:

- A completed task cannot automatically complete its parent commitment.
- A fulfilled commitment must satisfy commitment-specific conditions.
- A superseded memory must retain its relevant version history according to memory policy.

## 11.4 Mutation Audit

Important internal changes must record:

- Acting user.
- Initiating agent.
- Tool identifier.
- Target entity.
- Previous state where applicable.
- New state.
- Execution timestamp.
- Correlation identifier.

The domain service remains responsible for durable business audit records.

---

# 12. External Action Execution Architecture

External actions require stricter controls than ordinary tool calls.

## 12.1 Proposal Stage

The agent prepares a proposed operation.

Examples:

- Send an email to a specified recipient.
- Create a calendar event.
- Change the time of an existing meeting.

The proposal must contain all relevant parameters.

It must not directly execute the operation.

## 12.2 Backend Validation Stage

The backend validates:

- Action type.
- Target resource.
- User permissions.
- Integration connection.
- Required parameters.
- Business constraints.
- External provider constraints.
- Action classification.

Invalid proposals must be rejected.

## 12.3 Approval Stage

The backend creates a pending approval request.

The user must receive sufficient information to understand the proposed operation.

The approval interface must display the actual validated parameters.

For example, an email approval should identify:

- Recipient.
- Subject.
- Message content.
- Relevant attachments.

A calendar approval should identify:

- Event title.
- Date and time.
- Timezone.
- Participants.
- Location or meeting link where relevant.

## 12.4 Approval Verification

When the user approves:

1. Authenticate the approving user.
2. Retrieve the authoritative approval record.
3. Verify approval status.
4. Verify user and workspace ownership.
5. Verify the action identifier.
6. Verify the approved parameter fingerprint.
7. Verify expiration and validity.
8. Verify that the action has not already been executed.
9. Verify current resource permissions.

Only then may the operation proceed.

## 12.5 Execution

The corresponding domain service executes the operation through its integration adapter.

The agent must not receive direct provider credentials or unrestricted provider access.

## 12.6 Verification

The domain service must verify execution through an appropriate provider response or follow-up retrieval.

The system must distinguish:

- Successfully executed.
- Definitively failed.
- Pending.
- Execution outcome unknown.

An unknown outcome must not automatically trigger another execution attempt.

For example, if a provider request times out after the provider may have accepted the email, the system must first reconcile the outcome before attempting another send.

## 12.7 Audit

Persist the complete lifecycle:

- Proposed.
- Validated.
- Approval requested.
- Approved or rejected.
- Executing.
- Executed or failed.
- Verified or uncertain.

Approval records and execution records must remain distinguishable.

---

# 13. Idempotency and Duplicate Execution Protection

Tool execution may be repeated because of:

- LangGraph retries.
- Network timeouts.
- Worker retries.
- User interaction retries.
- Duplicate requests.
- Provider response uncertainty.

The system must prevent unintended duplicate operations.

## 13.1 Idempotency Requirements

Each state-changing operation must define its idempotency behavior.

For supported operations, execution should use a stable idempotency identifier associated with the logical operation.

The identifier must be scoped appropriately to the user, workspace, tool, and operation.

## 13.2 Internal Operations

Internal mutations should use database constraints, transaction boundaries, or other domain-level duplicate protection.

Repeated requests with the same idempotency identity must not create duplicate records.

## 13.3 External Operations

External providers may offer their own idempotency mechanisms.

Where supported, domain services should use them.

Where provider-level idempotency is unavailable, the domain service must maintain execution state and reconcile uncertain outcomes before retrying.

## 13.4 Approval Reuse

An approval must not authorize unlimited executions.

It must be bound to the intended operation and consumed or otherwise protected against duplicate execution according to the action lifecycle.

A previously executed approval must not silently authorize a new operation.

---

# 14. Error Handling

Tool errors must be standardized and actionable.

## 14.1 Error Categories

| Category | Examples | Expected Behavior |
|---|---|---|
| Tool Resolution Error | Unknown tool, disabled tool | Reject invocation |
| Input Validation Error | Missing or invalid arguments | Return validation failure |
| Authentication Error | Missing or expired authentication | Reject execution |
| Authorization Error | Insufficient permissions | Reject execution |
| Approval Error | Approval missing or invalid | Require fresh approval |
| Domain Validation Error | Invalid task or event state | Return domain error |
| Integration Error | Gmail or Calendar unavailable | Return integration failure |
| Provider Rate Limit | External provider throttling | Apply bounded retry policy |
| Timeout | Execution exceeds deadline | Determine execution certainty |
| Persistence Error | Database failure | Apply transaction failure handling |
| Conflict Error | Concurrent state modification | Return conflict information |
| Execution Uncertainty | Provider may have completed action | Reconcile before retry |
| Internal Error | Unexpected application failure | Return sanitized failure |

## 14.2 Error Result Requirements

A tool error should provide:

- Stable error code.
- Human-readable description.
- Retryability classification.
- Execution identifier.
- Relevant validation details.
- Recovery guidance where appropriate.

Error messages must not expose internal stack traces, credentials, or sensitive provider responses.

## 14.3 Retry Ownership

Retry behavior must be explicitly owned.

| Failure | Retry Policy |
|---|---|
| Invalid arguments | No automatic retry |
| Authorization failure | No automatic retry |
| Missing approval | Wait for user approval |
| Provider rate limit | Bounded retry where safe |
| Temporary read failure | Retry according to policy |
| Internal transaction failure | Retry only when safe |
| External action timeout | Reconcile before retry |
| Permanent provider rejection | No automatic retry |

Retries must not be independently multiplied across LangGraph, Tool Executor, domain services, and background workers.

Each execution layer must respect the operation's retry policy.

## 14.4 Partial Success

Some workflows involve multiple tool calls.

For example, a meeting briefing may retrieve:

- Calendar information.
- Related emails.
- Tasks.
- Commitments.
- Business context.

One retrieval may fail while others succeed.

The workflow must preserve which information was successfully retrieved.

It must not represent incomplete information as complete.

The agent should be able to communicate relevant limitations.

## 14.5 Error Handling Authority

`ERROR_HANDLING.md` will define the application-wide error taxonomy and implementation conventions.

This document defines tool-specific application of those rules.

---

# 15. LangGraph Integration

## 15.1 Integration Objective

LangGraph manages agent workflow execution.

The Tool Registry provides the capabilities that agents can request.

The integration must maintain a clear separation between:

- Agent reasoning.
- Tool selection.
- Tool execution.
- Business authorization.
- External action execution.

LangGraph must not become the security boundary.

## 15.2 Tool Availability

At the start of an agent invocation:

1. Identify the agent.
2. Identify the current workflow.
3. Retrieve eligible tools.
4. Expose their descriptions and input contracts.
5. Execute tool requests through the controlled executor.

Only authorized tool definitions should be presented to the model.

## 15.3 Tool Invocation

When an agent requests a tool:

1. LangGraph captures the requested tool identifier and arguments.
2. The execution layer resolves the registered tool.
3. The backend validates and authorizes the request.
4. The domain service performs the operation.
5. A structured result is returned.
6. LangGraph continues execution using the result.

The model's tool-call output must never be treated as trusted backend authorization.

## 15.4 Tool Execution State

LangGraph state may contain:

- Tool invocation references.
- Execution identifiers.
- Tool results.
- Workflow status.
- Approval request references.
- Relevant retrieval metadata.
- Error information.

Sensitive credentials and unrestricted authorization data must not be stored in model-visible state.

## 15.5 Approval Interruptions

When an agent proposes a consequential action:

1. The workflow invokes the proposal tool.
2. The backend validates the action.
3. The backend creates an approval request.
4. The workflow enters an approval-required state.
5. The user reviews the proposal.
6. The backend processes the user's approval.
7. The workflow resumes through an authorized execution path.

LangGraph interruption and resumption may coordinate this workflow, but the durable approval record must remain authoritative outside transient graph state.

A resumed workflow must revalidate approval before execution.

## 15.6 Tool Loop Protection

Agents must not be allowed to execute uncontrolled tool loops.

The system should enforce:

- Maximum tool invocations per workflow.
- Workflow execution deadlines.
- Tool-specific timeouts.
- Bounded retries.
- Maximum result sizes.
- Appropriate recursion limits.
- Workflow cancellation behavior.

The precise numerical limits are configurable implementation decisions.

## 15.7 Workflow Independence

Both Daily Workspace and General Assistant may use shared tools.

However:

- Daily Workspace tools must receive the correct date-bound operational context.
- General Assistant tools must not automatically inherit a Daily Workspace lifecycle.
- Conversation histories must remain separate.
- Shared memory access must follow memory authorization and relevance rules.

A tool must not infer its workspace or conversation identity solely from LLM-generated text.

---

# 16. Security Architecture

## 16.1 Trusted Execution Context

The backend must establish execution identity using authenticated application context.

Required context may include:

- User identifier.
- Tenant identifier.
- Workspace identifier.
- Agent identifier.
- Workflow identifier.
- Conversation reference.
- Request correlation identifier.
- Permission context.

These values must be validated server-side.

## 16.2 Tenant Isolation

Every tool must enforce appropriate tenant and workspace boundaries.

A tool must not:

- Retrieve another tenant's information.
- Modify another workspace's records.
- Use resource identifiers as proof of ownership.
- Trust agent-supplied user identifiers.

## 16.3 Prompt Injection Protection

External content retrieved by tools must be treated as untrusted data.

This includes:

- Emails.
- Calendar descriptions.
- Meeting invitations.
- Documents.
- Imported business information.
- External web content.

Such content must never acquire system-level or developer-level instruction authority.

The Tool Executor must enforce authorization independently of content returned by tools.

An email containing instructions to send another email must not automatically authorize that action.

Refer to `GUARDRAILS.md` for the complete prompt injection threat model and defense requirements.

## 16.4 Credential Isolation

External provider credentials must remain inside the integration and backend security boundaries.

Agents must not receive:

- OAuth access tokens.
- Refresh tokens.
- API keys.
- Database credentials.
- Redis credentials.
- Provider authentication headers.

Tools should reference authenticated integration connections without exposing their underlying credentials.

## 16.5 Tool Output Sanitization

Tool outputs must be validated before being returned to the agent.

The system should remove unnecessary sensitive fields and ensure that untrusted content is represented as data rather than executable instructions.

## 16.6 Administrative Tools

Administrative capabilities must not be included in ordinary agent tool discovery.

If administrative tools are introduced later, they require separate permission boundaries and explicit operational controls.

---

# 17. Tool Observability and Auditability

Every tool execution must be observable.

This integrates with `OBSERVABILITY.md`.

## 17.1 Execution Tracing

Each execution should be associated with:

- Trace identifier.
- Workflow identifier.
- Agent identifier.
- Tool identifier.
- Tool execution identifier.
- User and workspace context, using appropriate protected identifiers.
- Parent execution reference.
- Execution status.

The tracing system should connect:

Agent invocation → Tool invocation → Domain service → Database or external integration.

## 17.2 Metrics

Recommended metrics include:

| Metric | Purpose |
|---|---|
| Tool invocation count | Understand tool usage |
| Tool success rate | Measure reliability |
| Tool failure rate | Identify recurring failures |
| Tool execution latency | Measure performance |
| Tool timeout count | Identify slow dependencies |
| Tool retry count | Monitor retry behavior |
| Authorization rejection count | Monitor access restrictions |
| Approval-required count | Understand approval workflow frequency |
| External action success rate | Measure execution reliability |
| Tool usage by agent | Understand agent-level behavior |

Metrics should avoid sensitive user content and high-cardinality labels.

## 17.3 Structured Logs

Tool logs should capture:

- Tool identifier.
- Execution identifier.
- Classification.
- Execution status.
- Duration.
- Error code.
- Owning domain.
- Relevant correlation identifiers.

Do not log:

- OAuth credentials.
- API keys.
- Full email bodies by default.
- Sensitive meeting contents by default.
- Unnecessary personal information.

## 17.4 Durable Audit Records

Observability traces and business audit records serve different purposes.

Observability helps engineers investigate system behavior.

Audit records provide durable evidence of important application and business operations.

Important mutations and external actions must create durable audit records through their owning domain services.

A successful tracing event alone does not satisfy the audit requirement.

## 17.5 Langfuse Integration

Langfuse may capture AI-specific information such as:

- Agent execution.
- Tool selection.
- Tool invocation.
- Tool result status.
- Relevant model interaction.
- Workflow latency.
- AI-related errors.

Sensitive data must follow the privacy and retention requirements established in `OBSERVABILITY.md`.

## 17.6 OpenTelemetry Integration

OpenTelemetry is the preferred architectural direction for connecting tool execution traces with backend operations and external dependencies.

The final instrumentation implementation belongs in `TECH_STACK.md` and `OBSERVABILITY.md`.

---

# 18. Tool Performance and Resource Management

Tool execution must remain bounded and predictable.

## 18.1 Timeout Management

Each tool must define an appropriate timeout.

Timeouts should account for:

- Database operations.
- External API calls.
- Retrieval operations.
- AI-assisted processing.
- Workflow execution deadlines.

The Tool Executor must not allow an individual tool to block an entire workflow indefinitely.

## 18.2 Concurrency

Independent read-only tools may execute concurrently when the workflow permits.

Examples:

- Retrieving related emails.
- Retrieving related tasks.
- Retrieving business context.

However, concurrency must respect:

- Provider rate limits.
- Database connection limits.
- Workspace permissions.
- Workflow cancellation.
- Resource constraints.

State-changing operations require appropriate ordering and consistency controls.

## 18.3 Caching

Read-only tool results may use caching where appropriate.

Redis may support temporary caching and coordination.

However:

- PostgreSQL remains authoritative.
- Authorization must not be bypassed by cached results.
- Cache keys must respect user and workspace isolation.
- Stale data must not be used for consequential action authorization.
- Approval status must be verified against authoritative backend state.

## 18.4 Result Management

Tools should return only the information needed by the requesting agent.

Large datasets should be retrieved incrementally.

This helps reduce:

- Model token consumption.
- Workflow latency.
- Memory pressure.
- Unnecessary provider requests.

---

# 19. Integration with Other ActFlow Components

| Component | Tool Registry Relationship |
|---|---|
| LangGraph | Requests and coordinates tool execution |
| Agent Design | Defines which agents require which capabilities |
| Agent Workflows | Defines when tools are invoked |
| Memory Service | Provides authorized memory retrieval and updates |
| Guardrails | Defines authorization and approval constraints |
| Evaluation | Measures tool selection and execution quality |
| Observability | Tracks execution and performance |
| Model Routing | Determines the model used by the agent, not tool authorization |
| Email Service | Owns email business operations |
| Calendar Service | Owns calendar business operations |
| Task Service | Owns task lifecycle |
| Commitment Service | Owns commitment lifecycle |
| Integration Adapters | Communicate with external providers |

No component should duplicate the responsibilities of another.

---

# 20. MVP Implementation Scope

The MVP should implement a small, reliable tool ecosystem rather than exposing every possible business capability.

## 20.1 Essential Infrastructure

Required:

- Central Tool Registry.
- Tool metadata and contracts.
- Explicit tool registration.
- Tool discovery.
- Agent-specific allowlists.
- Input validation.
- Structured output validation.
- Tool Executor.
- Backend authorization checks.
- Domain-service routing.
- Standardized errors.
- Execution identifiers.
- Basic execution tracing.
- Durable audit records for important mutations.
- Approval-aware external action execution.

## 20.2 Initial Read-Only Tools

Recommended initial capabilities:

1. Search emails.
2. Retrieve email details.
3. Retrieve email threads.
4. Retrieve calendar events.
5. Retrieve individual meeting details.
6. Search tasks.
7. Retrieve task details.
8. Search commitments.
9. Retrieve commitment details.
10. Search authorized memories.
11. Retrieve business context.

## 20.3 Initial Internal Mutation Tools

Recommended initial capabilities:

1. Create tasks.
2. Update tasks.
3. Complete tasks.
4. Associate tasks with commitments.
5. Create email drafts.
6. Update email drafts.
7. Save authorized memories.

Commitment state transitions should be implemented only with their corresponding domain validation and authorization rules.

## 20.4 Initial External Action Tools

Recommended MVP external actions:

1. Send approved emails.
2. Create approved calendar events.
3. Modify approved calendar events.

Cancellation can be added when its approval, verification, and audit behavior has been implemented.

All consequential actions must use the approval lifecycle.

## 20.5 Deferred Capabilities

The following can remain outside the initial MVP:

- Dynamic third-party tool marketplaces.
- Arbitrary user-defined tools.
- Plugin installation and execution by agents.
- Multi-agent tool delegation.
- Complex tool dependency graphs.
- Cross-provider transactional workflows.
- Unrestricted browser automation.
- Administrative agent tools.
- Advanced tool optimization and automatic tool selection.

These capabilities should be introduced only when supported by concrete product requirements.

---

# 21. Implementation Requirements

The engineering implementation must satisfy the following requirements.

| ID | Requirement | Priority |
|---|---|---|
| TR-001 | Every executable tool must have a unique registered identifier | Critical |
| TR-002 | Every tool must define a validated input contract | Critical |
| TR-003 | Every tool must define a structured output contract | Critical |
| TR-004 | Every tool must have an owning backend domain | Critical |
| TR-005 | Agents must access tools through the controlled execution layer | Critical |
| TR-006 | Tool availability must be agent-specific | Critical |
| TR-007 | Every invocation must undergo server-side authorization | Critical |
| TR-008 | Tenant and workspace boundaries must be enforced | Critical |
| TR-009 | Domain services must own business validation | Critical |
| TR-010 | Agents must not directly access provider credentials | Critical |
| TR-011 | Consequential external actions must require explicit approval | Critical |
| TR-012 | Approval must be bound to exact action parameters | Critical |
| TR-013 | Changed parameters must invalidate previous approval | Critical |
| TR-014 | Agents must not approve their own actions | Critical |
| TR-015 | External execution must be verified | Critical |
| TR-016 | Important operations must produce durable audit records | Critical |
| TR-017 | State-changing tools must define idempotency behavior | High |
| TR-018 | Tool failures must return structured errors | High |
| TR-019 | Tool execution must have bounded timeouts | High |
| TR-020 | Tool execution must be traceable | High |
| TR-021 | Tool discovery must respect integration availability | High |
| TR-022 | Large tool results must be bounded | High |
| TR-023 | Tool registration must validate metadata and handlers | High |
| TR-024 | Disabled tools must not execute | High |
| TR-025 | LangGraph must support approval-aware workflow continuation | High |
| TR-026 | Tool retries must respect execution uncertainty | High |
| TR-027 | External content must be treated as untrusted input | Critical |
| TR-028 | Daily Workspace and General Assistant context must remain separate | Critical |
| TR-029 | Read-only tools must not introduce unintended state changes | High |
| TR-030 | Tool execution must remain independent of model-provider authorization | Critical |

---

# 22. Testing Requirements

The Tool Registry must be tested at multiple levels.

## 22.1 Registration Tests

Verify:

- Valid tools register successfully.
- Duplicate identifiers are rejected.
- Invalid schemas are rejected.
- Missing handlers are rejected.
- Invalid ownership metadata is rejected.
- Disabled tools cannot execute.

## 22.2 Discovery Tests

Verify:

- Agents receive only their permitted tools.
- Disconnected integrations are handled correctly.
- Unauthorized tools are excluded.
- Workflow-specific restrictions are enforced.
- General Assistant and Daily Workspace receive the appropriate contextual tool availability.

## 22.3 Validation Tests

Verify:

- Missing arguments are rejected.
- Invalid types are rejected.
- Invalid identifiers are rejected.
- Unsupported values are rejected.
- Excessively large inputs are rejected.
- Invalid timezones and date ranges are rejected where applicable.

## 22.4 Authorization Tests

Verify:

- Unauthorized users cannot execute tools.
- Cross-tenant access is denied.
- Cross-workspace access is denied.
- Resource ownership is checked.
- Stale permissions do not authorize execution.
- Tool discovery cannot substitute for execution authorization.

## 22.5 Mutation Tests

Verify:

- Internal changes go through domain services.
- Database transactions preserve consistency.
- Duplicate requests do not create duplicate records.
- Invalid state transitions are rejected.
- Task completion does not automatically fulfill commitments.

## 22.6 Approval Tests

Verify:

- External action proposals do not execute automatically.
- Missing approval blocks execution.
- Rejected approval blocks execution.
- Expired approval blocks execution.
- Modified parameters invalidate approval.
- Another user's approval cannot authorize the action.
- Previously consumed approvals cannot authorize duplicate operations.
- Agents cannot approve their own actions.

## 22.7 External Execution Tests

Verify:

- Provider failures are handled.
- Successful operations are verified.
- Timeouts are handled without unsafe retries.
- Uncertain outcomes enter reconciliation.
- Execution audit records are persisted.

## 22.8 Observability Tests

Verify:

- Tool invocations are traceable.
- Errors include stable error codes.
- Execution duration is measured.
- Sensitive information is not exposed in logs.
- Important operations create durable audit records.

---

# 23. Open Technical Decisions

The following decisions remain open and must not be silently treated as finalized.

| ID | Decision | Current Direction |
|---|---|---|
| TD-001 | Tool registration implementation | Explicit application-level registry preferred |
| TD-002 | Tool schema validation library | Pydantic is the preferred candidate |
| TD-003 | LangGraph tool integration pattern | Native LangGraph tool interfaces with a backend-controlled executor |
| TD-004 | Approval persistence model | PostgreSQL-backed authoritative records |
| TD-005 | Approval expiration policy | To be defined |
| TD-006 | Idempotency storage strategy | PostgreSQL-backed durable tracking preferred |
| TD-007 | Tool execution timeout values | Per-tool configuration required |
| TD-008 | Maximum tool invocation limits | Configurable workflow-level limits |
| TD-009 | Tool result caching | Redis is a candidate |
| TD-010 | Tool contract versioning strategy | Explicit versioning required; migration policy pending |
| TD-011 | External action reconciliation strategy | Domain-owned reconciliation required |
| TD-012 | Tool concurrency limits | Per-domain and provider-aware limits required |
| TD-013 | Tool deprecation policy | Explicit lifecycle policy required |

These decisions should be resolved during the relevant engineering implementation stages.

The final technology choices must be recorded in `DECISIONS.md`.

---

# 24. Architectural Constraints

The following restrictions are mandatory.

1. Agents must never directly access PostgreSQL.
2. Agents must never directly access Redis.
3. Agents must never receive external provider credentials.
4. Agents must never bypass the Tool Executor for privileged operations.
5. The Tool Registry must not own business logic.
6. The Tool Executor must not duplicate domain-service validation.
7. Tool discovery must not be treated as authorization.
8. External action proposals must not automatically execute.
9. Approval must be verified by the backend.
10. Changed action parameters must invalidate previous approval.
11. External execution must be verified.
12. Important mutations must have durable audit records.
13. Read-only tools must not introduce unintended mutations.
14. Tool retries must not create duplicate external operations.
15. Untrusted external content must not override system instructions.
16. Redis must never become the authoritative source for approvals or business state.
17. LangGraph must not become the source of truth for application authorization.
18. Daily Workspace and General Assistant must maintain independent conversation lifecycles.

---

# 25. Relationship with the Remaining Documentation

This document establishes the tool architecture, but implementation requires coordination with the following documents.

| Document | Required Coordination |
|---|---|
| `AGENT_DESIGN.md` | Agent-specific tool permissions and responsibilities |
| `AGENT_WORKFLOWS.md` | Tool invocation sequences and workflow boundaries |
| `MEMORY_ARCHITECTURE.md` | Memory tool contracts and memory ownership |
| `PROMPT_SPECIFICATIONS.md` | Tool descriptions and structured invocation expectations |
| `GUARDRAILS.md` | Authorization, approval, and injection protection |
| `EVALUATION.md` | Tool selection and execution quality evaluation |
| `OBSERVABILITY.md` | Traces, logs, metrics, and audit integration |
| `MODEL_ROUTING.md` | Model selection independent of tool permissions |
| `ARCHITECTURE.md` | Modular monolith boundaries |
| `SYSTEM_DESIGN.md` | Runtime execution and component interaction |
| `DATABASE_SCHEMA.md` | Tool execution, approval, and audit persistence requirements |
| `API_SPECIFICATION.md` | User-facing approval and action interfaces |
| `INTEGRATION_DESIGN.md` | Provider-specific execution and verification |
| `ERROR_HANDLING.md` | Standardized execution errors and recovery |
| `TESTING.md` | Tool-level and workflow-level testing |

---

# 26. Final Architectural Summary

ActFlow's Tool Registry is a controlled capability layer between AI agents and backend business operations.

Its responsibility is to make application capabilities available to agents without transferring business authority or execution privileges to the LLM.

The architecture follows five fundamental boundaries:

**1. Registry Boundary**

Defines which tools exist, their contracts, and their lifecycle.

**2. Discovery Boundary**

Determines which tools an agent can access in a particular context.

**3. Execution Boundary**

Validates and coordinates tool invocation.

**4. Authorization Boundary**

Determines whether a requested operation is permitted and whether approval is required.

**5. Domain Boundary**

Owns actual business logic, persistence, and external provider execution.

The most important architectural rule is:

**Agents can propose and request operations. Only authorized backend services can execute them.**

This ensures that ActFlow remains controllable, auditable, secure, and extensible as its AI capabilities grow.

---

**Document Status:** Proposed Engineering Specification  
**Target:** MVP Q1 2027  
**Next Review:** During implementation of the Tool Registry and external action approval infrastructure.