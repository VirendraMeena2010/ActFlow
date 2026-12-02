# CHANGELOG.md

# ActFlow — Project Changelog

**Document Type:** Project Change History  
**Version:** 1.0  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027  
**Changelog Format:** Keep a Changelog-inspired structure

---

# 1. Purpose

This document maintains a chronological record of meaningful changes made to ActFlow.

It provides visibility into:

- New features.
- Product changes.
- Architecture changes.
- API changes.
- Database changes.
- AI workflow changes.
- Security improvements.
- Bug fixes.
- Performance improvements.
- Dependency and infrastructure changes.
- Breaking changes.
- Release milestones.

The changelog helps developers, contributors, and future maintainers understand how the product has evolved.

# 2. Changelog Principles

## 2.1 Record Meaningful Changes

Record changes that affect product behavior, architecture, APIs, data structures, integrations, or operational behavior.

Do not record every minor code edit.

## 2.2 Chronological Organization

Changes should be organized by release version or development milestone.

Newest entries should appear first.

## 2.3 Explain User and System Impact

Each entry should explain what changed and why it matters.

Avoid vague entries such as:

- Updated backend.
- Improved AI.
- Fixed some bugs.
- Changed database.

Prefer specific descriptions of the affected behavior.

## 2.4 Preserve Historical Records

Released changelog entries should not be silently rewritten.

If a historical entry is incorrect, correct it transparently through the project's documentation process.

## 2.5 Link Related Decisions

Architecture and product changes should reference their relevant decision IDs from `DECISIONS.md`.

# 3. Change Categories

Use the following categories.

| Category | Meaning |
|---|---|
| Added | New feature or capability |
| Changed | Modification to existing behavior |
| Deprecated | Feature scheduled for removal |
| Removed | Feature or capability removed |
| Fixed | Bug or incorrect behavior corrected |
| Security | Security-related change |
| Performance | Performance or resource optimization |
| Infrastructure | Deployment, infrastructure, or operational change |
| AI | Model, prompt, memory, agent, or evaluation change |
| Database | Schema, migration, or persistence change |
| Documentation | Documentation-only change |

# 4. Versioning Strategy

ActFlow should use semantic versioning once it begins publishing stable releases.

Version format:

**MAJOR.MINOR.PATCH**

- MAJOR: Incompatible API or major architectural changes.
- MINOR: Backward-compatible feature additions.
- PATCH: Backward-compatible fixes and improvements.

During early development, internal milestones may use milestone identifiers such as:

- `0.1.0` — Project foundation.
- `0.2.0` — Core business domain.
- `0.3.0` — Conversation environments.
- `0.4.0` — Memory foundation.
- `0.5.0` — Daily operational workflows.
- `0.6.0` — Email intelligence.
- `0.7.0` — Calendar and meeting intelligence.
- `0.8.0` — AI orchestration and controlled actions.
- `0.9.0` — Reliability and MVP validation.
- `1.0.0` — First stable release, if release criteria are satisfied.

These are proposed milestones, not commitments to release on specific dates.

# 5. Entry Format

Each release or milestone should use the following structure:

## [Version] — YYYY-MM-DD

### Added
- New features or capabilities.

### Changed
- Modified behavior or architecture.

### Fixed
- Corrected issues.

### Security
- Security-related improvements.

### Performance
- Performance improvements.

### Infrastructure
- Deployment and operational changes.

### Documentation
- Documentation changes.

### Breaking Changes
- Incompatible changes and migration requirements.

### Related Decisions
- Relevant decision IDs.

### Related Tasks
- Relevant task IDs.

Only include categories that contain meaningful changes.

# 6. Development History

The following sections establish the changelog structure and intended development milestones.

They are planning placeholders, not claims that these releases have already shipped.

## [Unreleased] — Langfuse Generation Content Capture

### Fixed

- Langfuse generations now receive bounded prompt and completion content from both non-streaming and streaming LLM calls when `LANGFUSE_CAPTURE_CONTENT=true`. Content capture remains explicitly opt-in and defaults to disabled; token, cost, and latency telemetry is unchanged.

### Documentation

- Documented the Langfuse content-capture opt-in and its privacy implications in the observability standards and backend environment example.

## [Unreleased] — 2026-11-25 — CI Baseline, Action Integrity and Deployment Pinning

### Fixed

- The circuit breaker accepts `recovery_seconds=0` as the documented "probe on the next request" cooldown (negative and non-finite values are still rejected), so half-open probe semantics are exercised without sleeping and a zero cooldown is distinguishable from a misconfiguration.
- The LLM gateway no longer writes two usage records for one attempt when the request deadline expires during retry backoff; a deadline record is added only for an attempt that never recorded its own failure. Lost failure/cancellation accounting now logs a context-specific message rather than a generic one.
- Action proposal constraints `ck_action_proposals_approval` and `ck_action_proposals_executing` rejected the documented lifecycle: approving a proposal, and moving it to `executing`, `completed`, `failed` or `uncertain`, violated the database check. Both are corrected in the model and in migration `f7b1c2d3e4a5` (which had never been executed).
- Calendar event updates omit `timeZone` when the caller did not supply one instead of sending an explicit `null`, which Google rejects for partial updates.
- The Gmail/Calendar tool input schemas advertised a `send` property that the validated parameter models forbid; the property is removed so the advertised contract matches execution.
- Langfuse telemetry is flushed on application shutdown; buffered traces were previously dropped when the process exited.

### Security

- A unique index on `action_executions.idempotency_key` makes the derived (proposal, approval-binding) key a durable idempotency guard instead of an application-only convention.
- Legacy `TEXT` parameter columns are converted to `JSONB` through a temporary exception-safe helper, so an unparseable legacy value becomes `{}`/NULL rather than aborting the upgrade.

### Infrastructure

- Compose services now pin `${ACTFLOW_BACKEND_IMAGE}` / `${ACTFLOW_FRONTEND_IMAGE}`. Previously the deploy workflow changed an unused variable, `pull` had no image to fetch and the host would have built locally instead of running the published image.
- New one-shot `migrate` service (`alembic upgrade head`), executed by the deploy workflow before the application is rolled, so a deployment never runs code against an unmigrated schema.
- A rollback (`workflow_dispatch` with `image_tag`) no longer rebuilds and re-pushes that tag; a tag remains an immutable reference to one published image for staging, production and rollback.
- Deploy jobs verify SSH host keys when `DEPLOY_KNOWN_HOSTS` is provided instead of always trusting a scan.
- Removed five unreferenced Ubuntu `.deb` packages and stale bytecode from the working tree; `.gitignore` already excludes bytecode.

### Tests

- Backend: `pytest tests` → 1219 passed, 198 skipped, 0 failed; `ruff check .` and `mypy app` clean.
- Frontend: 339 tests passed, `npm run build` succeeded, `npm run lint` 0 errors (27 pre-existing warnings).
- New `tests/test_action_state_constraints.py` exercises the real proposal check constraints for every lifecycle and incoherent state.
- The migration chain renders offline in both directions (`alembic upgrade head --sql`, `alembic downgrade f7b1c2d3e4a5:base --sql`). It was **not** executed against PostgreSQL and the constraints were **not** verified on a live database.

### Documentation

- `IMPLEMENTATION_STATUS.md` records the resolved test baseline, review findings and remaining blockers.

### Related Decisions

- ADR-016 (Google write scopes gated behind `GOOGLE_WRITE_SCOPES_ENABLED`). No architectural decision changed in this entry.

## 2026-11-10 - Premium Public Authentication Pages

### Changed

- Existing Sign In and Sign Up screens use a shared ink/sage public layout, landing style tokens and the existing ActFlow favicon/branding. Split-screen desktop presentation becomes a compact single-column form on mobile.
- Added accessible password visibility, labeled/autocomplete-aware fields, explicit restoration/submission feedback, disabled credentials and a UI-level duplicate-submit guard.
- Auth route paths remain `/login` and `/register`; only layout grouping changes. Back-to-product and cross-auth navigation retain the existing safe invitation continuation and role-aware `/start` handoff.
- Retained registration's email/display-name/password fields and exact password/display-name bounds, legacy short-password login, existing provider errors, restoration retry and local sign-out. No unsupported Remember me, recovery, social-auth or role-selection functionality is added.
- Added frontend/browser regression cases and updated auth-copy selectors in existing browser suites without changing their domain assertions or executing live backend workflows.

### Boundaries and Verification

- Authentication providers, API clients, backend, database schemas, onboarding and domain rules are unchanged. No environment files, new dependencies or Git mutations are involved.
- Final `npm run build` and `npx tsc --project tsconfig.test.json --noEmit` passed. Full lint exited successfully with existing warnings confined to unrelated files; targeted changed-file lint is warning-free.
- `npm run test -- --maxWorkers=4` passed all 343 tests across 27 files. An initial concurrent unbounded run reported one asynchronous UI-wait failure in untouched General Assistant work tests; its seven isolated cases and subsequent bounded full runs passed without changing unrelated code or assertions.
- Thirty intercepted-API Chromium cases passed: 19 auth cases plus existing landing, Memory and Work regressions. Auth checks cover six viewport widths (1440, 1280, 1024, 768, 390 and 320px), real client payloads/state handling, errors, disabled/single-flight submission, role-aware destinations, invitation continuity, restoration retry, local sign-out, keyboard access, 44px touch targets and no horizontal overflow.
- Desktop/mobile screenshots were visually inspected. Environment-file loading was disabled; screenshots/traces are in the approved temporary directory. Live-API suites received selector updates only and were not executed; live backend/provider and non-Chromium verification remain outside scope.
- Related references: ACT-00-03-008, AC-UI-007, existing ADR-015; no authentication or authorization decision changed.

## 2026-11-10 - Public ActFlow Product Landing Page

### Added

- Public product landing page with dedicated responsive navigation, context-aware Daily/General illustrative previews, six capability narratives, a five-step workflow, closing CTA, and explicit legal placeholders.
- Dedicated product demo presentation with an empty `PRODUCT_DEMO_YOUTUBE_EMBED_URL` source location. No invented video URL or third-party player loads; a future configured embed loads only after visitor activation.
- Isolated public-route layout, scoped landing styles, ActFlow brand mark/favicon, page description, and frontend/browser regression cases.

### Preserved Boundaries

- Existing `/login`, `/register`, `/start`, organization onboarding, invitation continuation, Admin/Employee routes, and authentication logic remain authoritative. No automatic workspace-access promise, backend change, provider write, dependency addition, or Git mutation.
- Product visuals are illustrative and do not claim live deployment, enabled external execution, or completion of deferred product workflows.

### Verification

- `npm run test`: 321 passed across 27 files. `npm run build` and `npx tsc --project tsconfig.test.json --noEmit` passed.
- `npm run lint` exited successfully; existing warnings remain in unrelated files, with none in the changed frontend files.
- Eleven Chromium cases passed for the landing, existing Memory controls, and existing Work controls using intercepted API traffic. Landing checks cover 1440, 1280, 1024, 768, 390 and 320px widths, real section/auth navigation, preview switching, keyboard skip/Escape behavior, mobile primary touch-target sizes and no horizontal overflow or domain/video requests.
- Desktop/mobile screenshots were visually reviewed. Environment-file loading was disabled for Vite/Vitest, and browser artifacts are confined to the approved temporary directory. No live backend/provider or non-Chromium browser claim is made.

### Related References

- ACT-00-03-007, AC-UI-006, existing ADR-015. No authentication or authorization decision changed.

## 2026-11-07 - Controlled Memory and Safe Verification

### Manual Work Management

- Separate task/commitment models, canonical lifecycles, responsibility/priority/aware date controls, explicit same-workspace task links, version-bound updates and archival. Task completion never fulfills commitments, and fulfillment never completes tasks.
- Protected `/work` UI and reviewed own-message task/commitment actions; no inferred deadlines, titles or promises. Due/scheduled dates remain independent, including overdue catch-up plans.
- Migration `a7b9d3e5f1c2`, composite scope/relationship constraints, terminal timestamp checks, row-locked concurrent operations and content-free audit metadata.

### Verification Evidence

- Final combined backend: 393 passed on uniquely owned schemas in a fresh loopback PostgreSQL 18 cluster, with exact server/system-identifier binding, migration/preservation, tenant/role, lifecycle, race and rollback cases. The targeted memory suite has 47 passing cases, including transitive stale-history regressions.
- Combined frontend: 140 passed; TypeScript/Vite build passed. Six actual API/PostgreSQL browser journeys passed, covering memory/work desktop/mobile and original membership/auth/invitation ownership flows. Four intercepted-API memory/work browser cases passed separately.
- Full backend Ruff passed after formatting/import-only cleanup; Mypy passed for application and CI helpers (68 source files). Frontend lint retains two existing General Assistant effect warnings; tests show one Starlette/httpx deprecation warning.
- No production database, live model/provider/OAuth, paid service, git staging/commit/push or history rewrite was involved. Platform remains development-stage, not production-certified.

### CI and Review Reliability

- CI now enables explicit owned-schema database testing, binds the exact fresh PostgreSQL 16 service address/system identifier via read-only container verification, and makes Ruff/Mypy blocking. Public migrations and database-name-only safety checks were removed.
- The bounded cross-platform E2E supervisor passed locally: six real API/PostgreSQL cases and four separately intercepted browser cases, with owned backend/Vite child cleanup. Docker-backed hosted CI remains unexecuted because no git push/remote run was authorized.
- Independent review found and fixed transitive memory dependencies: follow-up replies inherit retained shared-memory IDs/versions even with zero fresh retrieval, preventing removed/outdated facts from re-entering model context through repeated answers. Stored conversations remain unchanged.

### Added

- Reviewed memory creation/conversation-source capture; explicit private/workspace/organization sharing; provenance/version inspection, correction, supersession, exclusion/restoration and hard deletion.
- Bounded PostgreSQL lexical retrieval and shared context in the existing conversation workflow. Private facts never enter shared replies; prompts treat retrieved facts as untrusted data.
- Deterministic retrieval/context, tenant/API/concurrency/rollback and frontend/desktop/mobile regressions.

### Database and Security

- Migration `f6a8c2d4e9b1`: constrained memory/version records, duplicate/topic indexes and generated GIN-backed lexical retrieval; no embedding provider or vector database.
- Transactional deletion of selected records/versions/search state, content-free audits and stale grounded-history filtering without transcript rewriting.
- Replaced destructive hard-coded database resets with explicit opt-in, owned schemas, verified server/database/schema/role, ownership-checked cleanup and blocked default test engines. Added supplied-connection Alembic and a controlled E2E runner with model calls disabled.

### Decisions and Limits

- ADR-013 records current memory/privacy/lexical scope. ADR-014 records manual work states/cardinality and independent planning dates.
- Semantic retrieval, automatic capture, unkeyed conflicts, automatic retention/purge and owner-only private-memory assistance remain unfinished. Automated/mocked evidence is not live-provider or production certification.

## [Unreleased]

### Added
- Workspace-scoped conversation and message persistence (`conversations`, `messages`) with Alembic migration `e4c7b1d5f6a8`.
- Conversation APIs: create, list, retrieve, message history, and message submission that generates an assistant reply through the existing LLM gateway.
- Assistant frontend: conversation list, create, history, send message, and loading/empty/error states for the selected workspace.

### Changed
- Reserved for changes to existing behavior.

### Fixed
- Reserved for verified bug fixes.

### Security
- Reserved for security improvements.
- Hardened organization member management (API + service layer): tenant-isolated role changes, member removal, owner-only ownership transfer, and invitation lifecycle (create/list/cancel/accept foundation) with validation of active membership, duplicate invitations, expiry, and authorization boundaries. Invitation emails are not sent in this environment; raw invitation tokens are returned only on creation in controlled contexts and are never stored in plaintext (SHA-256 token hash stored). Sensitive member/invitation/organization changes emit `audit_events` records.
- Backend invitation delivery remains an external dependency if email sending is required; no insecure delivery mechanism was implemented.

### Performance
- Reserved for performance improvements.

### Infrastructure
- Added separate `backend/` and `frontend/` applications for Phase 0 development.
- Added `uv` workspace dependency management, FastAPI health endpoint, Alembic migration scaffolding,
  and React/Vite TypeScript frontend scaffolding.
- Continued frontend organization/workspace milestone: added shared API client error handling,
  organization/workspace state provider with persisted active selection, organization/member/workspace
  management UI (create/list/select/switch/update and add-member by user ID where supported by backend),
  and dedicated frontend unit/component tests. Real browser-to-backend integration was smoke-tested
  against a local test database; this does not constitute full production readiness. Backend member
  removal/role-change/invitation flows remain out of scope of the current backend API.
- Added member-management foundation: `audit_events` and `organization_invitations` migration (`c1a4f9b2d3e4`), backend service/routes/schemas/models, permission-aware frontend member/invitation UI, and Playwright E2E config/specs (`frontend/e2e`, `frontend/playwright.config.ts`, scripts). E2E tests require controlled servers against the test DB and Playwright Chromium installed; see `frontend/e2e/README.md`. Automated E2E execution was **not** completed in this session (servers/browsers not run as a committed CI step here).


### Documentation
- Added local development commands and environment-file guidance to the repository README.

---

## [Unreleased] — AI Infrastructure Migration to Established Frameworks

### Added
- LiteLLM-backed LLM gateway (`app/llm/litellm_gateway.py`) replacing custom provider abstraction, routing, fallback, retry, timeout, rate limiting, and token/cost tracking. Preserves existing `LLMRequest`/`LLMResponse` contract.
- LangChain integration (`app/llm/langchain_integration.py`): `ActFlowChatModel` (LangChain-compatible chat model backed by LiteLLM) and `ExtractionChain` (structured output extraction with Pydantic parsing).
- LangGraph workflows (`app/llm/langgraph_workflows.py`): stateful extraction workflow graph with `MemorySaver` checkpointing, fail-closed guardrail decisions, resume/recovery support, and duplicate execution protection.
- Guardrails AI integration (`app/guardrails/guardrails_ai_integration.py`): wraps Guardrails AI `Validator` classes for content safety and structured output enforcement, chained after ActFlow's custom validators in a fail-closed manner. Custom `PromptInjectionValidator` and `OutputStructureValidator` registered with Guardrails AI.
- Langfuse observability (`app/observability/langfuse.py`): tracing for LLM calls, guardrail decisions, and workflow steps; no-op when credentials are not configured.
- Ragas evaluation (`app/evaluation/ragas.py`): faithfulness, answer relevancy, context precision, and recall metrics; lazy import with graceful degradation; `langchain_community.chat_models.vertexai` compatibility shim for Ragas 0.4.3.
- Backend unit, service, and API tests for all new framework integrations (33 new tests).
- Security and observability verification tests (`tests/security/test_security_observability.py`): tenant isolation, fail-closed guardrails, sensitive-data redaction, Langfuse trace correlation.
- Controlled LiteLLM provider integration tests (`tests/llm/test_litellm_provider_integration.py`): successful completion, structured output, timeout, rate limiting, provider errors, token/cost reporting.

### Changed
- `app/llm/factory.py` now builds a `LiteLLMGateway` via `get_llm_gateway()`. Legacy `LLMGateway`, `MockProvider`, `OpenAICompatibleProvider`, and `Router` remain importable for tests.
- `app/guardrails/service.py` accepts an optional `GuardrailsAIGuard` and chains Guardrails AI validation after custom validators (fail-closed).
- `app/services/extraction.py` accepts an optional `GuardrailsService` and uses it for input/output guardrails.
- `app/llm/langgraph_workflows.py` added `MemorySaver` checkpointer, `run()` with automatic `thread_id` generation, and `resume()`/`aget_checkpoint()` for workflow recovery.
- `app/services/daily.py` `_transaction()` now also catches `WorkError` and converts to `DailyError` with `daily_workspace_unavailable` code, fixing daily cockpit database failure handling.
- `pyproject.toml` dependencies: added `litellm`, `langchain`, `langchain-community`, `langchain-google-vertexai`, `langgraph`, `langfuse`, `guardrails-ai`, `ragas`, `tenacity`.

### Fixed
- Daily cockpit `cockpit` operation returning `work_unavailable` instead of `daily_workspace_unavailable` on work service database failures.
- Ragas 0.4.3 import failure caused by `langchain_community.chat_models.vertexai` removal in langchain-community 0.4.x; resolved with compatibility shim.
- Guardrails AI `Guard` class incompatibility with raw string validation; switched to direct `Validator._validate()` invocation for input validation and `Guard.for_pydantic()` for structured output.

### Documentation
- `docs/AI_engineering/AGENT_WORKFLOWS.md`: §23 framework migration status.
- `docs/AI_engineering/GUARDRAILS.md`: Guardrails AI integration noted in implementation status.
- `docs/AI_engineering/GUARDRAILS.md`: status changed from "Proposed Architecture Specification" to "Implemented (MVP guardrails layer)".

---

## [0.1.0] — Project Foundation


<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Initial ActFlow repository structure.
- Project documentation organization.
- Product and engineering specification baseline.
- Initial development conventions.
- Initial architecture direction.
- Initial decision register.

### Expected Scope
- Backend application foundation.
- Frontend application foundation.
- Configuration management.
- Environment separation.
- Database connection.
- Initial deployment pipeline.

### Related Documentation
- `PRD.md`
- `ARCHITECTURE.md`
- `SYSTEM_DESIGN.md`
- `TECH_STACK.md`
- `CODING_STANDARDS.md`

---

## [0.2.0] — Core Business Domain

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- User and workspace domain.
- Task management.
- Commitment management.
- Task-commitment relationships.
- Core conversation persistence.
- Business context foundation.

### Expected Scope
- Domain validation.
- Database migrations.
- Repository and service boundaries.
- Initial API contracts.
- Authorization enforcement.

### Related Documentation
- `DATABASE_SCHEMA.md`
- `API_SPECIFICATION.md`
- `FEATURE_SPECIFICATIONS.md`

---

## [0.3.0] — Independent Conversation Environments

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Daily Workspace.
- General Assistant.
- Date-bound Daily Workspace lifecycle.
- Independent conversation histories.
- User-created daily conversations.
- Environment-aware context routing.

### Changed
- Conversation handling becomes environment-aware.
- Daily and General Assistant lifecycles are separated.

### Expected Scope
- Timezone-aware date calculation.
- Idempotent Daily Workspace initialization.
- Independent conversation retrieval.
- Shared workspace context access.

### Related Decisions
- `ADR-006`
- `ADR-007`

---

## [0.4.0] — Persistent Memory Foundation

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Founder Profile memory category.
- Business Knowledge memory category.
- Recent Operations memory category.
- Ephemeral Context memory category.
- Persistent memory records.
- Semantic retrieval.
- Memory provenance and lifecycle support.
- User memory inspection and correction capabilities.

### Changed
- AI context assembly incorporates relevant authorized memory.

### Expected Scope
- PostgreSQL memory persistence.
- pgvector integration.
- Retrieval evaluation.
- Memory conflict handling.
- Supersession and exclusion behavior.

### Related Decisions
- `ADR-002`
- `ADR-003`
- `ADR-007`

---

## [0.5.0] — Daily Operational Intelligence

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Daily Cockpit.
- Morning Briefing workflow.
- Meeting Preparation scheduling foundation.
- EOD Review workflow.
- Weekly Retrospective workflow.
- Background execution records.
- Daily operational context assembly.

### Changed
- Daily Workspace becomes the primary operational view for date-specific work.

### Expected Scope
- Timezone-aware scheduling.
- Job idempotency.
- Retry and recovery.
- Workflow persistence.
- Daily task and commitment aggregation.

### Related Documentation
- `AGENT_WORKFLOWS.md`
- `MEMORY_ARCHITECTURE.md`
- `OBSERVABILITY.md`

---

## [0.6.0] — Email Intelligence

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Gmail integration.
- Email retrieval.
- Email categorization.
- Action item extraction.
- Context-aware email drafting.
- Email source references.

### Changed
- Daily operational context incorporates authorized email information.

### Expected Scope
- Secure OAuth handling.
- Token lifecycle management.
- Email normalization.
- Classification evaluation.
- Draft persistence.
- Separation of drafting and sending.

### Related Decisions
- `ADR-009`
- `ADR-011`

---

## [0.7.0] — Calendar and Meeting Intelligence

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Google Calendar integration.
- Calendar event retrieval.
- Meeting context assembly.
- Meeting preparation briefing.
- Meeting-related action extraction.
- Meeting scheduling triggers.

### Changed
- Daily Workspace incorporates calendar-driven operational context.

### Expected Scope
- Timezone-aware event handling.
- Meeting preparation 30 minutes before scheduled meetings.
- Related email retrieval.
- Task and commitment association.
- Meeting briefing persistence.

---

## [0.8.0] — AI Orchestration and Controlled Actions

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- LangGraph workflow implementation.
- Central tool registry.
- Model routing abstraction.
- AI workflow observability.
- Evaluation infrastructure.
- Guardrail enforcement.
- Action proposal lifecycle.
- Explicit approval workflow.
- Controlled external action execution.
- Action audit records.

### Changed
- AI workflows use registered backend capabilities.
- Consequential actions follow backend authorization and approval.

### Expected Scope
- Validated workflow state.
- Structured output validation.
- Tool permission checks.
- Exact approval parameter binding.
- External execution verification.
- Uncertain-outcome reconciliation.

### Related Decisions
- `ADR-005`
- `ADR-009`
- `ADR-010`

---

## [0.9.0] — Reliability and MVP Validation

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Production-oriented observability.
- Critical workflow regression tests.
- Security validation.
- Background job recovery verification.
- Performance baselines.
- Backup and recovery validation.
- MVP end-to-end test coverage.

### Changed
- Critical workflows are evaluated against formal acceptance criteria.
- Deployment and operational procedures are validated.

### Expected Scope
- Error monitoring.
- Structured logging.
- Distributed tracing where selected.
- AI evaluation regression.
- Integration failure handling.
- Release readiness review.

---

## [Unreleased] — AI Task and Commitment Extraction, AI Guardrails

### Added
- `WorkExtractionSuggestion` model and `c3d4e5f6a7b8` migration: persisted, reviewable extraction suggestions scoped to organization/workspace/conversation/source message.
- `ExtractionService`: LLM-gateway-backed extraction of tasks and commitments from conversations, structured output validation, duplicate suppression against pending suggestions and existing work records, timezone-aware dates, tenant isolation, and audit events.
- `POST /api/v1/extractions`, `GET /api/v1/extractions`, `PATCH /api/v1/extractions/{id}/approve|reject|dismiss` API routes with version-checked concurrency and approval-bound record creation via existing task/commitment services.
- Workspace request timezone validation (`WorkspaceCreateRequest`/`WorkspaceUpdateRequest` require a valid IANA timezone).
- General Assistant "Extract suggestions" action and `ExtractionReview` review/approve/reject/dismiss UI.
- Backend and frontend tests (15 backend, 17 frontend).
- Centralized guardrails layer (`app/guardrails`): versioned policy registry (`Policy`, `PolicyRule`, `PolicyRegistry`), input validation (size, prompt injection, cross-tenant reference), output validation (structured schema, required fields, types), action authorization (workspace boundary, allowlist, approval requirements), fail-closed decisions, and structured observability events.
- `GuardrailsService` with `evaluate_input`/`evaluate_output`/`evaluate_action` and `require_allow` fail-closed helper.
- `POST /api/v1/guardrails/evaluate/{input|output|action}` and `GET /api/v1/guardrails/policies` routes.
- Guardrail input validation integrated into the extraction workflow before the LLM call and output validation on model responses.
- Backend unit, service, and API tests (23 unit, 6 API) plus an extraction-to-guardrail integration test.

## [Unreleased] — Admin/Employee Authentication and Admin Portal

### Added
- `must_change_password` field on `users` and `position` field on `organization_memberships`; migration `e5f6a7b8c9d0` (file only, not executed).
- `POST /auth/change-password` route and `change_password` service: verify current password, hash new password, clear mandatory state, bump token_version.
- `POST /organizations/{organization_id}/employees` route and `create_employee` service: Admin creates employee with full name, position, email, temporary password, workspace assignment; global email uniqueness; bcrypt hash; `must_change_password=true`.
- `TokenResponse` includes `must_change_password` flag.
- `MembershipResponse` includes `position` field.
- Frontend: `PasswordChangePage`, `EmployeeCreateForm`, section-based Admin Portal (Overview, Workspaces, Employees, Organization, Memory, Settings) with persistent sidebar and direct URL navigation; `/change-password` route; `/admin/overview`, `/admin/workspaces`, `/admin/employees`, `/admin/organization`, `/admin/settings` routes.
- Frontend types: `must_change_password` on `AuthUser`, `position` on `Membership`, `Employee`, `EmployeeCreateInput`, `ChangePasswordInput` types.
- 339 frontend unit tests pass (27 files), TypeScript clean.

### Changed
- Register page is Admin-only registration; "Get Started" leads to Admin registration; "Create Admin account" link text.
- Login redirects to `/change-password` when `must_change_password` is true.
- OnboardingPage restricted to Admin identities; invitation acceptance removed from employee-facing journey; `/invitations/accept` route removed.
- Admin Portal refactored from single Overview page to section-based layout with sidebar navigation.
- `TASKS.md`, `ACCEPTANCE_CRITERIA.md` updated for employee auth, mandatory password change, and Admin Portal.

### Security
- Employee accounts cannot sign up, register an organization, accept invitations, join another organization, or switch workspaces; all restrictions enforced at the backend.
- Admin cannot be an employee; no Admin employee workspace membership; exactly one active Admin per organization enforced by database triggers and unique constraints.
- Temporary passwords are hashed with bcrypt; never stored or returned in plaintext.
- Password change verifies current password, validates bounds (1-72 UTF-8 bytes, non-blank), bumps `token_version` to invalidate prior sessions.
- Admin-created employees must change their password at first login before accessing protected functionality.

### Changed
- `TASKS.md`, `ACCEPTANCE_CRITERIA.md` (AC-DOMAIN-007, AC-DOMAIN-008), `AGENT_WORKFLOWS.md` (§10.5), `API_SPECIFICATION.md` (§13.5) updated for extraction and guardrails.

### Security
- Model output treated as untrusted and validated before persistence.
- Extraction and approval enforce workspace membership, organization isolation, and active-user authorization.
- Approval is bound to the exact suggestion and version; stale or already-decided suggestions are rejected.
- Guardrail decisions fail closed: unknown/disabled policies and validation failures reject rather than bypass.
- Guardrail logs record only metadata and content hashes—never secrets, credentials, or full conversation content.

### Infrastructure
- Backend Dockerfile (multi-stage, non-root user, health check, production-appropriate dependencies).
- Frontend Dockerfile (multi-stage: Node build + nginx serve, non-root user, security headers, health check).
- `docker-compose.yml` for local infrastructure (PostgreSQL 16, Redis 7, backend, frontend with health checks and dependency ordering).
- `.dockerignore` files for backend, frontend, and root.
- Centralized Redis connection management (`app/infrastructure/redis.py`): connection pooling, timeouts, reconnection, key namespacing, TTL-based expiration, distributed locks, health checks.
- Production PostgreSQL connection pooling (`app/db/session.py`): pool sizing, overflow, recycling, pre-ping, NullPool for testing.
- Health checks: `/api/v1/health/live` (process only) and `/api/v1/health/ready` (database + Redis connectivity, graceful degradation).
- Application lifespan management (`app/lifespan.py`): Redis initialization, database cleanup on shutdown.
- Background job infrastructure with ARQ (`app/background/`): worker settings, job functions (extraction, notifications, external sync), retry with exponential backoff, idempotency, job status tracking, graceful shutdown.
- CI/CD: Docker build verification job added to `.github/workflows/ci.yml`.

---

## [1.0.0] — ActFlow MVP

<text color="secondary" size="sm">Planned milestone — target Q1 2027</text>

### Expected Scope

- Independent Daily Workspace and General Assistant.
- Persistent business memory.
- Daily operational intelligence.
- Task and commitment management.
- Gmail intelligence.
- Google Calendar and meeting intelligence.
- AI workflow orchestration.
- Controlled external actions within the approved MVP scope.
- User-controlled memory.
- Security and authorization enforcement.
- Operational observability.
- Validated production deployment.

### Release Conditions

The release must satisfy the mandatory gates in `ACCEPTANCE_CRITERIA.md`.

No planned milestone should be represented as a released version until the implementation has been completed and verified.

# 7. Breaking Change Documentation

Any breaking change must include:

- Affected feature or API.
- Reason for the change.
- Previous behavior.
- New behavior.
- Affected clients or integrations.
- Database migration requirements.
- Compatibility considerations.
- Required user or operator action.

Breaking changes must be communicated before deployment where they affect existing users or integrations.

# 8. Database and Migration Changelog

Database changes should be recorded when they materially affect:

- Table structure.
- Column definitions.
- Constraints.
- Relationships.
- Indexes.
- Memory records.
- Conversation persistence.
- External action records.
- Background job state.

Each significant database entry should reference the corresponding migration identifier and describe:

- Schema change.
- Data migration requirement.
- Compatibility impact.
- Rollback considerations.

Migration files remain the authoritative executable history of database schema changes.

# 9. AI and Model Change Documentation

Changes to AI behavior must be recorded when they affect:

- Model provider.
- Model selection.
- Model routing.
- System prompts.
- Agent responsibilities.
- Workflow structure.
- Memory retrieval.
- Tool definitions.
- Guardrails.
- Evaluation datasets.
- Evaluation metrics.

For significant AI changes, record:

- Previous configuration.
- New configuration.
- Reason for the change.
- Expected behavioral impact.
- Evaluation evidence.
- Regression findings.
- Related decision IDs.

Model or prompt changes must not be considered successful solely because generated responses appear better in a small number of manual examples.

# 10. Security Change Documentation

Security-related changes must be recorded with sufficient detail to establish what protection changed.

Examples:

- Authorization improvements.
- Workspace isolation fixes.
- OAuth token protection.
- Approval validation.
- Prompt injection defenses.
- Tool permission changes.
- Audit logging.
- Sensitive data redaction.
- Dependency security updates.

Avoid publishing secrets, exploitable implementation details, or sensitive vulnerability information in the public changelog.

# 11. Changelog Maintenance Workflow

Whenever a meaningful change is completed:

1. Identify the affected feature or system component.
2. Determine the appropriate change category.
3. Write a concise description of the change.
4. Explain user-visible or operational impact.
5. Reference relevant task IDs.
6. Reference relevant decision IDs when applicable.
7. Add migration or breaking-change information if required.
8. Place unreleased changes under `[Unreleased]`.
9. Move verified changes into the appropriate release entry when releasing.
10. Confirm that the entry accurately describes the shipped behavior.

# 12. Changelog Quality Rules

A valid changelog entry must:

- Describe an actual change or clearly identify itself as planned.
- Avoid claiming unfinished features are complete.
- Avoid vague descriptions.
- Identify important compatibility effects.
- Reference related migrations where applicable.
- Reference relevant architecture decisions where applicable.
- Avoid exposing sensitive implementation details.
- Remain understandable without reading commit history.

# 13. Relationship with Other Documents

| Document | Relationship |
|---|---|
| `PRD.md` | Records implementation changes to product requirements |
| `MVP_SCOPE.md` | Records changes to MVP inclusion and exclusion |
| `ARCHITECTURE.md` | Records architectural evolution |
| `DATABASE_SCHEMA.md` | Records significant data-model changes |
| `API_SPECIFICATION.md` | Records API behavior changes |
| `MEMORY_ARCHITECTURE.md` | Records memory-system changes |
| `GUARDRAILS.md` | Records safety and authorization changes |
| `EVALUATION.md` | Records AI evaluation changes |
| `OBSERVABILITY.md` | Records monitoring and tracing changes |
| `DECISIONS.md` | Records why important changes were selected |
| `TASKS.md` | Tracks implementation work |
| `ACCEPTANCE_CRITERIA.md` | Defines how changes are verified |

---

# 14. Final Maintenance Rule

The changelog must describe what ActFlow actually becomes over time.

Planned milestones are useful for development planning, but they must never be confused with completed implementation or released functionality.

**Every meaningful release should have a traceable relationship between its implementation tasks, architectural decisions, acceptance evidence, and changelog entry.**

**Document Status:** Initial Changelog Structure  
**Release Status:** No release is declared by this document.
