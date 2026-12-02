# ACCEPTANCE_CRITERIA.md

# ActFlow — Product and Engineering Acceptance Criteria

**Document Type:** Product and Engineering Quality Specification  
**Version:** 1.0  
**Status:** Proposed  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

This document defines the conditions that must be satisfied before ActFlow features, workflows, and the overall MVP can be considered complete.

It establishes measurable expectations for:

- Product functionality.
- User experience.
- Business rules.
- Data integrity.
- AI behavior.
- Memory retrieval.
- External integrations.
- Action authorization.
- Security.
- Reliability.
- Performance.
- Testing.
- Release readiness.

The purpose is to prevent features from being marked complete merely because their basic implementation exists.

A feature is accepted only when its expected behavior is demonstrated and its relevant quality requirements are satisfied.

# 2. Acceptance Principles

All acceptance decisions must follow these principles.

## 2.1 Requirements-Based Acceptance

Every feature must be evaluated against its documented product requirements and user flows.

Relevant specifications include:

- `PRD.md`
- `USER_FLOWS.md`
- `FEATURE_SPECIFICATIONS.md`
- `MVP_SCOPE.md`

## 2.2 Business-Rule Acceptance

The system must enforce business rules at the backend/domain layer.

Frontend validation and AI-generated instructions are not sufficient enforcement mechanisms.

## 2.3 Observable Acceptance

Every important acceptance condition must be verifiable through at least one appropriate method:

- Automated test.
- API test.
- Integration test.
- End-to-end test.
- Evaluation dataset.
- Manual product verification.
- Operational monitoring.

## 2.4 Security-First Acceptance

Security-sensitive functionality cannot be accepted if it works only under normal conditions but fails under unauthorized or adversarial conditions.

## 2.5 AI-Specific Acceptance

AI features must be evaluated on their behavior, not merely on whether the model returns a response.

Evaluation must consider:

- Context relevance.
- Factual grounding.
- Output structure.
- Tool correctness.
- Permission boundaries.
- Failure behavior.
- Consistency.
- Traceability.

## 2.6 No Silent Failure

Critical operations must have observable outcomes.

The system must not silently discard user data, falsely report successful external actions, or conceal unresolved execution states.

# 3. Acceptance Levels

ActFlow uses four acceptance levels.

| Level | Scope | Acceptance |
|---|---|---|
| L1 — Component | Individual service, component, or function | Unit-level requirements pass |
| L2 — Feature | Complete product feature | Feature behavior and business rules pass |
| L3 — Workflow | Multiple components working together | End-to-end workflow passes |
| L4 — Release | Complete MVP | Release-wide quality and security requirements pass |

A feature may pass component tests while failing workflow acceptance.

For example, a meeting briefing generator may work independently, but the complete meeting preparation workflow is not accepted until calendar retrieval, context assembly, scheduling, persistence, and Daily Workspace integration work together.

# 4. Global Acceptance Requirements

These requirements apply across the product.

## AC-GLOBAL-001 — Workspace Isolation

- Users must access only their authorized workspace data.
- Every protected operation must validate workspace ownership or membership.
- Unauthorized cross-workspace access must be rejected.
- Data isolation must hold across API endpoints, background jobs, AI workflows, and integrations.

**Priority:** Critical

## AC-GLOBAL-002 — Data Persistence

- Important business records must persist across sessions.
- Persisted data must remain available after application restarts.
- Successful writes must not depend on temporary cache availability.
- Database failures must be surfaced and handled safely.

**Priority:** Critical

## AC-GLOBAL-003 — Data Consistency

- Domain relationships must remain valid.
- Invalid state transitions must be rejected.
- Related updates must use appropriate transactional boundaries.
- Partial failures must not silently create inconsistent business state.

**Priority:** Critical

## AC-GLOBAL-004 — Error Handling

- Errors must be classified and handled at appropriate boundaries.
- Users must receive understandable error messages.
- Sensitive implementation details must not be exposed.
- Critical failures must be observable.
- Retry behavior must follow the documented retry policy.

**Priority:** Critical

## AC-GLOBAL-005 — Observability

- Critical application operations must be traceable.
- Errors must include sufficient diagnostic context.
- AI workflows must expose relevant execution traces.
- External actions must have durable audit records.
- Sensitive data must be appropriately redacted.

**Priority:** High

## AC-GLOBAL-006 — Authorization

- Authentication and authorization must be enforced by backend services.
- The frontend must not be trusted as the authorization authority.
- AI agents must not bypass backend authorization.
- External actions must be authorized independently of model output.

**Priority:** Critical

# 5. Authentication and Workspace Acceptance

## AC-AUTH-001 — User Authentication

A user must be able to authenticate through the selected authentication mechanism.

Acceptance conditions:

- Valid credentials or authentication tokens are accepted.
- Invalid or expired authentication is rejected.
- Authenticated identity is resolved correctly.
- Protected endpoints reject unauthenticated requests.
- Authentication failures do not reveal sensitive account information.

**Priority:** Critical

## AC-AUTH-002 — Workspace Access

- Authorized users can retrieve their workspace.
- Workspace ownership and membership are validated.
- Unauthorized users cannot retrieve workspace information.
- Workspace-specific operations remain isolated.

**Priority:** Critical

## AC-AUTH-003 — Session Security

- Session or token validation occurs on protected operations.
- Expired credentials are handled safely.
- Credential refresh follows the selected authentication provider's requirements.
- Sensitive credentials are never exposed in frontend responses or logs.

**Priority:** Critical

# 6. Core Business Domain Acceptance

## Manual Work Evidence (2026-11-07)

AC-DOMAIN-001 through 004 are verified for ADR-014's manual task/commitment scope: owned PostgreSQL API/role/tenant/relationship/concurrency/migration/rollback cases, frontend components, and real-API desktop/mobile journeys. They cover user-reviewed source creation, assignments, independent aware dates/overdue, explicit completion/fulfillment, version-bound links and archival without lifecycle propagation.

This does not complete automatic commitment identification, task extraction, reminders, natural-language tools or scheduled Daily Cockpit assembly. Existing conversation persistence is preserved rather than reimplemented; the broader domain phase is not marked complete.

## AC-DOMAIN-001 — Task Creation

- A user can create a task.
- Required fields are validated.
- Task ownership and workspace association are correct.
- Invalid task data is rejected.
- Successfully created tasks can be retrieved.

**Priority:** Critical

## AC-DOMAIN-002 — Task Updates

- Authorized users can update supported task fields.
- Invalid updates are rejected.
- Task status transitions follow defined business rules.
- Updates persist across sessions.

**Priority:** Critical

## AC-DOMAIN-003 — Commitment Management

- A user can create and retrieve commitments.
- Commitment ownership and workspace association are enforced.
- Commitment status changes follow defined rules.
- Commitment updates persist correctly.

**Priority:** Critical

## AC-DOMAIN-004 — Task and Commitment Separation

- A commitment remains a distinct business entity from a task.
- One commitment may be associated with multiple tasks.
- Completing an individual task does not automatically fulfill its parent commitment.
- Commitment status changes must follow commitment-specific rules.
- The relationship between tasks and commitments remains consistent.

**Priority:** Critical

## AC-DOMAIN-007 — AI Task and Commitment Extraction

- The assistant can extract actionable tasks and explicit commitments from a conversation using the LLM gateway.
- Extracted items are distinguished as tasks or commitments only when explicit and supported by a source message; tentative or unsupported statements are not extracted.
- Structured model output is validated before persistence; invalid output is rejected with a clear error and no partial records.
- Each suggestion preserves a reference to its source conversation message.
- Duplicate suggestions against an existing pending suggestion or an existing work record for the same source are suppressed.
- Extraction respects workspace timezone and tenant isolation; users see only suggestions for their own workspace.
- Suggestions are presented for review; users can edit fields, approve, reject, or dismiss them.
- Approving a suggestion creates a task or commitment only after explicit user approval, using the existing work domain services, and marks the suggestion approved.
- Rejected or dismissed suggestions are not converted into work records.
- Concurrent decisions on the same suggestion are handled with version checks; stale or already-decided suggestions are rejected.
- Provider failures and invalid model outputs are handled safely without creating work records.

**Priority:** Critical

## AC-DOMAIN-008 — AI Guardrails and Policy Enforcement

- A centralized guardrails layer evaluates AI inputs, outputs, and proposed actions before they affect application state.
- Every evaluation runs against a named, versioned policy; unknown or disabled policies fail closed (reject).
- Input guardrails reject malformed input, oversized input, prompt-injection patterns, and cross-tenant organization/workspace references.
- Output guardrails validate structured model output against a schema, reject invalid JSON, and detect missing required fields.
- Action guardrails enforce server-side authorization, organization/workspace boundaries, action allowlists, and explicit approval requirements for consequential actions.
- Permission is revalidated at action evaluation time; changed action parameters that cross tenant boundaries are rejected.
- Guardrail decisions are logged as structured observability events with correlation/request IDs, workflow, stage, policy id/version, outcome, violation category, reason, and duration; no secrets or full conversation content are logged.
- Decisions are fail-closed: validation or enforcement failures raise errors rather than silently bypassing controls.
- Guardrail behavior is covered by deterministic unit, service, and API tests spanning legitimate input, malformed input, prompt injection, untrusted content, cross-tenant access, unauthorized actions, invalid structured output, provider failures, and approval-required actions.

**Priority:** Critical

## AC-DOMAIN-005 — Conversation Persistence

- Conversations are associated with the correct user and workspace.
- Messages persist in the correct conversation.
- Conversation history can be retrieved.
- Messages remain ordered correctly.
- Unauthorized users cannot access another user's conversations.

**Priority:** Critical

## AC-DOMAIN-006 — Business Context

- Authorized users can create and update supported business profile information.
- Business information is associated with the correct workspace.
- Invalid updates are rejected.
- AI context retrieval uses only authorized business information.

**Priority:** High

# 7. Conversation Environment Acceptance

## AC-CONV-001 — Daily Workspace Initialization

- A Daily Workspace is initialized for the correct operational date.
- The date is calculated using the configured user timezone.
- Repeated initialization requests do not create duplicate daily workspaces.
- Existing daily workspace data is preserved.
- Daily Workspace retrieval returns the correct date-bound environment.

**Priority:** Critical

## AC-CONV-002 — Daily Workspace Conversations

- Users can create conversations associated with a Daily Workspace.
- Conversations are associated with the correct operational date.
- System-initialized conversations can be distinguished from user-created conversations.
- Daily conversation history remains accessible.
- Conversations do not leak into unrelated daily workspaces.

**Priority:** Critical

## AC-CONV-003 — General Assistant Independence

- Users can initiate General Assistant conversations independently.
- General Assistant conversations do not require Daily Workspace initialization.
- Conversation history persists independently.
- General Assistant conversations are not automatically associated with a daily operational date.

**Priority:** Critical

## AC-CONV-004 — Environment Isolation

- Daily Workspace and General Assistant maintain independent conversation histories.
- Their lifecycles remain independent.
- Shared memory access does not merge conversation histories.
- Context from one environment is not automatically injected into another without relevance and authorization checks.

**Priority:** Critical

## AC-CONV-005 — Shared Authorized Context

- Both environments can access authorized shared business context.
- Retrieved context is relevant to the current conversation.
- Unauthorized context is excluded.
- Temporary conversation state does not become permanent memory without the appropriate memory process.

**Priority:** High

# 8. Memory Acceptance

## Current Evidence (2026-11-07)

ADR-013's explicit memory, lexical retrieval and controls have deterministic/API/concurrency tests in owned PostgreSQL schemas, component tests, intercepted browser tests and real-API PostgreSQL desktop/mobile journeys. They cover persistence, isolation, provenance, corrections/supersession, deletion/exclusion, archived creator cleanup, stale-success feedback and bounded shared context. Browser model calls are disabled, not externally verified.

AC-MEM-002 remains partial because semantic retrieval is not implemented. AC-MEM-006 covers detected keyed conflicts/duplicates, not unkeyed semantic discovery. Private facts deliberately do not enter workspace-visible replies. Vector-provider, live-model, global-retention and production privacy verification are not claimed.

## AC-MEM-001 — Memory Persistence

- Approved memory records persist in PostgreSQL.
- Memory records remain available across separate sessions.
- Memory data is associated with the correct user or workspace scope.
- Temporary cache loss does not destroy authoritative memory records.

**Priority:** Critical

## AC-MEM-002 — Memory Retrieval

- Relevant memory can be retrieved using semantic and metadata-based retrieval.
- Retrieval respects ownership and authorization.
- Irrelevant records are not included merely because they are semantically similar.
- Retrieval results are available to the context assembly layer.

**Priority:** Critical

## AC-MEM-003 — Memory Categories

The memory system must support the conceptual categories:

1. Founder Profile.
2. Business Knowledge.
3. Recent Operations.
4. Ephemeral Context.

Acceptance conditions:

- Memory categories are distinguishable.
- Retrieval can apply appropriate category filters.
- Temporary context is not treated as stable founder or business knowledge.
- Memory category semantics remain consistent with `MEMORY_ARCHITECTURE.md`.

**Priority:** High

## AC-MEM-004 — Memory Correction

- Users can inspect supported memory records.
- Users can correct inaccurate information.
- Corrections update the authoritative record.
- Retrieval reflects the corrected information.
- Superseded records are not presented as current facts without appropriate historical context.

**Priority:** High

## AC-MEM-005 — Memory Deletion and Exclusion

- Users can request deletion of supported memory records.
- Deleted or excluded memory must not continue to appear in normal retrieval.
- Related vector-index entries must be handled consistently.
- Failed deletion or indexing operations must be observable.
- Deletion must not be represented as successful until the authoritative operation is complete.

**Priority:** Critical

## AC-MEM-006 — Memory Conflict Handling

- Conflicting information can be identified.
- The system must not silently overwrite important facts without the defined resolution process.
- Supersession and provenance are preserved where supported.
- Unresolved conflicts must not be presented as certain facts.

**Priority:** High

## AC-MEM-007 — Cross-Session Memory

A user should be able to establish information in one session and have it retrieved in a later authorized session.

Acceptance conditions:

- Memory creation or update follows the defined process.
- The later session can retrieve the information.
- Retrieved information is relevant to the current query.
- The retrieval is traceable for evaluation.

**Priority:** Critical

# 9. Daily Operational Intelligence Acceptance

## AC-DAILY-001 — Daily Cockpit

- The Daily Cockpit loads the correct operational date.
- It displays the supported daily overview.
- Tasks and commitments are retrieved from authoritative domain services.
- Missing optional data does not prevent the entire cockpit from loading.
- The displayed information respects workspace authorization.

**Priority:** Critical

## AC-DAILY-002 — Morning Briefing

- The Morning Briefing workflow retrieves authorized daily context.
- It incorporates relevant tasks and commitments.
- It uses relevant business memory.
- Email and calendar context is included when those integrations are available.
- Missing integration data is communicated appropriately.
- The generated briefing is persisted.
- Repeated workflow execution does not create unintended duplicate briefings.

**Priority:** High

## AC-DAILY-003 — Morning Briefing Schedule

- The configured 8:00 AM execution is interpreted in the user's configured timezone.
- The scheduler handles daylight-saving transitions where applicable.
- Duplicate scheduler events do not produce duplicate workflow execution.
- Failed executions are observable.
- Recovery follows the background job policy.

**Priority:** High

## AC-DAILY-004 — Meeting Preparation Trigger

- Meeting preparation is scheduled 30 minutes before the meeting.
- The trigger uses the meeting's correct timezone interpretation.
- Rescheduled or cancelled meetings are handled according to the current event state.
- Duplicate triggers do not create duplicate preparations.
- Missing context is handled without fabricating information.

**Priority:** High

## AC-DAILY-005 — EOD Review

- The EOD Review uses the correct operational date.
- It retrieves relevant daily activity.
- It produces a review based on available evidence.
- Missing data is not fabricated.
- The result is persisted.
- The scheduled execution uses the configured 5:30 PM timezone.

**Priority:** Medium

## AC-DAILY-006 — Weekly Retrospective

- The retrospective retrieves the correct weekly operational context.
- The reporting period respects the configured timezone and week-boundary rules.
- The generated retrospective is based on available records.
- It is persisted.
- The scheduled execution follows the Friday 5:00 PM configuration.

**Priority:** Medium

# 10. Email Intelligence Acceptance

## AC-EMAIL-001 — Gmail Connection

- Users can connect an authorized Gmail account.
- OAuth authorization is handled securely.
- Required permissions are requested according to the approved integration scope.
- Tokens are stored securely.
- Expired credentials are handled through the supported refresh mechanism.
- Users can identify connection failures.

**Priority:** Critical

## AC-EMAIL-002 — Email Retrieval

- Authorized email messages can be retrieved.
- Provider-specific responses are normalized.
- Email ownership and connection scope are respected.
- Pagination and provider limits are handled.
- Retrieval failures are observable.

**Priority:** Critical

## AC-EMAIL-003 — Email Classification

Emails must support the documented conceptual categories:

- Awaiting Founder Action.
- Awaiting External Action.
- Informational.

Acceptance conditions:

- Classification is based on available email context.
- The classification is not treated as an unquestionable fact.
- Uncertain classifications can be represented appropriately.
- Classification results are testable using an evaluation dataset.

**Priority:** High

## AC-EMAIL-004 — Action Item Extraction

- Potential action items can be identified from email context.
- Extracted actions retain references to their source email where supported.
- Missing information is not invented.
- Suggested tasks or commitments are not silently created without the required workflow.

**Priority:** High

## AC-EMAIL-005 — Email Drafting

- Users can request an email draft.
- Draft content is generated using relevant authorized context.
- The recipient, subject, and message content can be reviewed and edited.
- Invalid or missing information is surfaced.
- Drafting does not trigger email transmission.

**Priority:** Critical

## AC-EMAIL-006 — Draft and Send Separation

- Draft creation and email sending are separate operations.
- Creating or editing a draft does not authorize sending.
- Sending requires the defined explicit approval.
- The approved action is tied to the exact recipient and content parameters.
- Changes invalidate the previous approval.

**Priority:** Critical

# 11. Calendar and Meeting Acceptance

## AC-CAL-001 — Google Calendar Connection

- Users can connect an authorized Google Calendar account.
- OAuth permissions follow the approved scope.
- Credentials are stored securely.
- Expired credentials are handled appropriately.
- Connection failures are visible.

**Priority:** Critical

## AC-CAL-002 — Calendar Retrieval

- Authorized events can be retrieved.
- Event information is normalized.
- Event date and time are interpreted correctly.
- Timezone information is preserved.
- Cancelled and rescheduled events are handled according to their current provider state.

**Priority:** Critical

## AC-CAL-003 — Meeting Context Assembly

The meeting preparation workflow must retrieve relevant information from supported sources:

- Calendar event.
- Related email.
- Related tasks.
- Related commitments.
- Relevant business memory.

Acceptance conditions:

- Context is authorized.
- Context is relevant to the meeting.
- Source information remains distinguishable.
- Missing information is not fabricated.
- Conflicting information is not silently resolved without evidence.

**Priority:** High

## AC-CAL-004 — Meeting Briefing

- A briefing is generated for the correct meeting.
- The briefing contains useful available context.
- Important missing context is identified.
- The briefing is persisted.
- The briefing is accessible through the relevant Daily Workspace.

**Priority:** High

## AC-CAL-005 — Meeting Follow-Up

- Potential commitments and action items can be extracted from available meeting information.
- Suggested actions retain their supporting context.
- User approval is required where the operation creates or executes consequential changes.
- Existing tasks and commitments are not duplicated unintentionally.

**Priority:** Medium

# 12. AI Orchestration Acceptance

## AC-AI-001 — Workflow Execution

- AI workflows execute through the approved orchestration architecture.
- Workflow state follows documented conventions.
- Critical execution paths are observable.
- Workflow failures are surfaced.
- Workflow execution is bounded by configured limits.

**Priority:** Critical

## AC-AI-002 — Context Assembly

- Context is selected according to the current environment and task.
- Authorized memory can be retrieved.
- Daily operational context is included when relevant.
- Irrelevant information is filtered.
- Context assembly does not cross authorization boundaries.

**Priority:** Critical

## AC-AI-003 — Structured Output

- Structured model outputs are validated.
- Invalid outputs are rejected or handled through a bounded recovery process.
- Domain rules are enforced independently of model output.
- Invalid output does not directly mutate authoritative business records.

**Priority:** Critical

## AC-AI-004 — Tool Registry

- Available tools are registered centrally.
- Tool input schemas are validated.
- Tool permissions are checked.
- Tool execution is routed through authorized backend services.
- Tool results are normalized.
- Unknown or unavailable tools fail safely.

**Priority:** Critical

## AC-AI-005 — Tool Execution Safety

- Agents cannot bypass backend authorization.
- Agents cannot directly access unrestricted infrastructure.
- Consequential operations use their approved execution paths.
- Tool failures are observable.
- Duplicate side effects are prevented where applicable.

**Priority:** Critical

## AC-AI-006 — Model Provider Failure

- Provider timeouts and rate limits are handled.
- Retry behavior is bounded.
- Approved fallback routing is applied where appropriate.
- Invalid provider output does not bypass validation.
- Provider failure does not silently corrupt workflow state.

**Priority:** High

## AC-AI-007 — AI Evaluation

- Critical AI workflows have evaluation datasets.
- Evaluation covers representative successful and failure scenarios.
- Retrieval quality is measured separately from generation quality.
- Tool selection and argument quality are evaluated.
- Regression tests are performed after important prompt, model, or workflow changes.

**Priority:** High

# 13. Controlled External Action Acceptance

These criteria are release-critical for any consequential action enabled in the MVP.

## AC-ACTION-001 — Proposal Creation

- Agents may propose supported actions.
- Proposals are persisted through the backend.
- Proposal parameters are validated.
- The user can inspect the proposed action.
- A proposal is not equivalent to authorization.

**Priority:** Critical

## AC-ACTION-002 — Explicit Approval

- Consequential actions require explicit user approval.
- Approval is associated with the correct user and workspace.
- Approval references a specific action proposal.
- Approval cannot be inferred from ordinary conversation.
- Approval cannot be generated by an agent acting on its own proposal.

**Priority:** Critical

## AC-ACTION-003 — Exact Parameter Binding

- Approval is bound to the exact approved action parameters.
- Changing relevant parameters invalidates approval.
- A modified action requires new approval.
- Approval cannot be reused for an unrelated action.

**Priority:** Critical

## AC-ACTION-004 — Backend Authorization

- The backend independently validates the approval.
- The backend validates the user's authorization.
- The backend validates the current action parameters.
- The agent cannot bypass these checks.
- Frontend approval state is not treated as authoritative.

**Priority:** Critical

## AC-ACTION-005 — Email Execution

- Email sending occurs only through the approved execution service.
- The recipient and message content match the approved parameters.
- Duplicate sending is prevented where supported.
- Provider execution results are recorded.
- An unresolved result is not reported as confirmed success or failure.

**Priority:** Critical

## AC-ACTION-006 — Calendar Execution

- Calendar creation or modification occurs only through the approved execution service.
- Event parameters match the approved parameters.
- Duplicate operations are prevented where supported.
- Provider results are recorded.
- Unresolved results are explicitly represented.

**Priority:** Critical

## AC-ACTION-007 — Uncertain External Outcomes

When an external provider request times out or its response is lost:

- The system must not automatically assume the operation failed.
- The system must not automatically assume the operation succeeded.
- The action must enter an appropriate unresolved or unknown-outcome state.
- Reconciliation must be attempted using provider-supported evidence.
- Blind retries that could duplicate a side effect must be prevented.
- The user must receive an accurate status.

**Priority:** Critical

## AC-ACTION-008 — Auditability

- Consequential actions have durable audit records.
- The proposal, approval, execution attempt, and outcome are traceable.
- Audit records identify the relevant actor and operation.
- Sensitive content is protected.
- Audit records cannot be altered by ordinary agent workflows.

**Priority:** Critical

# 14. Background Job Acceptance

## AC-JOB-001 — Job Persistence

- Important scheduled jobs have persistent execution records.
- Job state can be inspected.
- Job failures are observable.
- Temporary worker state is not the only record of job execution.

**Priority:** Critical

## AC-JOB-002 — Idempotent Execution

- Repeated delivery of the same logical job does not create unintended duplicate effects.
- Job identity and idempotency rules are defined.
- Database changes use appropriate consistency boundaries.
- External side effects use provider-supported idempotency or reconciliation where available.

**Priority:** Critical

## AC-JOB-003 — Retry and Recovery

- Transient failures may be retried according to bounded policy.
- Permanent failures are not retried indefinitely.
- Failed jobs can be inspected.
- Recovery does not silently duplicate external actions.
- Job status reflects the actual execution outcome.

**Priority:** Critical

## AC-JOB-004 — Timezone-Aware Scheduling

- Scheduled jobs use the intended user's timezone.
- Date and time calculations are consistent.
- Daylight-saving behavior is handled where applicable.
- Duplicate scheduling does not produce duplicate logical work.
- Rescheduled or cancelled source events are handled appropriately.

**Priority:** High

# 15. Frontend Acceptance

## AC-UI-001 — Loading States

- Asynchronous operations provide appropriate loading feedback.
- Long-running AI workflows have visible execution states.
- Repeated user actions do not unintentionally create duplicate operations.
- Loading indicators clear when operations complete or fail.

**Priority:** High

## AC-UI-002 — Error States

- API failures are displayed in understandable language.
- Users receive actionable next steps where possible.
- Raw stack traces and internal implementation details are not displayed.
- Temporary failures are distinguishable from permanent validation errors.

**Priority:** High

## AC-UI-003 — Conversation Experience

- Messages appear in the correct conversation.
- Conversation history is displayed in the correct order.
- Daily and General Assistant interfaces remain distinguishable.
- AI response failures do not silently erase user messages.

**Priority:** High

## AC-UI-004 — Approval Interface

- Proposed actions are clearly distinguishable from completed actions.
- Users can inspect relevant action parameters.
- Approval and rejection are explicit.
- Approval status is visible.
- Unresolved external execution is not displayed as successful.

**Priority:** Critical

## AC-UI-005 — Responsive and Accessible Interaction

- Core workflows remain usable across supported screen sizes.
- Interactive controls have clear labels.
- Important status information is not conveyed through color alone.
- Keyboard interaction is supported for core controls.

**Priority:** Medium

## AC-UI-006 - Public Product Entry

- Anonymous visitors can view the public landing page at `/` without business-domain requests or an authenticated application layout.
- Product positioning preserves independent Daily Workspace and General Assistant conversations, shared authorized memory, distinct tasks/commitments, and approval-controlled consequential actions.
- Sign In links use existing `/login`; Sign Up and Get Started links use existing `/register`. Existing restored-session `/start` destinations and ADR-015 onboarding/assignment restrictions remain unchanged.
- All section links have real targets. Preview switching and responsive navigation support keyboard interaction; the mobile menu closes on section selection and Escape.
- Product examples are explicitly illustrative, not live workspace data. No fabricated customers, statistics, integrations, legal policies, or immediate-workspace-access promise appears.
- The demo area initially says "Product demo coming soon," makes no third-party video request, and has a named source location for a future published YouTube embed. A configured video requires visitor activation before loading.
- Privacy Policy and Terms of Service are working disclosures identifying unpublished placeholders, not nonexistent routes or invented legal agreements.
- Desktop, laptop, tablet, and mobile layouts retain readable content, usable CTAs, and no horizontal page overflow. Application and protected-route regression checks remain passing.

**Priority:** High

## AC-UI-007 - Public Authentication Presentation

- Existing `/login` and `/register` use the landing typography, colors and branding in an independent responsive auth layout. Application/protected routes retain their existing layout.
- Sign In includes only email and password. Registration includes only email, display name and password, preserving required fields, display-name maximum, 12-character registration minimum and 72-UTF-8-byte password bounds. Login continues to accept existing short passwords without truncation.
- Show/Hide password controls have accessible labels and keyboard operation; visibility changes do not modify entered values or password-manager autocomplete semantics.
- Submission and session restoration show accurate pending feedback. Credential controls and submit are disabled while busy; repeated submit events do not issue duplicate requests.
- Existing native validity, API errors, restoration retry and local sign-out remain available. Credentials and tokens are not exposed in logs or error presentation.
- Cross-links use existing auth routes and retain supported invitation query/state continuation. Successful authentication retains backend-resolved `/start` destinations and ADR-015 onboarding/assignment boundaries; account creation does not grant workspace access.
- Brand/back links return to `/`. Unsupported Remember me, password-reset/recovery, social authentication, new registration fields, or invented legal agreements are absent.
- Desktop/mobile layout, 44px primary touch targets, readable inputs, no horizontal overflow, public entry regressions and protected navigation are verified with controlled frontend dependencies.

**Priority:** High

# 16. Security Acceptance

## AC-SEC-001 — Authorization Enforcement

Every protected domain operation must enforce the relevant authorization rules.

## AC-SEC-002 — Sensitive Data Protection

- Secrets are not exposed to the frontend.
- Credentials are not logged.
- Sensitive information is redacted from diagnostic records.
- Access to connected accounts follows the approved authorization scope.

## AC-SEC-003 — Prompt Injection Resistance

- External email and calendar content is treated as untrusted input.
- Retrieved content cannot override system-level policies.
- Untrusted content cannot independently authorize tools.
- Consequential actions remain protected by backend approval checks.

## AC-SEC-004 — Tool Permission Boundaries

- Each tool has an explicit permission boundary.
- Tool arguments are validated.
- Tool execution uses authorized backend services.
- Unauthorized tool requests fail safely.

## AC-SEC-005 — Data Isolation

- Workspace and user isolation is tested across APIs, database queries, memory retrieval, and background jobs.
- Cross-tenant retrieval is rejected.
- Unauthorized data is not exposed through AI context.

## AC-SEC-006 — Audit Integrity

- Security-sensitive actions are recorded.
- Audit information has appropriate access restrictions.
- Ordinary agent execution cannot modify historical audit evidence.

**Priority for all security criteria:** Critical

# 17. Reliability and Performance Acceptance

## AC-REL-001 — Database Availability

- Database connection failures are handled.
- Failed transactions are rolled back appropriately.
- Recovery does not silently lose acknowledged writes.
- Health checks expose database availability appropriately.

## AC-REL-002 — Redis Degradation

- Redis is not treated as authoritative application storage.
- Cache failure does not destroy persistent business data.
- Critical functionality degrades safely when caching is unavailable.

## AC-REL-003 — External Provider Availability

- Integration failures are surfaced.
- Retry behavior is bounded.
- Provider outages do not corrupt local business records.
- Unavailable integrations do not cause fabricated context.

## AC-REL-004 — AI Provider Availability

- Provider failures are observable.
- Workflow state remains consistent.
- Fallback behavior follows model routing rules.
- Repeated failures do not create uncontrolled execution loops.

## AC-REL-005 — Performance Baselines

Performance targets must be established using representative workloads before release.

The team must measure:

- API response latency.
- Database query latency.
- Memory retrieval latency.
- AI workflow duration.
- External integration latency.
- Background job processing delay.
- Frontend loading behavior.

Exact numerical thresholds remain subject to the performance baseline and MVP deployment profile.

## AC-REL-006 — Recovery

- Critical failures have documented recovery behavior.
- Background jobs can be inspected and recovered.
- External action outcomes can be reconciled.
- Data backup and restoration procedures are validated.

# 18. Testing Acceptance

## AC-TEST-001 — Unit Tests

- Domain rules have unit tests.
- Validation logic has unit tests.
- Critical state transitions are covered.
- Important error conditions are tested.

## AC-TEST-002 — Integration Tests

- Database persistence is tested.
- Repository behavior is tested.
- External integration adapters are tested using appropriate test doubles or provider test environments.
- Authorization boundaries are tested.

## AC-TEST-003 — API Tests

- Successful requests are tested.
- Invalid requests are tested.
- Unauthorized requests are tested.
- Missing-resource behavior is tested.
- Conflict and failure responses are tested.

## AC-TEST-004 — End-to-End Tests

Critical user journeys must be tested across the frontend, backend, persistence, and relevant integrations.

## AC-TEST-005 — AI Evaluation

- Retrieval quality is evaluated.
- Output correctness is evaluated.
- Structured output validity is evaluated.
- Tool selection and execution behavior are evaluated.
- Guardrail behavior is evaluated.
- Important regressions are detected.

## AC-TEST-006 — Security Testing

- Workspace isolation is tested.
- Prompt injection scenarios are tested.
- Approval bypass scenarios are tested.
- Unauthorized tool execution is tested.
- Sensitive-data exposure is tested.

## AC-TEST-007 — Failure Testing

- Database outage.
- Redis outage.
- LLM provider timeout.
- External integration timeout.
- Background worker restart.
- Duplicate job delivery.
- Interrupted external action execution.

All critical failure scenarios must have expected recovery behavior.

# 19. MVP End-to-End Acceptance Scenarios

The following scenarios validate ActFlow as a complete product rather than a collection of isolated features.

## Scenario 1 — Daily Workspace Initialization

**Given:** An authenticated user has a configured timezone.

**When:** The user opens ActFlow for a new operational day.

**Then:**

- The correct Daily Workspace is initialized or retrieved.
- The operational date is correct.
- Duplicate initialization is prevented.
- The Daily Cockpit loads the available daily information.

## Scenario 2 — General Assistant Independence

**Given:** A user has not opened or initialized a Daily Workspace.

**When:** The user starts a General Assistant conversation.

**Then:**

- A new General Assistant conversation is created.
- Its history is persisted.
- No Daily Workspace is automatically initialized as a side effect.
- The conversation remains independent.

## Scenario 3 — Shared Memory Across Environments

**Given:** A user has authorized persistent memory.

**When:** The user discusses a relevant business fact in one environment and later asks about it in the other.

**Then:**

- The memory system can retrieve the relevant fact.
- The response uses relevant authorized context.
- Conversation histories remain separate.
- Retrieval can be inspected and evaluated.

## Scenario 4 — Task and Commitment Relationship

**Given:** A commitment has multiple associated tasks.

**When:** One associated task is completed.

**Then:**

- The task is marked complete.
- The commitment remains independently tracked.
- Other tasks remain unchanged.
- Commitment fulfillment follows its own business rules.

## Scenario 5 — Morning Briefing

**Given:** A user has a Daily Workspace and relevant operational information.

**When:** The scheduled Morning Briefing workflow executes.

**Then:**

- Relevant tasks and commitments are retrieved.
- Available email and calendar context is included.
- Relevant memory is retrieved.
- The briefing is generated and persisted.
- Failures are observable.

## Scenario 6 — Email Intelligence

**Given:** A user has connected Gmail.

**When:** ActFlow retrieves and analyzes relevant messages.

**Then:**

- Email data is normalized.
- Messages are classified into supported categories.
- Potential action items are identified.
- Supporting email context is retained.
- Unsupported claims are not invented.

## Scenario 7 — Email Draft Approval

**Given:** A user requests an email draft.

**When:** The assistant generates the draft.

**Then:**

- The draft is displayed for review.
- The user can edit it.
- No email is sent merely because the draft exists.
- Sending requires explicit approval.
- The sent message matches the approved parameters.

## Scenario 8 — Meeting Preparation

**Given:** A user has a calendar event scheduled.

**When:** The meeting preparation trigger executes.

**Then:**

- The correct meeting is identified.
- Related information is retrieved.
- The briefing is generated and persisted.
- The briefing appears in the correct Daily Workspace.
- Missing context is handled transparently.

## Scenario 9 — Controlled Calendar Action

**Given:** The assistant proposes a calendar event change.

**When:** The user approves the exact proposal.

**Then:**

- Backend authorization is checked.
- Approved parameters are validated.
- The action is executed through the calendar integration.
- The result is recorded.
- Uncertain outcomes are reconciled instead of blindly retried.

## Scenario 10 — External Provider Failure

**Given:** An external action is being executed.

**When:** The provider request times out and the result is unknown.

**Then:**

- The action is not automatically reported as successful or failed.
- The system records an unresolved outcome.
- Reconciliation is attempted.
- Duplicate side effects are avoided.
- The user receives an accurate status.

# 20. MVP Release Acceptance Gate

The MVP may be considered release-ready only when all mandatory release gates pass.

| Gate | Requirement | Severity |
|---|---|---|
| Product | MVP scope is implemented | Critical |
| Identity | Authentication works | Critical |
| Security | Workspace isolation passes | Critical |
| Data | Core persistence and consistency pass | Critical |
| Conversations | Both environments remain independent | Critical |
| Memory | Persistent authorized retrieval works | Critical |
| Operations | Core Daily Workspace workflows work | High |
| Integrations | Included Gmail and Calendar workflows work | High |
| AI | Critical workflows pass evaluation | High |
| Actions | Approval and backend authorization work | Critical |
| Reliability | Critical failure paths are handled | Critical |
| Observability | Critical workflows are traceable | High |
| Testing | Critical automated and end-to-end tests pass | Critical |
| Deployment | Production health and recovery checks pass | Critical |

A critical gate cannot be waived merely because the feature appears to work during a successful demonstration.

Any release exception must be explicitly documented, assessed for risk, and approved through the project's decision process.

# 21. Acceptance Evidence

Each accepted feature should have evidence appropriate to its risk and complexity.

Examples:

| Feature | Expected Evidence |
|---|---|
| Authentication | Authentication and authorization test results |
| Workspace isolation | Cross-workspace access tests |
| Tasks | Domain and API test results |
| Commitments | Lifecycle and relationship tests |
| Memory | Cross-session retrieval evaluation |
| Daily initialization | Timezone and idempotency tests |
| Gmail | Integration test results |
| Calendar | Timezone and event retrieval tests |
| AI workflows | Evaluation reports and execution traces |
| Tool execution | Permission and schema validation tests |
| External actions | Approval, execution, and reconciliation tests |
| Background jobs | Retry and duplicate-delivery tests |
| Deployment | Health-check and recovery verification |

Evidence should be traceable to the feature, task ID, and acceptance criterion.

# 22. Acceptance Traceability

Every implementation task should reference relevant acceptance criteria.

Examples:

| Task | Acceptance Reference |
|---|---|
| Daily initialization | AC-CONV-001 |
| General Assistant | AC-CONV-003 |
| Environment isolation | AC-CONV-004 |
| Memory retrieval | AC-MEM-002 |
| Memory correction | AC-MEM-004 |
| Task lifecycle | AC-DOMAIN-002 |
| Commitment lifecycle | AC-DOMAIN-003 |
| Task-commitment relationship | AC-DOMAIN-004 |
| Morning Briefing | AC-DAILY-002 |
| Gmail connection | AC-EMAIL-001 |
| Email drafting | AC-EMAIL-005 |
| Meeting preparation | AC-CAL-004 |
| Tool execution | AC-AI-005 |
| Action approval | AC-ACTION-002 |
| External action reconciliation | AC-ACTION-007 |

The traceability matrix should be expanded as implementation tasks are assigned and individual acceptance tests are created.

# 23. Open Acceptance Decisions

The following details must be finalized before their corresponding release gates can be objectively measured:

1. Numerical API latency targets.
2. AI workflow latency targets.
3. Memory retrieval quality thresholds.
4. AI evaluation pass thresholds.
5. Minimum test coverage expectations.
6. Supported browsers and device sizes.
7. Exact uptime and availability expectations.
8. Background job recovery-time expectations.
9. Maximum acceptable provider retry limits.
10. Exact MVP feature inclusion and exclusion.
11. Data retention and deletion requirements.
12. Accessibility conformance target.

These values must be documented rather than invented during testing.

# 24. Definition of Feature Acceptance

A feature is accepted when:

1. Its documented requirements are satisfied.
2. Its user flow works.
3. Its business rules are enforced.
4. Its data remains consistent.
5. Its authorization boundaries are respected.
6. Its failure scenarios are handled.
7. Its relevant tests pass.
8. Its observability requirements are met.
9. Its acceptance evidence is available.
10. Its documentation is updated.

# 25. Final Acceptance Principle

ActFlow is not accepted merely because its AI assistant can generate useful responses.

It must reliably preserve business context, distinguish daily operations from general conversations, manage tasks and commitments correctly, retrieve authorized memory, integrate external information, and execute consequential actions only through controlled and auditable backend workflows.

**The MVP is complete when the entire system satisfies its documented product, engineering, security, and reliability requirements—not when individual components appear functional in isolation.**

---

**Document Status:** Proposed Acceptance Specification  
**Target Release:** MVP Q1 2027  
**Next Review:** Before final MVP verification and release approval.
