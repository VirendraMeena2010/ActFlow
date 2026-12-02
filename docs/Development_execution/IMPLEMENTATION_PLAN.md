# IMPLEMENTATION_PLAN.md

# ActFlow — Product Development & Implementation Roadmap

**Document Type:** Development Execution Plan  
**Version:** 1.0  
**Status:** Proposed Implementation Plan  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

This document defines the implementation strategy and development sequence for ActFlow.

It translates the product requirements, architecture, AI engineering specifications, and engineering standards into an executable development roadmap.

The objective is to build ActFlow as a reliable AI-powered executive assistant through incremental, verifiable development.

The implementation strategy prioritizes:

1. A stable application foundation.
2. Core business entities and domain logic.
3. Independent conversational environments.
4. Persistent business context and memory.
5. Daily operational intelligence.
6. Email and calendar integrations.
7. AI agent workflows.
8. Controlled external action execution.
9. Testing, observability, and production readiness.

The project should be developed incrementally rather than implementing all features simultaneously.

# 2. Implementation Strategy

## 2.1 Architecture Approach

ActFlow will initially follow a modular monolith architecture.

The backend will use clearly separated domain modules and application services.

AI workflows, integrations, persistence, and background processing should remain logically separated even when deployed together.

Microservices should not be introduced during MVP development without a demonstrated need.

## 2.2 Vertical-Slice Development

Each major feature should be implemented as a complete vertical slice.

A vertical slice includes:

- Data model.
- Database persistence.
- Domain rules.
- Application service.
- API interface.
- Frontend interaction.
- Testing.
- Observability where relevant.

This prevents the development of isolated backend or frontend components that cannot be used as complete product features.

## 2.3 Architecture Before Implementation

Before implementing a feature:

1. Review its existing specification.
2. Identify required domain entities.
3. Identify dependencies.
4. Define state transitions.
5. Define API behavior.
6. Identify security requirements.
7. Identify failure scenarios.
8. Define acceptance criteria.

Implementation should not introduce undocumented business behavior.

## 2.4 Incremental Validation

Every phase should produce a working and testable result.

A phase is not complete merely because its code has been written.

It must satisfy its functional requirements and relevant quality gates.

---

# 3. Development Phases

The proposed implementation is divided into 12 phases.

<text weight="semibold">Phase overview</text>

| Phase | Name | Main Outcome |
|---|---|---|
| 0 | Project Foundation | Working development infrastructure |
| 1 | Identity, Organization & Workspace Foundation | Secure user identity, organization membership, workspace membership with one-workspace-per-employee-per-organization |
| 2 | Core Domain Foundation | Tasks, commitments, conversations, and business entities |
| 3 | Conversation Environments | Daily Workspace and General Assistant |
| 4 | Memory System | Four-scope memory (Admin Private, Employee Private, Workspace-Shared, Organization-Shared) |
| 5 | Daily Operational Intelligence | Daily Cockpit and scheduled workflows |
| 6 | Email Intelligence | Email retrieval, classification, and drafting |
| 7 | Calendar & Meeting Intelligence | Calendar context and meeting preparation |
| 8 | AI Orchestration | Integrated agent workflows and role-aware context assembly |
| 9 | Controlled Action Execution | Approved email and calendar operations |
| 10 | Admin Portal | Organization Admin Portal — employee management, workspace management, invitations, organization memory |
| 11 | Reliability & Production Readiness | Security, performance, recovery, and monitoring |
| 12 | MVP Validation & Release | Complete MVP acceptance and release |

The order represents the recommended implementation sequence. Some low-risk activities can proceed in parallel after their dependencies are established.

---

# 4. Phase 0 — Project Foundation

**Objective:** Establish the engineering foundation before implementing product functionality.

## 4.1 Repository and Project Structure

Set up:

- Backend project.
- Frontend project.
- Documentation structure.
- Environment configuration.
- Dependency management.
- Development scripts.
- Version control conventions.

The repository should support independent backend and frontend development without losing architectural consistency.

## 4.2 Backend Foundation

Establish:

- FastAPI application.
- Configuration management.
- Application startup and shutdown lifecycle.
- Centralized error handling.
- Request validation.
- Logging.
- Health endpoints.
- Database connection management.

## 4.3 Frontend Foundation

Establish:

- React application.
- TypeScript configuration.
- Routing.
- Shared layout.
- Reusable component structure.
- API communication layer.
- Error and loading state conventions.

## 4.4 Infrastructure Foundation

Establish:

- PostgreSQL development environment.
- pgvector availability.
- Redis development environment.
- Database migrations.
- Environment-specific configuration.
- Initial deployment pipeline.

## 4.5 Quality Foundation

Set up:

- Backend testing.
- Frontend testing.
- Formatting and static analysis.
- Type checking.
- CI validation.
- Initial observability instrumentation.

## 4.6 Exit Criteria

- Backend starts successfully.
- Frontend starts successfully.
- Database connectivity works.
- Migrations execute.
- Redis connectivity works where required.
- Health checks report accurate status.
- CI pipeline validates the initial project.
- Development and test environments are separated.

**Deliverable:** A functional engineering foundation with no product-specific dependency on external AI providers.

---

# 5. Phase 1 — Identity & Workspace Foundation

**Objective:** Establish secure user identity, workspace ownership, and access boundaries.

## 5.1 User Identity

Implement:

- User entity.
- Authentication integration.
- Session or token validation.
- User profile.
- Account lifecycle basics.

The authentication provider remains an open technology decision until finalized.

## 5.2 Workspace Management

Implement:

- Workspace entity.
- Workspace ownership.
- **Workspace Membership entity (`workspace_memberships`) with UNIQUE (organization_id, user_id).**
- Every employee belongs to exactly ONE workspace per organization.
- Organization Owner does not receive automatic employee workspace assignment.
- Workspace-level authorization.
- Workspace-scoped data access.

The MVP should establish the intended ownership model before business data is introduced.

## 5.3 Authorization

Implement centralized authorization checks for:

- User-owned resources.
- Workspace resources.
- Conversations.
- Tasks.
- Commitments.
- Memory (four scopes: Admin Private, Employee Private, Workspace-Shared, Organization-Shared).
- Approvals.
- Administrative operations (Owner and Admin only).

Do not rely exclusively on frontend visibility rules.

Do not permit a permanent organization-membership fallback as a substitute for workspace membership validation.

## 5.4 Security Foundation

Establish:

- Credential handling.
- Secret management.
- Secure configuration.
- Authorization boundaries.
- Request-level identity context.
- Sensitive data redaction.

## 5.5 Exit Criteria

- Users can authenticate.
- Workspace ownership is enforced.
- Cross-workspace access is rejected.
- Protected APIs require appropriate authorization.
- Security tests cover ownership boundaries.

**Deliverable:** Secure user and workspace foundation.

---

# 6. Phase 2 — Core Domain Foundation

**Objective:** Implement the primary business entities and domain rules that other features depend on.

## 6.1 Core Entities

Implement the foundational entities defined in `DATABASE_SCHEMA.md`.

Expected domain areas include:

- User.
- Workspace.
- Business profile.
- Conversation.
- Message.
- Task.
- Commitment.
- Memory record.
- Integration connection.
- Approval.
- Background job.

The final schema must follow the existing database specification rather than independently redefining these entities.

## 6.2 Task Management

Implement:

- Task creation.
- Task retrieval.
- Task updates.
- Task status management.
- Due dates.
- Priority.
- Assignment or ownership where applicable.
- Task-to-commitment relationships.

## 6.3 Commitment Management

Implement:

- Commitment creation.
- Commitment updates.
- Commitment status.
- Expected outcomes.
- Related task relationships.
- Commitment review.

Maintain the distinction between a commitment and its associated tasks.

Completing a task must not automatically fulfill a commitment unless the domain rules explicitly establish that outcome.

## 6.4 Conversation Persistence

Implement:

- Conversation creation.
- Message persistence.
- Conversation retrieval.
- Conversation history.
- Conversation ownership.
- Conversation lifecycle.

At this stage, establish the persistence foundation without yet combining the two conversational environments.

## 6.5 Business Context

Implement initial business profile management.

Support structured information required by later AI workflows.

## 6.6 Exit Criteria

- Core entities persist correctly.
- Business rules are enforced.
- Task and commitment relationships work.
- Conversation history persists.
- Workspace isolation is tested.
- Database constraints and migrations are validated.

**Deliverable:** Functional business-domain foundation.

---

# 7. Phase 3 — Conversation Environments

**Objective:** Implement ActFlow's two independent conversational environments.

This is a central product architecture requirement.

## 7.1 Daily Workspace

Implement the date-bound conversational environment.

Responsibilities:

- Resolve the user's configured timezone.
- Determine the operational date.
- Create or retrieve the correct Daily Workspace.
- Prevent duplicate initialization.
- Associate daily conversations with the correct workspace.
- Maintain daily operational context.

Daily Workspace must support system-initialized and user-created conversations.

## 7.2 System-Initialized Conversations

Establish the capability to create conversations for scheduled workflows.

Examples:

- Morning Briefing.
- Meeting Preparation.
- EOD Review.
- Weekly Retrospective.

At this phase, establish the lifecycle and persistence model. Detailed scheduled workflow execution belongs to Phase 5.

## 7.3 User-Created Daily Conversations

Users must be able to initiate additional conversations inside the Daily Workspace.

Examples:

- Discussing a task.
- Planning the day's priorities.
- Reviewing a meeting.
- Discussing a specific email.
- Following up on an existing commitment.

These conversations must retain their association with the correct daily context.

## 7.4 General Assistant

Implement a separate topic-oriented conversational environment.

It should support:

- User-initiated conversations.
- Independent conversation history.
- General business discussions.
- Research and planning.
- Problem-solving.
- Long-term business discussions.

General Assistant must not automatically initialize a daily conversation.

## 7.5 Shared Context Access

Both environments should be capable of accessing authorized shared business context.

However:

- Conversation histories remain separate.
- Lifecycle rules remain separate.
- Daily operational state remains date-bound.
- General Assistant remains topic-oriented.

## 7.6 Exit Criteria

- Both environments are usable.
- Their conversation histories remain independent.
- Daily Workspace initialization is idempotent.
- Timezone-based date resolution works.
- Shared context access respects authorization.
- User-created and system-initialized conversations are distinguished.

**Deliverable:** Two independent conversational environments with shared authorized context.

---

# 8. Phase 4 — Memory System

**Objective:** Implement persistent, inspectable, and controllable business memory.

Refer to `MEMORY_ARCHITECTURE.md`.

## 8.1 Memory Foundation

Implement the four memory scopes defined in `MEMORY_ARCHITECTURE.md`:

1. **Admin Private** — Organization Admin only, organization-scoped.
2. **Employee Private** — Individual employee only.
3. **Workspace-Shared** — Authorized workspace employees read; Organization Admin writes.
4. **Organization-Shared** — Authorized organization members read; Organization Admin writes.

Each scope should have defined retrieval and persistence behavior with backend-enforced authorization.

## 8.2 Memory Persistence

Implement:

- Memory creation.
- Memory updates.
- Memory retrieval.
- Memory correction.
- Memory supersession.
- Memory deletion.
- Memory provenance.

PostgreSQL should remain authoritative for persisted memory records.

## 8.3 Semantic Retrieval

Implement:

- Embedding generation.
- Vector storage.
- Similarity retrieval.
- Metadata filtering.
- Workspace and user isolation.
- Relevance-aware retrieval.

Use pgvector as the preferred vector storage direction.

## 8.4 Memory Context Assembly

Build the capability to retrieve relevant memory for:

- Daily Workspace conversations.
- General Assistant conversations.
- Meeting preparation.
- Email analysis.
- Task prioritization.

Retrieval should be relevant to the current task and conversation rather than injecting all stored information.

## 8.5 Memory Controls

Implement user-facing capabilities for:

- Inspecting stored memory.
- Correcting incorrect information.
- Removing information.
- Managing superseded information.
- Understanding relevant memory provenance.

## 8.6 Memory Evaluation

Establish initial evaluation datasets for:

- Retrieval quality.
- Cross-session persistence.
- Relevance.
- Conflict handling.
- Unauthorized retrieval prevention.

## 8.7 Exit Criteria

- Memory persists across sessions.
- Memory retrieval works.
- Both conversation environments can access permitted memory.
- Conflicts and corrections are handled.
- Users can inspect and control memory.
- Memory isolation tests pass.

**Deliverable:** Functional persistent memory system.

---

# 9. Phase 5 — Daily Operational Intelligence

**Objective:** Transform Daily Workspace into an operational environment for managing the user's day.

## 9.1 Daily Cockpit

Implement the main daily overview.

Expected information includes:

- Today's priorities.
- Scheduled meetings.
- Important emails.
- Tasks.
- Commitments.
- Relevant operational context.
- Workflow-generated insights.

The cockpit should present useful information without requiring users to open individual conversations first.

## 9.2 Morning Briefing

Implement the 8:00 AM scheduled workflow.

Expected responsibilities:

1. Retrieve the current daily context.
2. Retrieve relevant tasks and commitments.
3. Retrieve available calendar information.
4. Retrieve relevant email information when integration is available.
5. Retrieve relevant business memory.
6. Generate a prioritized briefing.
7. Persist the briefing.
8. Make it available in Daily Workspace.

Missing integration data must be represented accurately.

## 9.3 Meeting Preparation Trigger

Establish scheduling and triggering infrastructure for meeting preparation 30 minutes before a meeting.

The detailed meeting intelligence workflow is implemented in Phase 7.

## 9.4 EOD Review

Implement the 5:30 PM workflow.

Expected responsibilities:

- Review daily tasks.
- Identify completed work.
- Identify outstanding work.
- Review commitments.
- Identify follow-ups.
- Summarize important operational developments.

## 9.5 Weekly Retrospective

Implement the Friday 5:00 PM workflow.

Expected responsibilities:

- Review the relevant week.
- Summarize important work.
- Identify unfinished commitments.
- Highlight recurring issues.
- Identify upcoming priorities.

## 9.6 Timezone and Scheduling

Implement:

- User timezone handling.
- Scheduled occurrence identity.
- Duplicate job prevention.
- Missed-job handling.
- Worker execution state.
- Workflow status tracking.

## 9.7 Exit Criteria

- Daily Cockpit displays relevant operational data.
- Scheduled workflows execute correctly.
- Timezone behavior is correct.
- Duplicate jobs are prevented.
- Failed workflows are observable.
- Daily conversations receive the correct operational context.

**Deliverable:** Functional Daily Workspace operational intelligence.

---

# 10. Phase 6 — Email Intelligence

**Objective:** Introduce email understanding and assistance through an authorized Gmail integration.

## 10.1 Integration Foundation

Implement:

- Gmail OAuth connection.
- Token management.
- Required permission scopes.
- Connection health.
- Email retrieval.
- Provider error handling.
- Integration disconnection and reconnection.

Exact OAuth implementation and permissions must follow the integration design and security requirements.

## 10.2 Email Data Processing

Implement retrieval and normalization of relevant email data.

Support:

- Email metadata.
- Sender and recipient information.
- Subject.
- Timestamps.
- Thread relationships.
- Message content where authorized.

Avoid storing unnecessary sensitive email content.

## 10.3 Email Classification

Implement the product's three email categories:

1. Awaiting Founder Action.
2. Awaiting External Action.
3. Informational.

Classification should consider available email context and relevant business memory.

## 10.4 Email Intelligence

Implement:

- Important email identification.
- Action-item extraction.
- Follow-up identification.
- Relationship with existing tasks and commitments.
- Contextual email summaries.
- Relevant business context retrieval.

## 10.5 Email Drafting

Implement AI-assisted drafting.

The workflow should:

1. Understand the email and relevant thread context.
2. Retrieve relevant business information.
3. Generate a draft.
4. Validate the draft.
5. Present it to the user.
6. Allow revision.

Draft creation must remain separate from sending authorization.

## 10.6 Exit Criteria

- Gmail integration works.
- Email retrieval is reliable.
- Classification produces structured results.
- Relevant actions can be identified.
- Drafts can be generated and reviewed.
- Provider failures are handled safely.
- No email is sent without the required authorization.

**Deliverable:** Email intelligence and drafting.

---

# 11. Phase 7 — Calendar & Meeting Intelligence

**Objective:** Implement calendar awareness and context-rich meeting preparation.

## 11.1 Calendar Integration

Implement Google Calendar integration.

Capabilities:

- OAuth connection.
- Calendar access.
- Event retrieval.
- Event normalization.
- Timezone handling.
- Integration health.
- Provider error handling.

## 11.2 Meeting Context

Retrieve information relevant to an upcoming meeting.

Potential sources:

- Meeting details.
- Participants.
- Related emails.
- Existing tasks.
- Related commitments.
- Business profile.
- Relevant memory.
- Recent operational developments.

Only authorized and relevant information should be retrieved.

## 11.3 Meeting Preparation

Implement the scheduled meeting preparation workflow.

Trigger:

**30 minutes before the meeting.**

Expected output:

- Meeting overview.
- Purpose and available context.
- Relevant participant information.
- Previous interactions where available.
- Outstanding commitments.
- Relevant emails.
- Suggested discussion points.
- Preparation recommendations.

The system must distinguish retrieved facts from generated suggestions.

## 11.4 Meeting Follow-Up

Establish the ability to capture:

- Meeting outcomes.
- Decisions.
- New commitments.
- Action items.
- Follow-up requirements.

The system should not create consequential external actions without the required authorization.

## 11.5 Exit Criteria

- Calendar events are retrieved correctly.
- Timezone behavior is correct.
- Meeting context is assembled.
- Preparation workflow executes at the intended time.
- Relevant tasks and commitments are connected.
- Follow-up information can be captured.
- Missing or stale provider data is identified.

**Deliverable:** Calendar and meeting intelligence.

---

# 12. Phase 8 — AI Orchestration

**Objective:** Integrate the AI engineering architecture into complete product workflows.

The previous phases establish the underlying application capabilities. This phase integrates them into coordinated AI experiences.

## 12.1 LangGraph Foundation

Implement:

- Workflow definitions.
- State management.
- Node responsibilities.
- Conditional transitions.
- Checkpointing.
- Interruptions.
- Resume behavior.
- Failure handling.

Workflow state must not replace authoritative application records.

## 12.2 Agent Responsibilities

Implement the agent responsibilities defined in `AGENT_DESIGN.md`.

Examples include:

- Daily planning.
- Email intelligence.
- Meeting preparation.
- Memory retrieval.
- Business context retrieval.
- Task and commitment assistance.

Agents should have bounded responsibilities and explicit permissions.

## 12.3 Context Assembly

Implement centralized context assembly for:

- Current conversation.
- Conversation history.
- Daily Workspace context.
- Business context.
- Memory.
- Relevant tasks and commitments.
- Relevant integration data.

Avoid indiscriminate context injection.

## 12.4 Tool Registry Integration

Connect LangGraph workflows to the centralized tool registry.

The registry should define:

- Tool identity.
- Description.
- Input schema.
- Required permissions.
- Approval requirements.
- Execution owner.
- Result structure.
- Failure behavior.

## 12.5 Model Routing

Implement model abstraction and routing according to `MODEL_ROUTING.md`.

Support:

- Provider abstraction.
- Model selection.
- Task-specific routing.
- Failure handling.
- Fallback behavior where appropriate.
- Cost and latency tracking.

## 12.6 Guardrails

Integrate the controls defined in `GUARDRAILS.md`.

These include:

- Input validation.
- Untrusted content handling.
- Tool permission enforcement.
- Output validation.
- Approval requirements.
- Sensitive information protection.

## 12.7 AI Observability

Integrate:

- Langfuse tracing.
- Workflow-level tracing.
- Node-level timing.
- Tool execution traces.
- Model usage information.
- Error tracking.
- Evaluation references.

## 12.8 Exit Criteria

- Important workflows execute through LangGraph.
- Agent permissions are enforced.
- Tool registry integration works.
- Context assembly is relevant and authorized.
- Model routing works.
- Guardrails are enforced.
- Traces and evaluations are available.
- Workflow failures are recoverable.

**Deliverable:** Integrated AI orchestration layer.

---

# 13. Phase 9 — Controlled Action Execution

**Objective:** Enable ActFlow to execute consequential operations under explicit user control.

This phase should be implemented only after the approval and security foundations are verified.

## 13.1 Action Proposal System

Implement structured action proposals.

Examples:

- Send an email.
- Create a calendar event.
- Modify a calendar event.

Each proposal should identify the exact intended operation and parameters.

## 13.2 Approval Lifecycle

Implement:

1. Proposal creation.
2. Backend validation.
3. Approval presentation.
4. User decision.
5. Approval persistence.
6. Pre-execution revalidation.
7. Execution authorization.

## 13.3 Backend Execution Authority

The backend must remain the final authority.

Agents must not directly bypass domain services or provider authorization.

Each action should execute through its owning domain module.

## 13.4 Idempotency and Duplicate Prevention

Implement protection against duplicate execution caused by:

- Repeated user submissions.
- Network retries.
- Worker retries.
- Workflow resumption.
- Provider timeouts.

## 13.5 Execution Verification

Implement execution outcome tracking.

Support:

- Requested.
- Approved.
- Running.
- Confirmed executed.
- Failed.
- Unknown outcome.

Use provider confirmation and reconciliation where supported.

## 13.6 Auditability

Record:

- Proposed action.
- Approval.
- Execution attempt.
- Execution result.
- Relevant timestamps.
- Actor.
- Correlation information.

## 13.7 Exit Criteria

- Consequential actions require valid approval.
- Approval is bound to exact parameters.
- Backend authorization is enforced.
- Duplicate execution is prevented.
- Unknown outcomes are represented correctly.
- Execution verification is available.
- Audit records are durable.

**Deliverable:** Secure, controlled external action execution.

---

# 14. Phase 10 — Admin Portal

**Objective:** Implement the separate Organization Admin Portal experience with backend-enforced authorization.

## 14.1 Admin Portal Backend

Implement:

- Admin-only routes and authorization (Owner and Admin only).
- Employee management endpoints (CRUD, role changes, ownership transfer).
- Workspace management endpoints (templates, custom workspaces, workspace assignments).
- Organization memory management endpoints (read-write for Organization-Shared Memory).
- Audit event listing for admin audit trail.
- Organization settings endpoints.

## 14.2 Admin Portal Frontend

Implement separate UI routes under `/admin/*`:

- Admin Dashboard — organization overview with metrics.
- Employee Management — member CRUD, role changes, ownership transfer.
- Workspace Management — templates and custom workspace creation.
- Invitations — invitation lifecycle management.
- Organization Memory Management — list, create, supersede, delete org-scoped memories.
- Audit History — audit event listing.

## 14.3 Authorization

All Admin Portal routes require Owner or Admin role on the backend.

Frontend routing is not a security boundary.

## 14.4 Exit Criteria

- Admin Portal accessible only to Owners and Admins.
- Employee management operations available in admin UI.
- Workspace template and custom workspace creation available.
- Organization memory management available for admins.
- Audit history visible to admins.
- Employees cannot access admin routes.

**Deliverable:** Separate Admin Portal experience.

---

# 15. Phase 11 — Reliability & Production Readiness

**Objective:** Validate the complete system under realistic operational conditions.

## 15.1 Observability

Complete:

- Structured logging.
- Request correlation.
- Distributed tracing where applicable.
- LangGraph workflow tracing.
- LLM observability.
- Error monitoring.
- Operational dashboards.
- Important alerts.

## 15.2 Reliability

Validate:

- Database recovery.
- Redis degradation.
- Provider outages.
- Background worker recovery.
- Scheduler reliability.
- AI provider fallback.
- External action reconciliation.

## 15.3 Security Review

Review:

- Authentication.
- Authorization.
- Workspace isolation.
- Secrets management.
- OAuth permissions.
- Prompt injection defenses.
- Tool execution.
- Approval enforcement.
- Sensitive data handling.

## 15.4 Performance Optimization

Measure:

- API latency.
- Database performance.
- Memory retrieval latency.
- Agent execution duration.
- Provider latency.
- Background processing.
- Frontend responsiveness.

Optimize demonstrated bottlenecks rather than introducing unnecessary infrastructure.

## 15.5 Deployment Readiness

Complete:

- Production configuration.
- Database migration strategy.
- Deployment pipeline.
- Environment separation.
- Health checks.
- Backup and recovery strategy.
- Operational documentation.

## 15.6 Exit Criteria

- Critical reliability tests pass.
- Security review is completed.
- Performance baselines are documented.
- Monitoring is operational.
- Recovery procedures are documented.
- Deployment is repeatable.

**Deliverable:** Production-ready MVP candidate.

---

# 16. Phase 12 — MVP Validation & Release

**Objective:** Validate that the product meets its intended MVP requirements.

## 16.1 Product Validation

Review the product against:

- `PRD.md`
- `USER_FLOWS.md`
- `FEATURE_SPECIFICATIONS.md`
- `MVP_SCOPE.md`
- `ACCEPTANCE_CRITERIA.md`

## 15.2 End-to-End Validation

Run the critical user journeys:

- User onboarding.
- Daily Workspace initialization.
- General Assistant conversation.
- Memory persistence and retrieval.
- Task and commitment management.
- Morning Briefing.
- Email intelligence.
- Meeting preparation.
- Draft creation.
- Controlled external actions.

## 15.3 AI Quality Validation

Evaluate:

- Response relevance.
- Groundedness.
- Memory retrieval.
- Structured output.
- Workflow correctness.
- Tool selection.
- Safety behavior.
- Failure handling.

## 15.4 Release Validation

Confirm:

- No unresolved critical defects.
- Critical security requirements pass.
- Important workflows meet acceptance criteria.
- Database migrations are verified.
- Backups and recovery procedures are available.
- Production monitoring works.
- Release documentation is complete.

## 15.5 Exit Criteria

The MVP can be considered release-ready when all mandatory acceptance criteria are satisfied and critical risks have been reviewed.

**Deliverable:** ActFlow MVP release candidate.

---

# 16. Dependency Map

The implementation phases have explicit dependencies.

<CodeBlock language="mermaid" editable>
flowchart TD
    A["Phase 0: Project Foundation"] --> B["Phase 1: Identity & Workspace"]
    B --> C["Phase 2: Core Domain Foundation"]
    C --> D["Phase 3: Conversation Environments"]
    D --> E["Phase 4: Memory System"]
    D --> F["Phase 5: Daily Operational Intelligence"]
    C --> F
    E --> F
    C --> G["Phase 6: Email Intelligence"]
    E --> G
    C --> H["Phase 7: Calendar & Meeting Intelligence"]
    E --> H
    F --> I["Phase 8: AI Orchestration"]
    G --> I
    H --> I
    E --> I
    I --> J["Phase 9: Controlled Action Execution"]
    G --> J
    H --> J
    J --> K["Phase 10: Admin Portal"]
    K --> L["Phase 11: Reliability & Production Readiness"]
    L --> M["Phase 12: MVP Validation & Release"]
</CodeBlock>

This dependency map is a planning model. Implementation may overlap where interfaces and dependencies are already stable.

# 17. Parallel Development Opportunities

Some activities can proceed in parallel without violating architecture boundaries.

| Workstream A | Workstream B | Condition |
|---|---|---|
| Backend foundation | Frontend foundation | API contracts are agreed |
| Task domain | Commitment domain | Shared domain rules are defined |
| Memory persistence | Conversation UI | Memory API contract is stable |
| Gmail integration | Calendar integration | OAuth and integration conventions are established |
| Agent workflows | Frontend workflow interfaces | Workflow contracts are defined |
| Testing infrastructure | Feature implementation | Test environment is available |
| Observability | Backend and AI development | Instrumentation conventions are established |

Parallel work must not create duplicate domain ownership or competing definitions of the same business rules.

# 18. Development Quality Gates

Every phase must pass the appropriate quality gates.

| Gate | Validation |
|---|---|
| Architecture | Implementation follows documented boundaries |
| Functional | Required user behavior works |
| Database | Persistence and integrity are correct |
| API | Contracts and authorization work |
| AI | Relevant evaluation criteria pass |
| Security | Permissions and safeguards work |
| Reliability | Failure and recovery paths work |
| Testing | Relevant automated tests pass |
| Observability | Important operations can be inspected |
| Documentation | Implementation decisions are recorded |

Critical external action and authorization requirements cannot be waived merely to accelerate development.

# 19. Risk Management

| Risk | Impact | Mitigation |
|---|---|---|
| Scope expansion | Delayed MVP | Enforce MVP scope |
| Premature microservices | Operational complexity | Maintain modular monolith |
| Weak domain boundaries | Inconsistent business state | Centralized domain ownership |
| Poor memory relevance | Incorrect AI context | Retrieval evaluation |
| Agent unpredictability | Unreliable workflows | Bounded workflows and validation |
| Prompt injection | Unauthorized behavior | Guardrails and tool permissions |
| Duplicate external actions | Business impact | Idempotency and reconciliation |
| Integration instability | Feature unavailability | Graceful degradation |
| Background job duplication | Incorrect daily workflows | Idempotent scheduling |
| Inadequate testing | Production defects | Automated quality gates |
| High model costs | Unsustainable operation | Model routing and usage monitoring |
| Excessive context | Latency and cost | Relevance-aware context assembly |

# 20. Scope Control

The implementation plan must remain aligned with `MVP_SCOPE.md`.

The following should not be introduced into the MVP without explicit scope approval:

- Premature microservice decomposition.
- Kubernetes-based orchestration without a demonstrated need.
- Unnecessary multi-agent complexity.
- Unverified autonomous external actions.
- Excessive third-party integrations.
- Advanced analytics without a defined user need.
- Unnecessary infrastructure abstraction.
- Features that do not support the primary executive-assistant workflow.

A technically interesting feature is not automatically an MVP requirement.

# 21. Implementation Tracking

Each phase should be tracked through:

- Phase status.
- Feature status.
- Assigned owner.
- Dependencies.
- Target milestone.
- Test status.
- Acceptance status.
- Open blockers.
- Relevant decision references.

Recommended phase statuses:

- Not Started.
- In Progress.
- Blocked.
- In Review.
- Testing.
- Completed.

Detailed implementation-level work items should live in `TASKS.md`, not be duplicated here.

# 22. Open Planning Decisions

The following decisions remain open:

1. Exact phase dates and duration.
2. Development team size and ownership.
3. MVP feature prioritization if schedule changes.
4. Authentication provider.
5. Background job framework.
6. Scheduler implementation.
7. Deployment platform.
8. Object storage provider, if required.
9. External integration testing strategy.
10. AI evaluation thresholds.
11. Production performance targets.
12. Release rollout strategy.

These should be resolved through `DECISIONS.md` and tracked in `TASKS.md` where appropriate.

# 23. Definition of Implementation Complete

The implementation plan is complete when:

1. Every required MVP capability has an assigned phase.
2. Dependencies are understood.
3. Major architecture boundaries are respected.
4. Critical security requirements are included.
5. Testing is part of every phase.
6. AI evaluation is included where applicable.
7. External action safety is explicitly planned.
8. Observability and recovery are included.
9. Release readiness has defined exit criteria.
10. Remaining decisions are documented.

# 24. Final Implementation Principles

ActFlow development must follow these principles:

1. Build the foundation before advanced workflows.
2. Implement complete vertical slices.
3. Preserve domain ownership.
4. Keep Daily Workspace and General Assistant independent.
5. Build persistent memory before relying on it for complex workflows.
6. Introduce integrations incrementally.
7. Keep AI orchestration separate from business authority.
8. Require backend validation for consequential actions.
9. Test failure paths alongside successful paths.
10. Prioritize MVP outcomes over architectural complexity.
11. Measure performance before optimizing.
12. Record important technical decisions.

**The objective is not simply to build an AI assistant. It is to build a dependable executive operating workspace where business context, daily operations, memory, AI reasoning, and controlled execution work together.**

---

**Document Status:** Proposed Implementation Plan  
**Target:** MVP Q1 2027  
**Next Review:** After initial project foundation and task breakdown.