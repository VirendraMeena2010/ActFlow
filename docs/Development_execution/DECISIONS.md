# DECISIONS.md

# ActFlow — Architecture and Product Decision Register

**Document Type:** Architecture Decision Records (ADR) and Product Decision Register  
**Version:** 1.0  
**Status:** Active Decision Register  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

This document maintains a permanent, traceable record of important decisions made during ActFlow's product and engineering development.

It exists to:

- Document why important decisions were made.
- Preserve architectural reasoning.
- Prevent repeated discussions of previously resolved questions.
- Identify unresolved technical and product decisions.
- Record alternatives that were considered.
- Explain the consequences of selected approaches.
- Track decisions that may need revision as the product evolves.

Decisions must remain consistent with the product requirements, architecture, system design, security requirements, and implementation plan.

# 2. Decision-Making Principles

All significant ActFlow decisions should follow these principles.

## 2.1 Product Requirements First

Technical decisions must support documented product requirements rather than introduce unnecessary complexity.

## 2.2 Simplicity Before Distributed Complexity

Prefer the simplest architecture that satisfies current requirements.

Do not introduce microservices, distributed infrastructure, or additional dependencies without a demonstrated need.

## 2.3 Explicit Over Implicit

Important behavior must be documented explicitly.

This includes:

- Authorization.
- Data ownership.
- Memory lifecycle.
- Conversation lifecycle.
- Task and commitment relationships.
- External action approval.
- Background job execution.
- Failure recovery.

## 2.4 Backend Authority

The backend is responsible for enforcing business rules, authorization, validation, and consequential operations.

AI agents and frontend components cannot independently override these controls.

## 2.5 Reversibility

Prefer decisions that allow future changes without requiring extensive architectural replacement.

## 2.6 Evidence-Based Decisions

Important technical decisions should be based on:

- Product requirements.
- Measured performance.
- Security considerations.
- Operational complexity.
- Development cost.
- Reliability requirements.
- Maintainability.

# 3. Decision Status Definitions

| Status | Meaning |
|---|---|
| Proposed | Suggested direction awaiting confirmation |
| Accepted | Decision approved for implementation |
| Rejected | Considered and explicitly not selected |
| Deferred | Intentionally postponed |
| Superseded | Replaced by a newer decision |
| Under Review | Existing decision is being reconsidered |

A proposed technology must not be treated as an accepted architectural dependency.

# 4. Architecture Decision Record Format

Every significant decision should follow this structure.

## Decision ID

Unique identifier, such as `ADR-001`.

## Title

Short description of the decision.

## Status

Proposed, Accepted, Rejected, Deferred, or Superseded.

## Context

The problem or requirement that requires a decision.

## Decision

The selected approach or proposed direction.

## Alternatives Considered

Other approaches and why they were not selected.

## Consequences

Expected benefits, trade-offs, risks, and limitations.

## Dependencies

Related architectural components, documents, and decisions.

## Date

Date when the decision was proposed or accepted.

## Review Conditions

Circumstances that should trigger reconsideration.

# 5. Product and Architectural Decisions

The following decisions capture the foundational direction established for ActFlow.

Their status is explicitly distinguished from unresolved implementation choices.

## ADR-001 — Modular Monolith for MVP

<text>**Status:** Proposed — Preferred Architecture</text>

### Context

ActFlow includes multiple business domains:

- Daily Workspace.
- General Assistant.
- Tasks and commitments.
- Email intelligence.
- Calendar intelligence.
- Memory.
- AI orchestration.
- External action execution.

These domains require clear boundaries, but independent service deployment would introduce additional infrastructure and operational complexity.

### Decision

Use a modular monolith as the preferred MVP architecture.

Each domain should have clear ownership, interfaces, and internal boundaries.

### Alternatives Considered

- Microservices from the beginning.
- A single unstructured application.
- Serverless functions for all domain operations.

### Consequences

Benefits:
- Simpler deployment.
- Easier local development.
- Lower infrastructure complexity.
- Stronger transactional consistency.
- Clear future extraction boundaries.

Trade-offs:
- Requires disciplined module boundaries.
- A poorly structured monolith could become tightly coupled.
- Scaling individual domains independently is more difficult.

### Review Conditions

Reconsider when independently scaling or deploying a domain becomes a demonstrated requirement.

---

## ADR-002 — PostgreSQL as Authoritative Application Database

<text>**Status:** Proposed — Preferred Architecture</text>

### Context

ActFlow must persist:

- Users and workspaces.
- Tasks and commitments.
- Conversations.
- Memory records.
- Approval records.
- External action records.
- Integration metadata.
- Background job records.

These records require reliable relationships and transactional consistency.

### Decision

Use PostgreSQL as the authoritative application database.

### Alternatives Considered

- MongoDB as the primary application database.
- Separate databases for every business domain.
- Redis as the primary persistence layer.

### Consequences

Benefits:
- Relational integrity.
- Transactions.
- Structured queries.
- Mature indexing and migration support.
- Support for vector retrieval through pgvector.

Trade-offs:
- Requires careful schema design.
- High-volume specialized workloads may eventually require separate infrastructure.

### Review Conditions

Reconsider only if measured workload or product requirements justify a different persistence architecture.

---

## ADR-003 — pgvector for Memory Embeddings

<text>**Status:** Proposed — Preferred Architecture</text>

### Context

ActFlow requires semantic retrieval over persistent founder, business, and operational memory.

Introducing a separate vector database during MVP may increase infrastructure complexity.

### Decision

Use pgvector within PostgreSQL as the preferred initial vector storage and retrieval approach.

### Alternatives Considered

- Dedicated vector database.
- External managed vector service.
- Keyword-only retrieval.

### Consequences

Benefits:
- Reduced infrastructure complexity.
- Shared authorization and persistence model.
- Easier coordination between relational metadata and embeddings.

Trade-offs:
- Retrieval performance must be measured.
- Indexing and query strategies require evaluation.
- Very large-scale vector workloads may require reconsideration.

### Amendment (2026-11-27) — Durable store is authoritative; the in-memory store is an adapter

**Status:** Implemented in code; the durable path is **not yet verified against PostgreSQL** (migration, extension and query behaviour remain database-gated).

**Context.** The first implementation of NX-05-01 queried pgvector first and silently rebuilt an in-memory vector store whenever the durable query raised. That made the failure modes ADR-003 exists to prevent - a missing migration, a missing `vector` extension, a database outage - indistinguishable from a healthy semantic search: results kept appearing, tests stayed green, and only a warning log hinted that durability was gone.

**Decision.**

1. **One source of truth.** `memory_records` is authoritative; `memory_record_embeddings` (pgvector) is the only durable *retrieval* representation. There is no second persistent store.
2. **The in-memory store is a development/test adapter**, selected explicitly: it is used only when the caller supplies no database session, or when a caller that has no database opts in with `allow_in_memory_fallback=True`. It is never a substitute for a failed durable query.
3. **"No matches" and "store unavailable" are different answers.** An available store that ranks nothing returns an empty list and the caller falls back to lexical retrieval. An unavailable store returns no semantic items at all, logs at error level (`durable_semantic_retrieval_unavailable`) and records the state in `LangChainSemanticRetriever.last_durable_state` (`durable` / `unavailable` / `no_query_embedding` / `in_memory`).
4. **Authorization is unchanged.** Durable queries remain restricted to the caller's already-authorized record identifiers, filtered in SQL; ranking can reorder authorized records but never widen the candidate set.

**Alternatives considered.**

- *Keep the silent fallback* (previous behaviour): rejected - it conceals exactly the durability regressions the ADR is meant to guarantee.
- *Remove the in-memory store entirely*: rejected - offline tests and local development have no database, and the adapter keeps those paths deterministic and infrastructure-free.
- *Treat a durable failure as an error for the whole request*: rejected for now - context assembly degrades to lexical retrieval rather than failing the user's conversation; the degradation is reported instead of hidden.

**Failure behaviour.** Embedding refresh stays best-effort and isolated: it runs in its own savepoint after the memory transaction commits, so a provider or database failure never fails a committed memory write and never rolls back unrelated session work. Semantic retrieval failure surfaces as "no semantic items" plus an error-level signal, never as fabricated durable results.

**Migration and operational implications.** Environments require the `vector` extension and migration `a3c5e7f9b1d2`; without them retrieval degrades (visibly) to lexical search. Monitoring should alert on `durable_semantic_retrieval_unavailable`, and an operational diagnostic should assert that `memory_record_embeddings` exists and is populated. Local development and the offline suite need no database.

### Review Conditions

Review when memory volume or retrieval performance exceeds the validated MVP requirements.

---

## ADR-004 — Redis Is Not the Source of Truth

<text>**Status:** Proposed — Preferred Architecture</text>

### Context

ActFlow needs temporary caching and coordination for workflows and background execution.

Temporary infrastructure must not become the only location where important business information exists.

### Decision

Use Redis for temporary and coordination-oriented responsibilities.

Potential uses include:

- Cache.
- Temporary workflow coordination.
- Rate-limit state.
- Short-lived execution metadata.
- Background queue infrastructure if selected.

PostgreSQL remains authoritative for persistent business records.

### Alternatives Considered

- Redis as primary business storage.
- PostgreSQL-only implementation.
- Multiple independent temporary storage systems.

### Consequences

Benefits:
- Clear persistence ownership.
- Safer recovery after cache loss.
- Reduced coupling between business data and temporary infrastructure.

Trade-offs:
- Cache invalidation must be handled.
- Temporary state may need reconstruction.
- Redis availability can still affect performance and selected workflows.

### Review Conditions

Reconsider individual Redis responsibilities based on measured operational needs.

---

## ADR-005 — LangGraph for AI Workflow Orchestration

<text>**Status:** Proposed — Preferred Architecture</text>

### Context

ActFlow requires workflows involving multiple reasoning and execution stages.

Examples include:

- Morning Briefing.
- Meeting Preparation.
- Email Intelligence.
- Memory Retrieval.
- Action Proposal.
- Controlled Execution.

### Decision

Use LangGraph as the preferred AI workflow orchestration framework.

### Alternatives Considered

- Custom Python orchestration.
- Linear chains.
- Other agent orchestration frameworks.

### Consequences

Benefits:
- Explicit workflow structure.
- Stateful execution.
- Conditional transitions.
- Human approval integration.
- Workflow observability opportunities.

Trade-offs:
- Requires workflow-state discipline.
- Introduces framework-specific concepts.
- Long-running execution requires persistence and recovery design.

### Review Conditions

Reconsider if framework complexity exceeds its value or if core requirements cannot be satisfied reliably.

---

## ADR-006 — Separate Daily Workspace and General Assistant

<text>**Status:** Proposed — Product Architecture Requirement</text>

### Context

ActFlow supports two distinct conversation environments.

Daily Workspace is an operational environment associated with a particular date.

General Assistant is a topic-oriented environment initiated by the user.

Combining them would create ambiguity in conversation ownership, initialization, and lifecycle.

### Decision

Maintain two independent conversational environments.

Daily Workspace:
- Date-bound.
- Initialized automatically.
- Contains daily operational information and conversations.
- Supports system-initialized and user-created daily conversations.

General Assistant:
- User-initiated.
- Independent of Daily Workspace initialization.
- Maintains its own conversation history and lifecycle.

Both environments may retrieve shared authorized business memory.

### Alternatives Considered

- One unified conversation environment.
- Daily Workspace as a filter inside General Assistant.
- Automatically creating General Assistant conversations every day.

### Consequences

Benefits:
- Clear operational context.
- Independent conversation histories.
- More predictable lifecycle.
- Better user experience for daily work versus general discussion.

Trade-offs:
- Requires explicit environment-aware routing.
- Shared memory retrieval must respect environment boundaries.
- Frontend navigation must make the distinction clear.

### Review Conditions

Any future unification proposal must preserve the independent histories and lifecycle requirements.

---

## ADR-007 — Shared Memory, Independent Conversation Histories

<text>**Status:** Proposed — Product and AI Architecture Requirement</text>

### Context

Users should not need to repeat stable business information across different conversations.

However, sharing memory must not merge independent conversation histories.

### Decision

Maintain a shared authorized memory system that can be accessed by both conversational environments.

Conversation histories remain independent.

### Alternatives Considered

- Separate memory stores for each environment.
- Shared conversation history.
- No persistent memory.

### Consequences

Benefits:
- Consistent business context.
- Reduced repetition.
- Independent user experiences.
- Centralized memory control.

Trade-offs:
- Requires environment-aware context assembly.
- Requires careful authorization and relevance filtering.
- Memory updates must not automatically modify conversation histories.

### Review Conditions

Review if new workspace types or additional users require different memory scopes.

---

## ADR-008 — Tasks and Commitments Are Separate Entities

<text>**Status:** Proposed — Domain Architecture Requirement</text>

### Context

A commitment represents an obligation or expected outcome.

A task represents an actionable unit of work.

One commitment may require multiple tasks.

### Decision

Maintain separate task and commitment entities with an explicit relationship.

Completing an individual task must not automatically fulfill its associated commitment.

### Alternatives Considered

- Treat every commitment as a task.
- Use a single work-item entity.
- Infer commitment completion from task completion.

### Consequences

Benefits:
- Better business semantics.
- More accurate commitment tracking.
- Support for multiple tasks per obligation.
- Independent lifecycle management.

Trade-offs:
- Requires relationship management.
- Requires separate status-transition rules.
- Reporting must distinguish task completion from commitment fulfillment.

### Review Conditions

Review only if product requirements establish a materially different business model.

---

## ADR-009 — Explicit Approval for Consequential External Actions

<text>**Status:** Proposed — Security Requirement</text>

### Context

ActFlow may generate or execute actions involving external systems, including email and calendar operations.

AI-generated output cannot be treated as authorization.

### Decision

Use a controlled action lifecycle:

1. Agent proposes an action.
2. Backend validates the proposal.
3. User reviews the action.
4. User explicitly approves the exact parameters.
5. Backend validates authorization again.
6. Approved action is executed.
7. Result is verified or reconciled.
8. An audit record is maintained.

Changes to approved parameters invalidate the approval.

### Alternatives Considered

- Automatic execution based on agent confidence.
- Conversational approval without exact parameter binding.
- Frontend-only approval enforcement.

### Consequences

Benefits:
- Clear authorization boundaries.
- Reduced accidental external side effects.
- Auditable execution.
- Better protection against prompt injection.

Trade-offs:
- Additional user interaction.
- More backend state management.
- Approval expiry and cancellation policies require definition.

### Review Conditions

The core approval requirement is not optional. Future action types may require additional risk-specific controls.

---

## ADR-010 — Agents Must Use Backend Domain Services

<text>**Status:** Proposed — Security and Architecture Requirement</text>

### Context

AI workflows need access to application data and external operations.

Direct database access or unrestricted external API access from agents would bypass domain validation and authorization.

### Decision

Agents interact with business capabilities through registered tools and authorized backend domain services.

### Alternatives Considered

- Direct agent database access.
- Unrestricted external API access.
- Business logic implemented entirely inside prompts.

### Consequences

Benefits:
- Centralized validation.
- Consistent authorization.
- Easier testing.
- Better auditability.
- Reduced coupling between prompts and infrastructure.

Trade-offs:
- Requires explicit tool interfaces.
- Additional service-layer implementation.
- Tool contracts must be maintained.

### Review Conditions

The backend authority requirement remains foundational as agent capabilities expand.

---

## ADR-011 — Separate Drafting from Email Sending

<text>**Status:** Proposed — Product and Security Requirement</text>

### Context

Generating an email draft is not equivalent to sending an email.

A draft may require review, editing, and explicit authorization.

### Decision

Treat drafting and sending as separate operations.

Email transmission requires the approved action-execution lifecycle.

### Alternatives Considered

- Automatically send generated email.
- Treat draft generation as implicit send authorization.

### Consequences

Benefits:
- User control.
- Reduced accidental communication.
- Clear audit trail.
- Safer agent behavior.

Trade-offs:
- Additional approval interaction.
- More execution states.

### Review Conditions

No change to the separation principle without an explicit product and security review.

---

## ADR-012 — Modular Frontend and Backend Domain Ownership

<text>**Status:** Proposed — Preferred Architecture</text>

### Context

ActFlow has multiple business domains that must evolve without unnecessary coupling.

### Decision

Organize frontend and backend code around clear product and domain responsibilities.

Domain modules should own their respective business rules and persistence operations.

### Alternatives Considered

- Entirely flat application structure.
- One large shared service.
- Frontend-owned business logic.

### Consequences

Benefits:
- Easier maintenance.
- Clear ownership.
- Better testability.
- Reduced accidental coupling.

Trade-offs:
- Requires consistent module boundaries.
- Shared capabilities need deliberate interfaces.

### Review Conditions

Reconsider module boundaries when new features reveal repeated or unclear responsibilities.

## ADR-013 - Explicit Memory Controls and Safe Lexical Context

**Status:** Accepted
**Date:** 2026-11-07
**Scope:** Current explicit-user memory, not automatic capture or semantic retrieval.

### Context

Persistent memory was an empty scaffold. Embedding-model selection and automatic capture eligibility remain open. Existing conversation responses are workspace-visible; injecting user-private facts would bypass memory privacy through persisted replies.

### Decision

- Persist explicitly reviewed user input, with server-owned `user_confirmed` verification and optional provenance from the caller's own completed message.
- Persist Founder Profile, Business Knowledge and Recent Operations. Ephemeral Context remains transient and is never automatically saved.
- Default to private ownership within one organization. Private records are owner-only across that organization's authorized workspaces and never enter workspace-visible replies.
- Workspace sharing is limited to the exact workspace. Explicit organization sharing exposes records to active members across authorized Daily and General environments.
- Only the creator may mutate memory. Scope, category, provenance and topic key are immutable; widening access requires a separate explicit creation.
- Creator-authorized exclusion and hard deletion remain available in archived workspaces; creation, correction, restoration and supersession stay blocked there.
- Require expected versions and row locks. Preserve correction/supersession snapshots; reject active duplicate normalized content and topic keys within the same scope/category.
- Hard deletion removes the selected record, all its versions and its generated lexical index transactionally. Audit events contain action metadata, not content. Separate superseded records and transcripts are not silently deleted.
- Recent Operations requires a user-selected future expiry within 14 days. Expiry excludes retrieval; no automatic permanent retention or scheduled purge policy is inferred.
- Use PostgreSQL English full-text search as a labeled lexical fallback. Retain strongest distinct query-term coverage, then normalized rank and recency. This is an algorithm, not a semantic-quality score.
- Bound injected memory to five complete records and 6,000 characters. Treat it as untrusted reference data, surface detected keyed conflicts and record IDs/versions rather than content in generation metadata.
- Omit grounded assistant messages from future model context if their referenced shared facts were deleted, excluded, superseded, expired or corrected. Do not rewrite the transcript.
- Grounding dependencies propagate transitively from retained assistant history into subsequent reply metadata, even with no new lexical retrieval; identifiers/versions only, never copied fact content.

### Alternatives and Consequences

An unselected embedding provider, automatic capture, private facts in shared replies and silent global retention defaults were not introduced. Semantic retrieval, unkeyed conflict detection and automatic purge remain unfinished. Private-memory assistance needs an owner-only response boundary; the completed workspace-visible conversation policy is unchanged.

**Implementation:** Migration `f6a8c2d4e9b1`, `app/memory`, `/memories` and reviewed frontend controls. Review when embedding selection, private response visibility or retention policy is approved.

## ADR-014 - Manual Task and Commitment Lifecycles

**Status:** Accepted
**Date:** 2026-11-07
**Scope:** Manual management and reviewed conversation sources, not AI extraction, reminders or external execution.

### Context

The product defines Pending states while the database document lists TODO/OPEN/BLOCKED/OVERDUE as suggestions. The product specifies one related commitment per task; multiple commitments per task need explicit future support. No existing work data needs compatibility aliases.

### Decision

- Task states: `pending`, `in_progress`, `completed`, `cancelled`. Commitment states: `pending`, `in_progress`, `fulfilled`, `cancelled`.
- Priorities: `low`, `medium`, `high`, `urgent`, default `medium`.
- Create Pending records. Pending/In Progress may move to either active state or an explicitly chosen terminal state. Terminal records cannot be reopened through ordinary status updates.
- Derive overdue from due time and a non-terminal state; do not persist a competing overdue lifecycle.
- Due and scheduled timestamps are independent timezone-aware planning facts. Catch-up after due is valid and stays overdue; never silently shift either date. Query range bounds must remain ordered.
- Keep separate tables, timestamps and validation. One commitment has many tasks; a task has at most one commitment. Task completion/cancellation never changes commitment status; fulfillment never completes tasks.
- Bind records/links to one organization and workspace, deriving organization from authorized access. Reject cross-tenant/cross-workspace links at service and database boundaries.
- Creators and active organization owners/admins manage records. Assigned task users or responsible commitment owners may also make explicit lifecycle changes. Frontend flags are not authority.
- Validate responsible users against active organization membership. Do not infer missing due dates or stakeholder identities.
- Require expected versions for mutations/links, transactional row locks and content-free audit metadata.
- DELETE archives the selected record and removes its links without changing related lifecycles or deleting unrelated work.
- Conversation-source actions open review forms and accept only the caller's own completed user message. Tentative language becomes no obligation without an explicit creation action.

### Alternatives and Consequences

Non-product status aliases, many-to-many task links and automatic fulfillment were not introduced. Automatic extraction, reminders, natural-language tools, cross-workspace migration and account/offboarding retention require separate documented workflows/decisions. Review when the product expands relationships, terminal reopening or sharing semantics.

## ADR-015 - Single Admin, Separate Identities, Explicit Assignments and Scoped Memory

**Status:** Accepted from the user-confirmed completion architecture, 2026-11-09.

This decision overrides draft Owner/equivalent-administrator roles, optional Admin employee membership, implicit workspace assignment, and Admin-only organization-shared-memory statements. It refines ADR-013 rather than removing its creator-based organization-sharing policy.

- Exactly one active Admin per active organization; no Owner or equivalent role. Admin identities never have employee WorkspaceMembership.
- Admin and employee login identities use the existing shared authentication endpoints but cannot mix retained organization-membership roles. First enrollment establishes identity class; inactive/removed memberships retain it. This avoids a speculative identity-column backfill.
- Admin transfer targets a separate registered non-employee identity. The outgoing Admin becomes removed, retaining Admin role. The new `/transfer-admin` path is authoritative; `/transfer-ownership` is a deprecated compatibility URL only.
- Employees have zero assignments while onboarding/unassigned and exactly one when accessing a workspace. Lifetime organization/user uniqueness retains one assignment row; explicit reassignment/reactivation reuses it and preserves audit history. Removal, deactivation, and rejoining cannot restore stale access automatically.
- Workspace creation is available to Admins and explicitly permissioned employees. `can_create_workspaces` defaults false; creation does not assign or select the creator's workspace and grants no administrative capabilities.
- Admin Portal uses organization-level authority and separate workspace metadata management, not employee operational APIs. Organization deletion is soft: access and pending invitations are revoked while identity/audit records remain.
- `admin_private` ownership is specific user plus organization. Existing `private` (employee), `workspace`, and `organization` literals/records are preserved. Workspace-shared mutations are Admin-only through every API/service path. Organization-shared authorized-creator permissions remain unchanged.
- Account token versions support durable logout revocation; password bounds match bcrypt's UTF-8 byte limits. Local auth throttling is not a substitute for a trusted shared edge limiter in multi-worker deployment.
- Migrations `9a2c4e6f8b10` and `a1b3c5d7e9f0` are authored and statically validated, not executed. They do not assign employees or convert/backfill legacy identity/memory data. Preflight refuses inconsistent legacy state for explicit operator resolution.

Unresolved: shared-memory creator/account-deletion retention, external-action approver permissions/expiry, semantic-vector configuration/evaluation, durable workflow restart recovery, and live database/provider/deployment validation. Inaccessible legacy Admin-owned `private` records require an explicit classification/retention decision, not automatic relabeling.

## ADR-016 - Gated Google Write Scopes and Executed-Action Integrity

**Status:** Accepted, 2026-11-25.

### Context

Email and calendar actions were previously defined but had no execution path: approval was recorded and nothing happened, so an approved action could never produce a real provider effect. Production readiness also requires that a request never reports success it did not confirm.

### Decision
- Google consent requests read scopes by default. Write scopes (`gmail.send`, `gmail.compose`, `calendar.events`) are requested only when `GOOGLE_WRITE_SCOPES_ENABLED` is enabled by an operator. Accounts that granted read-only scopes keep working for reads; writes fail closed with `reauthorization_required` or `insufficient_permission`.
- Only an approved proposal is dispatched, and execution re-reads the stored proposal inside its own transaction. The approval binding hash covers the tool identity and canonicalized parameters, so parameters cannot be edited between approval and execution.
- Execution states are `executing`, `executed`, `failed` and `uncertain`. A timeout or a provider response without a reference is `uncertain` and must be reconciled; it is never reported as success and never retried blindly.
- Each execution carries a deterministic idempotency key derived from the proposal, and the Gmail Message-ID is derived from it, so a duplicate send is detectable by the provider.
- Every execution, failure and repair writes an audit event containing identifiers and status only, never email bodies, calendar descriptions or credentials.
- `uncertain` was added to the action status constraint by merge migration `f7b1c2d3e4a5`, which also converts the parameter columns to JSONB.

### Consequences
Write paths are exercised only by automated tests until a Google account grants write scopes and an approved action is executed against the live provider; that remains unverified. Enable `GOOGLE_WRITE_SCOPES_ENABLED` deliberately, because consent then covers send and modify capabilities for every connected account.

# 6. Technology Selection Register

This section records technology directions separately from accepted architecture requirements.

The following are preferred candidates, not automatically finalized production selections.

| Area | Preferred Direction | Status |
|---|---|---|
| Backend | Python + FastAPI | Proposed |
| AI orchestration | LangGraph | Proposed |
| Primary database | PostgreSQL | Proposed |
| Vector retrieval | pgvector | Proposed |
| Cache and coordination | Redis | Proposed |
| Frontend | React + TypeScript | Proposed |
| Database access | SQLAlchemy | Proposed |
| Validation | Pydantic | Proposed |
| Schema migrations | Alembic | Proposed |
| LLM gateway | LiteLLM | Under Evaluation |
| LLM observability | Langfuse | Proposed |
| AI evaluation | DeepEval | Proposed |
| Distributed tracing | OpenTelemetry | Under Evaluation |
| Error monitoring | Sentry | Under Evaluation |
| Metrics | Prometheus-compatible metrics | Proposed |
| Background jobs | Celery or ARQ | Unresolved |
| Scheduling | Dedicated scheduler or selected job framework | Unresolved |
| API communication | REST | Preferred |
| Streaming | SSE or WebSockets | Unresolved |

Final selections must be recorded with an explicit decision status and rationale.

# 7. Open Technical Decisions

The following questions remain unresolved and must be evaluated before their relevant implementation stages.

## DEC-TECH-001 — Authentication Provider

**Status:** Open

Questions:
- Which authentication provider should be used?
- How should session lifecycle be handled?
- What workspace membership model is required?
- How should OAuth identity be associated with application users?

Evaluation criteria:
- Security.
- Integration complexity.
- Development speed.
- Cost.
- Provider portability.

## DEC-TECH-002 — Background Job Framework

**Status:** Open

Candidates:
- Celery.
- ARQ.
- Another suitable Python background job framework.

Evaluation criteria:
- Persistent job execution.
- Retry support.
- Scheduling compatibility.
- Operational complexity.
- Redis or PostgreSQL integration.
- Recovery and observability.

## DEC-TECH-003 — Scheduler Architecture

**Status:** Open

Questions:
- Should scheduling be implemented through the background job framework?
- Is a separate scheduler required?
- How will timezone-aware recurring workflows be represented?
- How will missed executions be recovered?
- How will duplicate triggers be prevented?

## DEC-TECH-004 — LLM Gateway

**Status:** Under Evaluation

Candidate: LiteLLM.

Evaluation criteria:
- Provider abstraction.
- Model routing.
- Rate limits.
- Retry policies.
- Fallback behavior.
- Cost tracking.
- Integration with LangGraph.
- Observability compatibility.

The gateway must not become the owner of application authorization or domain business rules.

## DEC-TECH-005 — AI Evaluation Framework

**Status:** Under Evaluation

Candidate: DeepEval.

Questions:
- Which metrics are appropriate for retrieval evaluation?
- How will generation quality be evaluated?
- How will tool execution be tested?
- How will regression datasets be maintained?
- How will human review be incorporated?

## DEC-TECH-006 — Distributed Tracing

**Status:** Under Evaluation

Candidate: OpenTelemetry.

Questions:
- Which traces should be captured?
- How should LangGraph traces connect to API traces?
- How should background jobs preserve correlation?
- How should external integration calls be represented?

## DEC-TECH-007 — Streaming Protocol

**Status:** Open

Candidates:
- Server-Sent Events.
- WebSockets.

Evaluation criteria:
- One-way versus bidirectional communication.
- AI response streaming.
- Connection management.
- Deployment compatibility.
- Frontend complexity.

## DEC-TECH-008 — Object Storage

**Status:** Open

Questions:
- Does the MVP require attachments or document storage?
- Which storage provider should be selected?
- How will access control and signed URLs work?
- How will deletion and retention be handled?

## DEC-TECH-009 — Deployment Platform

**Status:** Open

Questions:
- Which backend hosting platform should be used?
- Where should PostgreSQL and Redis be hosted?
- How will frontend and backend deployment be coordinated?
- What backup and recovery capabilities are available?

## DEC-TECH-010 — Production Authentication and OAuth Token Storage

**Status:** Open

Questions:
- How will OAuth tokens be encrypted?
- How will token refresh be coordinated?
- How will users disconnect integrations?
- How will revoked permissions be detected?
- How will credential access be restricted?

# 8. Open Product Decisions

## DEC-PROD-001 — Multi-User Workspace Model

**Status:** Membership and identity model resolved by ADR-015; external-action approval policy remains open.

ActFlow is organizational and multi-member, with one Admin, separate employee identities, explicit single-workspace assignments, and authorized shared memory. Consequential external-action approvers/expiry must not be invented from these membership rules.

## DEC-PROD-002 — Memory Approval Policy

**Status:** Open

Questions:
- Which memory types can be automatically saved?
- Which memory types require user confirmation?
- How should inferred information be distinguished from explicit user statements?
- What confidence and provenance information should be retained?

The memory system must not silently treat every conversational statement as permanent memory.

## DEC-PROD-003 — Memory Retention

**Status:** Open

Questions:
- What is the retention policy for recent operational context?
- How long should ephemeral context remain available?
- How should deleted and superseded records be handled?
- What export and deletion capabilities are required?

## DEC-PROD-004 — Approval Expiry

**Status:** Open

Questions:
- Should approvals expire?
- What happens if an external event changes after approval?
- How should stale approvals be invalidated?
- Can users revoke pending approvals?

## DEC-PROD-005 — Integration Synchronization

**Status:** Open

Questions:
- How frequently should Gmail and Calendar synchronize?
- Which synchronization model is appropriate?
- Are provider webhooks required?
- How should missed updates be recovered?
- How will duplicate synchronization events be handled?

## DEC-PROD-006 — MVP Integration Scope

**Status:** Open

Questions:
- Which Gmail operations are mandatory?
- Which Google Calendar operations are mandatory?
- Are attachments included?
- Are calendar creation and modification both included?
- Which email actions are excluded from MVP?

## DEC-PROD-007 — Daily Workspace Date Boundary

**Status:** Open

The product requires timezone-aware daily workspaces.

The following details require final specification:
- User timezone configuration.
- Timezone change behavior.
- Operational day boundary.
- Historical Daily Workspace access.
- Missed scheduled workflow handling.

## DEC-PROD-008 — Notification Delivery

**Status:** Open

Questions:
- Are in-app notifications sufficient for MVP?
- Are email or push notifications required?
- How should scheduled workflow failures be communicated?
- Which notifications require user preferences?

# 9. Decision Dependencies

Some decisions depend on earlier architectural choices.

| Decision | Depends On |
|---|---|
| Background job framework | Job execution requirements |
| Scheduler architecture | Background execution model and timezone policy |
| LLM gateway | Model routing requirements |
| AI evaluation framework | AI workflow design and evaluation datasets |
| Tracing architecture | API, LangGraph, and background job boundaries |
| OAuth token storage | Authentication and integration architecture |
| Workspace roles | Multi-user workspace model |
| Memory approval policy | Memory architecture and user-control requirements |
| Approval expiry | Action lifecycle and external integration behavior |
| Integration synchronization | Gmail and Calendar integration requirements |
| Deployment platform | Infrastructure and operational requirements |

A dependent decision should not be finalized without reviewing its prerequisites.

# 10. Decision Change Management

Existing decisions must not be silently changed.

When a decision requires revision:

1. Identify the original decision.
2. Explain the new requirement or evidence.
3. Evaluate the current approach.
4. Compare alternatives.
5. Record the replacement decision.
6. Mark the previous decision as superseded where appropriate.
7. Identify affected documents and implementation tasks.
8. Update architecture and implementation documentation.
9. Communicate migration or compatibility requirements.

Historical decision records should remain available.

# 11. Decision Review Triggers

Review relevant decisions when:

- MVP requirements change.
- A technology becomes unsuitable.
- Performance measurements expose architectural limitations.
- Security requirements change.
- Operational complexity becomes excessive.
- Integration limitations emerge.
- Product usage reveals new workflows.
- A decision creates repeated implementation problems.

Review does not automatically mean replacing the current approach.

# 12. Decision Traceability

Important decisions should link to their relevant documentation.

| Decision | Related Documentation |
|---|---|
| Modular monolith | ARCHITECTURE.md, SYSTEM_DESIGN.md |
| PostgreSQL authority | DATABASE_SCHEMA.md, TECH_STACK.md |
| pgvector | MEMORY_ARCHITECTURE.md |
| Redis responsibilities | SYSTEM_DESIGN.md, TECH_STACK.md |
| LangGraph | AGENT_DESIGN.md, AGENT_WORKFLOWS.md |
| Conversation separation | PRD.md, USER_FLOWS.md |
| Shared memory | MEMORY_ARCHITECTURE.md |
| Task and commitment separation | DATABASE_SCHEMA.md, FEATURE_SPECIFICATIONS.md |
| External action approval | GUARDRAILS.md, TOOL_REGISTRY.md |
| Backend domain authority | ARCHITECTURE.md, API_SPECIFICATION.md |
| Email drafting and sending | INTEGRATION_DESIGN.md, GUARDRAILS.md |

Implementation tasks should reference relevant decision IDs where a decision affects implementation.

# 13. Decision Register Maintenance

The project owner or designated technical decision-maker is responsible for maintaining this register.

For each new decision:

- Assign a unique ID.
- Record the context.
- Document alternatives.
- State the decision status.
- Record consequences.
- Link affected documents.
- Identify review conditions.

For each unresolved decision:

- Keep it explicitly marked as open.
- Assign an owner when implementation planning begins.
- Define the evaluation criteria.
- Resolve it before the dependent feature reaches its implementation gate.

# 14. Current Decision Summary

## Preferred Architectural Direction

- Modular monolith for MVP.
- PostgreSQL as authoritative application storage.
- pgvector for initial semantic memory retrieval.
- Redis for temporary caching and coordination.
- LangGraph for AI workflow orchestration.
- Separate Daily Workspace and General Assistant environments.
- Shared authorized memory with independent conversation histories.
- Separate task and commitment entities.
- Backend-controlled tool execution.
- Explicit approval for consequential external actions.
- Separate email drafting and sending.

## Unresolved Areas

- Authentication provider.
- Background job framework.
- Scheduler implementation.
- LLM gateway selection.
- Evaluation framework configuration.
- Distributed tracing configuration.
- Streaming protocol.
- Object storage.
- Deployment platform.
- Multi-user workspace model.
- Memory approval and retention policy.
- Approval expiry.
- Integration synchronization.
- Final MVP integration scope.

---

**Document Status:** Active Decision Register  
**Architecture Principle:** Document decisions explicitly, preserve their history, and distinguish confirmed requirements from proposed technology choices.

**Next Review:** Before implementation decisions become production dependencies.
