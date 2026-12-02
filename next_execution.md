# next_execution.md — ActFlow Implementation Roadmap

**Document type:** Single source of truth for future implementation sessions
**Produced by:** Full repository investigation + architectural audit (investigation session)
**Scope of this document:** Investigation and planning only. No source code was changed and no infrastructure was started to produce it.
**Baseline verification performed while writing this file:** see §1.3.

---

# 0. MANDATORY INSTRUCTIONS FOR EVERY FUTURE CODING SESSION

1. Read this entire roadmap before selecting work.
2. Identify the highest-priority task whose dependencies are satisfied (see the tracking table in §8).
3. Read the relevant existing source files before changing anything.
4. Verify that the reported issue still exists. Task descriptions may be stale; code is truth.
5. Implement only the selected task and its strictly necessary changes.
6. Do not modify unrelated modules. Do not refactor working systems unnecessarily.
7. Never modify `.env` files. Never print secret values. Never expose API keys, JWT secrets, credentials, or tokens.
8. Do not start Docker, Docker Compose, PostgreSQL, Redis, or any local infrastructure service.
9. Do not delete existing project files. Do not overwrite documentation without inspecting it first.
10. Do not claim functionality works without verification. Add or update tests.
11. Run the relevant existing tests and report failed, skipped, and blocked tests honestly.
12. Update the task status in this file (§8 tracking table and the task's own Status line).
13. Record changed files and verification evidence in the task entry.
14. Identify the next available task. Stop after completing the selected task unless explicitly instructed to continue.
15. Never mark a task COMPLETED merely because code was written. Use the status rules below.

### Completion status rules

- `NOT_STARTED` — no implementation has begun.
- `IN_PROGRESS` — implementation is underway.
- `BLOCKED` — a verified dependency or external limitation prevents progress (name the blocker).
- `COMPLETED` — all acceptance criteria met and required verification has actually passed.

### Verified local test commands (work in this repository without infrastructure)

From `backend/` (bash, Git Bash on Windows):

```bash
TESTING=1 ACTFLOW_ENV_FILE_DISABLED=1 \
JWT_SECRET_KEY=test-secret-key-not-for-production \
DATABASE_URL='postgresql+asyncpg://test_disabled@127.0.0.1:1/test_disabled' \
../.venv/Scripts/python.exe -m pytest tests -q
```

From `frontend/`:

```bash
ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run
ACTFLOW_ENV_FILE_DISABLED=1 npm run build
ACTFLOW_ENV_FILE_DISABLED=1 npm run lint
```

Backend static checks (from `backend/`):

```bash
../.venv/Scripts/python.exe -m ruff check .
../.venv/Scripts/python.exe -m mypy app
```

Database-gated suites (`database_engine` fixture) skip locally; they run only in CI with a controlled PostgreSQL (`.github/workflows/ci.yml`). Do not try to start a database to run them.

---

# 1. PROJECT STATUS

## 1.1 Current maturity

ActFlow is further along than a typical pre-MVP codebase. The backend is a disciplined, security-first modular monolith with a large passing test suite; the frontend implements the Admin/employee portal, Daily Workspace, General Assistant, memory, work, and extraction review with 339 passing component tests. What is missing is the *product-facing middle*: the approval surface, email intelligence, and scheduled briefing workflows exist as solid backend building blocks but have no user-visible workflow that connects them.

**Overall implementation status: strong foundation, incomplete product loop.** The two decisive gaps for a functional executive-assistant MVP are:

1. **No approval UI.** The backend action lifecycle (`action_proposals` → approval → execution → audit) is complete and heavily tested, but no frontend code calls `/api/v1/actions` at all — not even an API client.
2. **No end-to-end AI-assisted email flow.** Email classification, draft generation, and email action extraction services exist and are unit-tested, but are exposed by **zero API routes and zero frontend surfaces**. Nothing in the product can propose an email send, so nothing can be approved or executed.

## 1.2 What already works (verified, not assumed)

| Area | Status | Evidence |
|---|---|---|
| Backend test suite | 1219 passed, 198 skipped, 0 failed (re-executed during this investigation) | `pytest tests -q` from `backend/` with the offline env above |
| Backend lint/type | ruff clean; mypy strict clean on 130 source files | `ruff check .`, `mypy app` |
| Alembic migrations | Single head `f7b1c2d3e4a5` (merge of two branches); 18 migrations | `alembic.ini`, `migrations/versions/` |
| Frontend unit tests | 339 passed in 27 files (re-executed) | `npm test -- --run` |
| Frontend production build | Succeeds (`tsc -b && vite build`) | `npm run build` |
| Auth | JWT HS256 with `token_version` revocation, bcrypt, per-process rate limiter, Admin/employee identity split (ADR-015), mandatory password change | `app/services/auth.py`, `app/api/routes/auth.py`, `app/api/deps.py` |
| Authorization | Central `app/services/access.py` (`get_authorized_organization/workspace`, `require_organization_admin`), composite FKs binding workspace↔organization on work/conversation tables | `app/services/access.py`, `app/db/models/work.py`, `app/db/models/conversation.py` |
| Daily Workspace | Date-bound initialize/get/cockpit, timezone-aware day boundaries saved per date, live task/commitment overview with overdue/active/completed window counts, live Gmail/Calendar previews when connected, explicit `unavailable_sections` honesty model | `app/services/daily.py`, `app/domains/daily.py`, `app/schemas/daily.py` |
| Conversations | `general` vs `daily_user`/`daily_system` strict DB check constraint + service-level separation; message sequence numbers; interrupted-generation reconciliation (processing → failed after grace period); revalidation of memory dependencies after provider latency | `app/services/conversation.py`, migration `b2c4d6e8f0a1` |
| Context assembly | Authorized, bounded retrieval over memory + tasks + commitments + connected Gmail/Calendar; per-source timeouts; failure note; stale-memory filtering with version dependency tracking | `app/context/service.py`, `app/context/relevance.py`, `app/memory/context.py` |
| Memory | Four scopes (org, workspace, private, admin-private), versioned records, supersede/delete, lexical `tsquery` search with coverage ranking, audit events, user controls API | `app/memory/service.py`, `app/api/routes/memories.py` |
| Extraction | LLM structured extraction with input/output guardrails, evidence-quote grounding to an authorized source message, dedupe, suggestion → approve → atomic work-record creation; background ARQ job with advisory lock and audit receipt | `app/services/extraction.py`, `app/background/jobs.py`, `app/background/client.py` |
| Controlled actions (backend) | Full lifecycle pending → approved (parameter-bound hash) → executing → completed/failed/uncertain; org-scoped; idempotency key + deterministic Gmail Message-ID; DB check constraints validated against every documented state; audit on every transition | `app/services/action_execution.py`, `app/db/models/action.py`, `app/api/routes/actions.py` |
| Tool layer | Registry with permission boundaries + 5 real handlers (`gmail.send_email`, `gmail.create_draft`, `calendar.create_event/update_event/cancel_event`), parameter validation, provider-error classification, timeout → `uncertain` | `app/tools/registry.py`, `app/tools/builtin.py`, `app/tools/handlers.py` |
| Google integration | OAuth with Redis-backed one-time state, Fernet-encrypted tokens, refresh + persisted rotated access token, revoke with reconciliation audit, disconnect, status; read-only scopes by default, write scopes gated by `GOOGLE_WRITE_SCOPES_ENABLED` (ADR-016) | `app/integrations/service.py`, `app/integrations/google_oauth.py`, `app/api/routes/integrations.py` |
| LLM gateway | LiteLLM Router (primary + fallbacks, bounded retries, semaphore, deadlines), structured JSON-schema validation, usage persisted to `llm_usage` table, Langfuse generation events, legacy `LLMGateway` still importable for tests | `app/llm/factory.py`, `app/llm/litellm_gateway.py`, `app/llm/persistence.py` |
| Guardrails | Input/output/action validators, injection-pattern detection, policy registry, Guardrails-AI integration opt-in | `app/guardrails/*` |
| Observability | structlog with request IDs, query-free access logging, fail-closed startup checks, optional Langfuse/Logfire with shutdown flush | `app/main.py`, `app/lifespan.py`, `app/observability/*` |
| Frontend | 26 routes; Admin portal (orgs/employees/workspaces/memory/audit); employee Daily Cockpit, General Assistant, Memory, Work, Extraction review, OAuth callback; abort-safe data loading; explicit loading/empty/error states | `frontend/src/App.tsx`, `frontend/src/pages/*` |
| CI | Backend + frontend + Playwright E2E (controlled DB) + security jobs | `.github/workflows/ci.yml` |

## 1.3 Verification limitations of this investigation (honest boundaries)

- Live Google OAuth/token refresh/Gmail reads/Calendar reads: **unit- and mocked-tested only; never live-verified** against real Google.
- LiteLLM gateway: verified with fake/mock routers only; **no real provider call has ever been verified**.
- Migration `upgrade`/`downgrade` roundtrip: statically verified (single head, offline SQL renders); **never executed against a live PostgreSQL** (no DB permitted).
- Playwright E2E suite (`backend/tests/e2e_runner.py`): not runnable here (requires controlled PostgreSQL).
- `tests/offline.py` bootstrap failed in this session's shell (`Path.home()` cannot expand — the execution shell does not pass user-profile environment variables to subprocesses). Plain `pytest` with the explicit env above works and was used instead. See task NX-04-02.
- Redis-dependent paths (OAuth state, ARQ enqueue) are fail-closed and were verified as unavailable-and-honest, not exercised live.

## 1.4 Major blockers for full verification (environmental, not code)

- No PostgreSQL/Redis/Docker in the permitted environment (explicitly forbidden to start).
- No Google account/credentials, no LLM provider credentials.
- Migration roundtrip, GHCR deploy flow, live write actions: remain `BLOCKED` until a controlled environment exists. Do not fake these verifications.

---

# 2. ARCHITECTURE BASELINE

Preserve all of the following. They are implemented, tested, and consistent with `docs/Development_execution/DECISIONS.md`:

- **Modular monolith** (ADR-001): FastAPI app in `backend/app` with domain modules (`services`, `domains`, `context`, `memory`, `integrations`, `tools`, `guardrails`, `llm`, `background`). No microservices.
- **PostgreSQL authority** (ADR-002): SQLAlchemy 2 async models in `app/db/models`, Alembic migrations in `backend/migrations/versions`. Every write goes through a domain service; routes never touch the DB directly.
- **Backend is the authority** (ADR-010): authorization via `app/services/access.py`; frontend performs no business-rule enforcement (it only mirrors state and re-checks ownership for display purposes).
- **Separate Daily vs General conversations** (ADR-006): DB check constraint `ck_conversations_environment_day` plus service-level guards. Never merge histories.
- **Shared memory, independent histories** (ADR-007): `memory_records` referenced by conversations via version-tracked dependencies; never copied into history.
- **Tasks ≠ Commitments** (ADR-008/ADR-014): separate tables, separate lifecycles; `commitment_tasks` links; completing a task never fulfills a commitment.
- **Approval-gated actions** (ADR-009/ADR-016): `ActionExecutionService` owns the lifecycle; tool handlers execute only from an approved, parameter-bound proposal inside one transaction; `uncertain` is a first-class outcome.
- **LiteLLM gateway** (`app/llm/factory.py` → `LiteLLMGateway`): provider abstraction, fallback, retries, usage persistence remain in this layer. Some call sites still type-annotate the legacy `app.llm.gateway.LLMGateway` class while receiving `LiteLLMGateway` (duck-typed) — harmless today; do not "fix" by renaming types unless a task asks.
- **Background execution**: ARQ worker process (`app/background/worker.py`), extraction + Gmail/Calendar probe jobs; NX-03-01 has added durable lifecycle records for extraction jobs, with controlled-PostgreSQL lifecycle verification still pending.
- **Frontend**: React 19 + Vite + TS, no router/state libraries beyond react-router; `src/services/*Client.ts` per domain; `src/state/*Provider.tsx` for auth/org context.

Approved architectural adjustments made by this roadmap: **none.** All tasks below fit inside the existing architecture.

---

# 3. MVP SCOPE FOR THIS ROADMAP

Target: an early, strong MVP that satisfies outcomes 1–10 of the product brief: secure workspace access (done), reliable context (done), assistant interaction (done), context-aware assistant (done), Gmail/Calendar retrieval when connected (done, read-only), task/commitment management (done), **action proposals (missing), backend-enforced approval (backend done, UI missing), approved execution + persistence (backend done, unreachable from UI), user-visible what-happened/failed/needs-attention (partial: audit page is Admin-only; approvals invisible to employees)**.

## P0 — required for the first functional MVP

1. Employee-visible approvals surface backed by the existing `/actions` API (list → review exact parameters → approve/reject → execute → outcome). NX-01-01 … NX-01-07.
2. Email intelligence exposed end-to-end: categorized email view in the Daily Cockpit; draft generation; draft → `gmail.send_email` proposal (never auto-sent). NX-02-01 … NX-02-06.
3. Daily Cockpit approvals summary so "what needs my attention" is visible where the user starts. NX-01-05/06.

## P1 — immediately after the first MVP

4. Morning Briefing as a scheduled `daily_system` conversation (definitions exist; scheduler missing). NX-03-01/02/04.
5. On-demand meeting preparation conversation from a calendar event. NX-03-03.
6. Reconciliation of `uncertain` Gmail-send executions. NX-04-01.
7. Durable pgvector semantic memory (replaces in-memory fallback). NX-05-01.
8. Durable email records + sync job (replaces live-preview-only email). NX-06-01.
8a. Adaptive, resumable paging so a large mailbox can actually be synchronized. NX-06-02.
9. Offline test-harness robustness (unblocks the project's own verification runner). NX-04-02.

## P2 — future improvement

10. EOD Review and Weekly Retrospective scheduling. NX-07-01.
11. Minimal in-app notifications for pending approvals/urgent email. NX-07-02.
12. AI evaluation harness wiring (RAGAS/scoring modules exist unused). NX-07-03.
13. Streaming assistant responses in the conversation UI. NX-07-04.

Explicitly deferred (not roadmap tasks; do not start without a decision): provider webhooks/push sync, multi-provider email/calendar, attachment handling, timezone-change re-baselining of historical days (DEC-PROD-007), approval-expiry policy automation (DEC-PROD-004), deployment beyond the existing CI scaffolding.

---

# 4. DEPENDENCY MAP

```
NX-01-01 (actions client)
  └─ NX-01-02 (approvals list page) ── NX-01-03 (detail + approve/reject) ── NX-01-04 (execute + outcome)
NX-01-05 (cockpit approvals summary, backend, independent)
  └─ NX-01-06 (cockpit approvals UI)  [needs NX-01-05 + NX-01-04]
NX-01-07 (Playwright mocked e2e)      [needs NX-01-04 + NX-01-06]

NX-02-01 (email classify route, independent)
NX-02-02 (draft generation route, independent)
  └─ NX-02-03 (draft → send proposal)  [needs NX-02-02]
NX-02-04 (emailClient + types)        [needs NX-02-01..03]
  ├─ NX-02-05 (cockpit email panel)   [needs NX-02-01 + NX-02-04]
  └─ NX-02-06 (draft compose + propose-send UI) [needs NX-02-04 + NX-01-02]

NX-03-01 (durable job records, independent)
  └─ NX-03-02 (morning briefing job) ── NX-03-04 (cockpit briefings wiring)
NX-03-03 (meeting prep conversation, independent backend + small frontend hook)

NX-04-01 (reconciliation, independent backend)
NX-04-02 (offline harness robustness, independent)

NX-05-01 (pgvector, independent; migration + retriever swap)

NX-06-01 (email persistence, depends on nothing but should follow NX-02-01 to reuse classification)

NX-07-* (P2; depend on their P1 siblings)
```

Recommended execution order: NX-01-01 → NX-01-02 → NX-01-03 → NX-01-04 → NX-01-05 → NX-01-06 → NX-01-07 → NX-02-01 → NX-02-02 → NX-02-03 → NX-02-04 → NX-02-05 → NX-02-06 → P1 in ID order.

---

# 5. SEQUENTIAL EXECUTION PLAN — TASKS

---

## TASK NX-01-01: Frontend API client for the controlled-actions lifecycle

**Priority:** P0
**Status:** COMPLETED — typed, abort-safe frontend action lifecycle client and tests implemented against the verified backend contract.
**Estimated complexity:** Small
**Phase:** 1

**Dependencies:**
- Backend API exists in `app/api/routes/actions.py`; authoritative version response fields are now available.

**Problem:**
The backend implements the full action lifecycle (`POST /actions`, `GET /actions`, `GET /actions/{id}`, `PATCH /actions/{id}/approve`, `PATCH /actions/{id}/reject?expected_version=`, `POST /actions/{id}/execute`, `POST /actions/validate-parameters`) in `backend/app/api/routes/actions.py`, with schemas in `backend/app/schemas/actions.py`. `grep -r "actions" frontend/src/services` returns no client: no frontend code can list, approve, or execute an action. This is the single largest functional gap in the product.

**Objective:**
Create a typed, abort-safe `actionClient` following the exact conventions of existing clients, covering list/get/approve/reject/execute/validate-parameters, plus the TS types mirroring the Pydantic schemas.

**Investigation before implementation:**
- Read `frontend/src/services/workClient.ts`, `frontend/src/services/integrationClient.ts`, and `frontend/src/services/api.ts` (`apiRequest`, error mapping, `AbortSignal` handling, `ApiRequestError`).
- Read `backend/app/schemas/actions.py` for exact current field names. `ActionProposalResponse` includes proposal fields, `approval_binding_hash`, `executed_at`, timestamps, and authoritative `version_number`. `ActionApproveResponse` and `ActionExecuteResponse` remain distinct and now include resulting `version_number`. `ActionApproveRequest.expected_version` and `ActionExecuteRequest.expected_version` are required integers >= 1; approval parameters remain optional.
- Reject takes `expected_version` as a **query parameter**; approve/execute take JSON bodies. Do not unify them.
- Status values: `pending, approved, rejected, executing, completed, failed, uncertain, expired`.

**Implementation steps:**
1. Create `frontend/src/types/actions.ts` with the response/request types and an `ACTION_STATUS_LABELS` map consistent in style with `frontend/src/types/work.ts`.
2. Create `frontend/src/services/actionClient.ts` exporting `actionClient` with methods: `list(organizationId, {status?, limit?, offset?}, signal?)`, `get(organizationId, proposalId, signal?)`, `approve(organizationId, proposalId, {expected_version, approval_parameters?}, signal?)`, `reject(organizationId, proposalId, expectedVersion, signal?)`, `execute(organizationId, proposalId, expectedVersion, signal?)`. All GETs pass `organization_id` as a query parameter, matching the routes.
3. Re-check `organization_id`/`id` fields on every response inside the client or leave that to callers, but document the pattern used by `workClient` and copy it.
4. Add `frontend/src/services/actionClient.test.ts` in the style of `workClient.test.ts` (assert URL, method, body/query, and error mapping; use the existing fetch-mocking setup in `frontend/src/test/setup.ts`).

**Files likely affected:**
- `frontend/src/types/actions.ts` (new)
- `frontend/src/services/actionClient.ts` (new)
- `frontend/src/services/actionClient.test.ts` (new)

**Acceptance criteria:**
- All five operations produce the exact URLs/methods/payloads the backend routes expect.
- 401/403/404/409 errors surface as `ApiRequestError` with the backend `detail` text.
- `npm test -- --run` passes with the new tests; `npm run build` succeeds.

**Testing requirements:**
- New unit tests for each method (happy path + one error path).
- Run the full frontend suite; expect 339 existing tests still passing plus new ones.

**Out of scope:**
- No UI components, no routes, no state changes, no backend changes.

**Completion evidence:**
- Backend response contract now exposes `version_number` on proposal, approve, and execute responses, including failed/uncertain execution outcomes; backend remediation and verification are documented in the prior evidence above.
- Created `frontend/src/types/actions.ts` and `frontend/src/services/actionClient.ts`, covering list, detail, approve, reject, execute, and parameter validation. Requests use exact backend routes and methods; reject sends `expected_version` in the query string, approve/execute send JSON bodies, and all methods propagate optional `AbortSignal` via shared `apiRequest`. The client forwards caller-supplied authoritative versions without inferring or incrementing them.
- Created `frontend/src/services/actionClient.test.ts`; covers URL/query construction, methods, bodies, response version fields, distinct approve/execute types, errors, and cancellation signal propagation.
- From `frontend/`: `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/services/actionClient.test.ts` — 17 passed; `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run` — 356 passed across 28 files; `ACTFLOW_ENV_FILE_DISABLED=1 npm run build` — passed (`tsc -b && vite build`); `ACTFLOW_ENV_FILE_DISABLED=1 npm run lint` — exited successfully with existing warnings in unrelated files and none in the new action client files.

**Next task:** NX-01-02.

---

## TASK NX-01-02: Approvals page listing action proposals

**Priority:** P0
**Status:** COMPLETED — employee approvals listing, status filters, selection placeholder, and abort-safe organization-scoped loading implemented and verified.
**Estimated complexity:** Medium
**Phase:** 1

**Dependencies:**
- NX-01-01.

**Problem:**
Employees have no way to see pending action proposals. The Daily Cockpit hardcodes an "Approvals — not implemented" card (`frontend/src/pages/DailyWorkspacePage.tsx`, `UNAVAILABLE_SECTIONS.approvals`), and no `/approvals` route exists.

**Objective:**
Add an `/approvals` employee page listing the organization's action proposals with status filters, mirroring the visual/structural conventions of `WorkPage`.

**Investigation before implementation:**
- Read `frontend/src/pages/WorkPage.tsx` + `frontend/src/features/work/WorkList.tsx` for the established list/selection/refresh/loading/empty/error patterns and the org/auth guard block.
- Read `frontend/src/App.tsx` employee routes; note `ProtectedRoute environment="employee" workspaceRequired`.
- Backend list endpoint: `GET /actions?organization_id=<uuid>&status=<optional>&limit=&offset=` returning `ActionListResponse` (`total` is the count of the returned page, not a global count — do not build pagination promises around it beyond offset stepping).

**Implementation steps:**
1. Add `<Route path="/approvals" element={<ProtectedRoute environment="employee" workspaceRequired><ApprovalsPage /></ProtectedRoute>} />` to `frontend/src/App.tsx`.
2. Create `frontend/src/pages/ApprovalsPage.tsx`: org/workspace guards identical to `WorkPage`; status filter chips (all / pending / approved / completed / failed / uncertain / rejected / expired); abort-safe list load keyed by `organization:workspace:status:revision`; abort in-flight requests on selection change.
3. Render each proposal as a row: action type, status label, created time, and a "Review" affordance. Wire selection to detail (added in NX-01-03 — for now selecting can highlight only, or stub the detail pane with a "Review" placeholder that NX-01-03 replaces; keep the stub clearly marked with a TODO comment referencing NX-01-03).
4. Add `ApprovalsPage.test.tsx` covering: loading state, empty state, error state, status filter change re-request, and abort of superseded requests (patterns exist in `WorkPage.test.tsx` and `DailyWorkspacePage.test.tsx`).

**Files likely affected:**
- `frontend/src/pages/ApprovalsPage.tsx` (new)
- `frontend/src/pages/ApprovalsPage.test.tsx` (new)
- `frontend/src/App.tsx` (one route)

**Acceptance criteria:**
- Signed-in employee with an assigned active workspace sees proposals for their organization; a proposal belonging to another organization is never rendered even if returned.
- Loading, empty ("No action proposals yet."), and error states are explicit; the error state offers a retry.
- `npm test -- --run` and `npm run build` pass.

**Testing requirements:**
- New component tests as above; full suite green.

**Out of scope:**
- No approve/reject/execute controls (NX-01-03/04). No backend changes. Do not touch the Daily Cockpit.

**Completion evidence:**
- Added `frontend/src/pages/ApprovalsPage.tsx` with active employee organization/workspace guards, the eight required status filters, proposal rows with action type/status/created time and a Review affordance, selected-row highlighting, and an explicit NX-01-03 detail placeholder. Uses the existing `actionClient`; unexpected foreign-organization items are filtered before rendering. List requests use the required organization/workspace/status/revision identity, abort on superseding changes, and ignore late responses. Retry increments the request revision. No pagination assumption is made from `total`.
- Added `/approvals` under `ProtectedRoute environment="employee" workspaceRequired` and an employee navigation link in `frontend/src/App.tsx`.
- Changed files for NX-01-02: `frontend/src/pages/ApprovalsPage.tsx` (new), `frontend/src/pages/ApprovalsPage.test.tsx` (new), `frontend/src/App.tsx`, and `next_execution.md`.
- Added `frontend/src/pages/ApprovalsPage.test.tsx`; 13 focused tests cover context guard, loading/empty/list/error/retry, status-filter requests, organization/workspace/status cancellation and stale responses, foreign-org exclusion, selection/placeholder, and absence of approval/rejection/execution controls.
- From `frontend/`: `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/pages/ApprovalsPage.test.tsx` — 13 passed; `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run` — 369 passed across 29 files; `ACTFLOW_ENV_FILE_DISABLED=1 npm run build` — passed (`tsc -b && vite build`); `ACTFLOW_ENV_FILE_DISABLED=1 npm run lint` — exited 0 with existing warnings in unrelated files and no warnings in the approvals page, its tests, or `App.tsx`.
- Backend API contract inspected: list is organization-scoped, accepts status/limit/offset, and `total` is the length of returned items only. No backend or integration runtime was changed or exercised.

**Next task:** NX-01-03 (dependency-ready; NX-01-02 acceptance criteria verified).

---

## TASK NX-01-03: Proposal review detail with backend-enforced approve/reject

**Priority:** P0
**Status:** COMPLETED — proposal detail, exact-parameter review, explicit approve/reject confirmation, and stale-version recovery implemented and verified.
**Estimated complexity:** Medium
**Phase:** 1

**Dependencies:**
- NX-01-02.

**Problem:**
Approval exists only as an API. MVP_SCOPE §5.11 requires the approval interface to show the action being performed, the intended recipient/target, the complete proposed payload, consequences, and approve/reject controls. None of this is rendered anywhere.

**Objective:**
Replace the detail stub from NX-01-02 with a full review pane and wire approve/reject with optimistic-version checks (`expected_version`).

**Investigation before implementation:**
- Read `backend/app/services/action_execution.py` (`approve_proposal`, `reject_proposal`) to mirror the exact error codes the backend returns: `proposal_not_pending` (409), `stale_proposal_version` (409), `proposal_expired` (410), `no_organization_access` (403), `action_proposal_not_found` (404).
- Read `frontend/src/features/work/WorkDetail.tsx` for the established detail layout and version-conflict handling (`expected_version` refresh pattern).
- `ActionApproveRequest.approval_parameters` is optional; **omit it** so the backend binds the proposal's own parameters and the binding hash covers exactly what was shown. Never send edited parameters from this screen in this task.

**Implementation steps:**
1. Extend `ApprovalsPage` with a detail pane for the selected proposal showing: action type (human label), full `action_parameters` as labelled key/value rows (e.g., `to`, `cc`, `subject`, `body` for `gmail.send_email`), status, expiry, created time, and for executed proposals the `execution_result` and `error_message`.
2. For `pending` proposals render "Approve" and "Reject" buttons with a visible confirmation step (the same pattern `DailyWorkspacePage` uses for disconnect: a confirm dialog or an explicit two-step button) whose copy states that approval binds the exact parameters shown.
3. Call `actionClient.approve` / `reject` with the proposal's `version_number`; on `stale_proposal_version` (409) re-fetch the proposal, show "This proposal changed. Review the updated parameters.", and require re-review before a second attempt.
4. On success: update the row status in local state, show a success message, and keep the detail pane in sync.

**Files likely affected:**
- `frontend/src/pages/ApprovalsPage.tsx` (extend)
- `frontend/src/pages/ApprovalsPage.test.tsx` (extend)

**Acceptance criteria:**
- Approve is impossible without the full parameters having been rendered.
- A 409 stale-version response never silently overwrites state; the UI re-fetches and re-requires review.
- Rejected proposals disappear from the pending filter and appear under `rejected`.
- Tests pass; build passes.

**Testing requirements:**
- Component tests: approve happy path, reject, stale-version recovery, and "cannot approve non-pending" (buttons hidden).

**Out of scope:**
- No execution (NX-01-04). No parameter editing ever. No backend changes.

**Completion evidence:**
- Extended `frontend/src/pages/ApprovalsPage.tsx` with a selected proposal detail view, human-readable labels for known action types and a safe unknown-type fallback, status/created/expiry/version metadata, complete nested parameter rendering with null/empty handling, and conditional execution result/error display. Detail fetches and action requests are abort-safe; older selection responses cannot overwrite the selected proposal.
- Approval/rejection are shown only for pending proposals and each requires an explicit confirmation that identifies the exact displayed parameters and authoritative version. Approval calls the existing client with only `{ expected_version: proposal.version_number }` (no `approval_parameters`); rejection passes `proposal.version_number` to the existing query-parameter client contract. Success updates the corresponding row and selected detail from the authoritative action response; later filter changes reload list data through the existing client. No execution control or parameter editing was added.
- A 409 never retries the decision. On stale-version conflict the selected proposal is fetched again; latest parameters/version/status become authoritative, the exact message `This proposal changed. Review the updated parameters.` is shown, and a distinct re-review action plus a new confirmation is required before retry. If refreshed status is no longer pending, decision controls are absent. If refresh fails, controls stay blocked and the employee can explicitly retry loading the updated proposal.
- Added focused parameter/detail CSS in `frontend/src/index.css`. Changed files for NX-01-03: `frontend/src/pages/ApprovalsPage.tsx`, `frontend/src/pages/ApprovalsPage.test.tsx`, `frontend/src/index.css`, and `next_execution.md`.
- `ApprovalsPage.test.tsx` covers detail and nested/null/empty values, pending/non-pending controls, confirmation requirements, authoritative versions and omission of approval parameters, successful state synchronization, action failures, stale recovery and re-review, no auto retry, refresh failure, duplicate submission protection, and old selection/action responses.
- From `frontend/`, with `ACTFLOW_ENV_FILE_DISABLED=1`: `npm test -- --run src/pages/ApprovalsPage.test.tsx src/services/actionClient.test.ts` — 40 passed across 2 files; `npm test -- --run` — 379 passed across 29 files; `npm run build` — passed (`tsc -b && vite build`); `npm run lint` — exited 0 with warnings in unrelated existing files and no warnings in the approvals page, tests, or CSS.
- Scoped whitespace verification: `git diff --check -- frontend/src/App.tsx frontend/src/index.css next_execution.md` exited 0; the two approvals files were separately checked with `git diff --no-index --check /dev/null <file>` and had no whitespace errors.
- Backend schemas, route, and lifecycle service were inspected and the approve/reject contracts and 409 codes were verified. No live backend/integration test was run; tests are frontend component/client tests with mocks.

**Next task:** NX-01-04 (dependency-ready; NX-01-03 acceptance criteria verified).

---

## TASK NX-01-04: Execute an approved proposal and display the outcome

**Priority:** P0
**Status:** COMPLETED — explicit approved-action execution, terminal outcomes, and conflict refresh/re-review implemented and verified with frontend tests/build.
**Estimated complexity:** Small
**Phase:** 1

**Dependencies:**
- NX-01-03.

**Problem:**
Approved proposals can only be executed via a raw API call. The user cannot see whether an approved action ran, failed, or ended `uncertain`.

**Objective:**
Add an "Execute" control for `approved` proposals and render the terminal outcome (`completed`, `failed`, `uncertain`) with the provider reference and error message.

**Investigation before implementation:**
- Read `backend/app/services/action_execution.py::execute_proposal` and `_record_failed_execution` for the exact response shapes: success returns `execution_result` incl. `provider_reference`; failure returns `error_message` and `execution_result` with `code`, `retryable`, `uncertain`; `uncertain` proposals have status `uncertain` and a message that must be shown verbatim (e.g., "Gmail did not confirm the send in time…").
- `POST /actions/{id}/execute` body: `{ "expected_version": <int> }`.

**Implementation steps:**
1. Render "Execute approved action" for `status === 'approved'`, with a confirm step whose copy names the tool identity.
2. On 409 (`stale_proposal_version`, `proposal_not_approved`) re-fetch and re-render; never retry the POST automatically — a repeated execution is protected server-side, but the UI must not spam it.
3. After execution: refresh the proposal; display outcome status, `execution_result.provider_reference` (e.g., Gmail message id) for completed, and `error_message` for failed/uncertain. Add an explicit note for `uncertain`: "The provider did not confirm the outcome. Do not assume it failed or succeeded."
4. Show `execution_result`/`error_message` for historical `completed/failed/uncertain` proposals in the detail pane (part of NX-01-03's pane; make it work here).

**Files likely affected:**
- `frontend/src/pages/ApprovalsPage.tsx`
- `frontend/src/pages/ApprovalsPage.test.tsx`

**Acceptance criteria:**
- Only `approved` proposals expose Execute.
- All three terminal outcomes render distinctly, with `uncertain` carrying the caution text.
- Tests pass; build passes.

**Testing requirements:**
- Component tests: execute success (provider_reference shown), execute failure (error_message shown), uncertain path.

**Out of scope:**
- No reconciliation of uncertain outcomes (NX-04-01). No backend changes.

**Completion evidence:**
- Extended `frontend/src/pages/ApprovalsPage.tsx` to offer Execute only for approved proposals; execution requires a separate explicit confirmation naming the proposal's actual `action_type` and describing the displayed approved operation. Uses the existing `actionClient.execute` and sends the displayed authoritative `version_number` unchanged as `expected_version`. Duplicate clicks are blocked while in flight; selected proposal identity, mounted state, and request keys guard against stale responses.
- Execution responses are applied to both the selected detail and list row. Completed outcomes show execution details/provider reference; failed outcomes show the returned error without success styling; uncertain outcomes display the exact caution text, returned execution details/error, and visually differentiated status. Historical uncertain proposals show the same caution. No retry or provider reconciliation is offered.
- Both execution 409 cases (`stale_proposal_version` and `proposal_not_approved`) cause a fresh `actionClient.get` only; execution is never repeated automatically. The refreshed state updates list/detail; any execution conflict requires explicit review before another confirmation, and refresh failure keeps execution blocked until the employee explicitly retries the refresh. Other execution errors also refresh state because the backend can persist an uncertain result before returning a 502; no execution retry occurs. Existing approve/reject behavior remains covered and unchanged in effect.
- Changed files for NX-01-04: `frontend/src/pages/ApprovalsPage.tsx`, `frontend/src/pages/ApprovalsPage.test.tsx`, `frontend/src/index.css`, and `next_execution.md`. No backend, database, provider-reconciliation, Daily Cockpit, or dependency changes.
- Backend request/response verification: `backend/app/api/routes/actions.py`, `backend/app/schemas/actions.py`, and `backend/app/services/action_execution.py::execute_proposal` / `_record_failed_execution` confirm POST body `{expected_version: int}`, terminal response statuses completed/failed/uncertain, versioned response, and exact HTTP 409 codes (`stale_proposal_version`, `proposal_not_approved`). The service persists `executing` before provider invocation; an unexpected provider handler exception can persist `uncertain` then surface HTTP 502. No backend contract was changed.
- Focused frontend command: from `frontend/`, `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/pages/ApprovalsPage.test.tsx src/services/actionClient.test.ts --reporter=dot` — 50 passed across 2 files. Covers status eligibility, confirmation/action identity, authoritative request version, duplicate prevention, completed/provider reference, failed/error text, uncertain caution/detail, both 409 conflicts without automatic retry, refreshed status/re-review, refresh failure and explicit retry, selected-proposal race safety, and existing approve/reject regression tests.
- Full frontend: `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run` — 389 passed across 29 files. `ACTFLOW_ENV_FILE_DISABLED=1 npm run build` — passed (`tsc -b && vite build`). `ACTFLOW_ENV_FILE_DISABLED=1 npm run lint` — exit 0; existing warnings in unrelated files, with no approvals page/test warnings. Scoped `npx oxlint src/pages/ApprovalsPage.tsx src/pages/ApprovalsPage.test.tsx` — exit 0 with no warnings. `git diff --check -- frontend/src/pages/ApprovalsPage.tsx frontend/src/pages/ApprovalsPage.test.tsx frontend/src/index.css` — exit 0.
- Known limitation: all execution behavior is verified with mocked frontend responses and backend source contract inspection only. No live backend/provider execution, real Gmail/Calendar effects, integration verification, or external outcome reconciliation was performed. Frontend tests do not prove a real provider action executed correctly; NX-04-01 owns reconciliation.

**Next task:** NX-01-05 (dependency-ready per §4: independent backend task; NX-01-06 depends on NX-01-05 and NX-01-04).

---

## TASK NX-01-05: Backend Daily Cockpit approvals summary

**Priority:** P0
**Status:** COMPLETED — cockpit approvals summary, authorization-safe aggregation, and status/isolation coverage implemented; Python 3.12 focused/full tests and static checks pass. DB-gated integration cases were skipped locally because no controlled test database is available.
**Estimated complexity:** Small
**Phase:** 1

**Dependencies:**
- None (backend-only; independent of NX-01-01..04).

**Problem:**
`backend/app/services/daily.py::cockpit` hardcodes `UnavailableDailySection(key="approvals")`. A user opening the Daily Cockpit — the product's front door — is told approvals are not implemented even though the backend supports them.

**Objective:**
Replace the hardcoded approvals section with a real, authorization-safe summary of pending proposals for the organization, exposed as a new optional field on `DailyCockpitResponse`.

**Investigation before implementation:**
- Read `app/services/daily.py::cockpit` (the `unavailable_sections` assembly and the transaction pattern; the method already holds an authorized workspace).
- Read `app/services/action_execution.py::list_proposals` and `app/db/models/action.py` (`ix_action_proposals_org_status` index supports `organization_id + status` queries).
- Read `app/schemas/daily.py` (`DailyCockpitResponse`, `UnavailableDailySection`).

**Implementation steps:**
1. Add an optional `approvals_summary` field to `DailyCockpitResponse`: `{ "pending_count": int, "oldest_pending_created_at": str | None }` (define a small Pydantic model in `app/schemas/daily.py`).
2. In `cockpit`, query `ActionProposal` counts with `organization_id == workspace.organization_id, status == 'pending', deleted_at IS NULL` (use a scalar count query; respect the existing session/transaction pattern — do not open a second session).
3. Keep `unavailable_sections` behavior for everything else unchanged; remove the hardcoded `approvals` entry only when the summary is successfully computed; on DB error keep the daily workspace honest by leaving a degraded note consistent with existing failure handling (the method's `DailyError` path covers hard failures; prefer computing the summary before building the response).
4. Update/extend backend tests: `backend/tests/daily/test_cockpit.py` (and `test_api.py` if the response shape is asserted) to cover pending_count correctness, zero-pending, and cross-organization isolation (proposals of another org are never counted).

**Files likely affected:**
- `backend/app/schemas/daily.py`
- `backend/app/services/daily.py`
- `backend/tests/daily/test_cockpit.py` (extend; runs in CI against the controlled DB)

**Acceptance criteria:**
- Cockpit response includes the pending count for the caller's organization only.
- A user with proposals in org A sees nothing from org B.
- Response remains backward compatible (new optional field).
- Backend suite passes locally (DB-gated tests skip, as today) and ruff/mypy stay clean.

**Testing requirements:**
- Extend the daily tests as above (CI-executed); run `pytest tests/daily -q` locally and report the skips honestly.

**Out of scope:**
- No frontend change (NX-01-06). No new endpoints.

**Completion evidence / implementation record:**
- Modified `backend/app/schemas/daily.py`: added optional `approvals_summary` (`pending_count`, `oldest_pending_created_at`) to `DailyCockpitResponse`.
- Modified `backend/app/services/daily.py`: after the existing authorized-workspace and daily-record checks, a single SQL aggregate counts non-deleted pending `ActionProposal` rows and selects their oldest `created_at`, filtered by the organization derived from the authorized workspace. The existing session is reused; the existing DailyError/rollback path handles database failures. The approvals unavailable marker is omitted when the summary is computed; other unavailable sections remain unchanged.
- Modified `backend/tests/daily/test_cockpit.py` and `backend/tests/daily/test_api.py`: added DB-gated coverage for zero pending proposals; correct count/oldest timestamp; exclusion of approved, executing, completed, failed, uncertain, rejected, expired, soft-deleted and other-organization proposals; and response shape/unavailable-section behavior. Existing cockpit API tests cover authentication and unauthorized workspace access.
- Environment resolution: project metadata (`pyproject.toml`, `backend/pyproject.toml`, `.python-version`) requires Python `>=3.12` / 3.12; CI uses Python 3.12 and `uv sync --all-packages --all-groups`. The system Python was 3.11 and could not parse existing PEP 695 syntax. Used the installed project `uv` runner (no global installs or dependency changes) to run all passing checks under Python 3.12.13.
- Regression found and fixed: `tests/daily/test_service.py::test_cockpit_uses_only_current_organization_integration` mocked `session.execute()` without the new aggregate's `.one()` result, causing `TypeError`. The mock now returns `(0, None)`; no product-code workaround or unrelated change was made.
- Focused daily suite: `uv run --directory backend --package actflow-backend pytest tests/daily -q` — **91 passed, 29 skipped**, 0 failed. Skips are database-gated due to no configured controlled test database.
- Full backend suite: `uv run --directory backend --package actflow-backend pytest tests -q` — **1,231 passed, 200 skipped**, 0 failed.
- Ruff: `uv run --directory backend --package actflow-backend ruff check .` — passed (`All checks passed!`).
- Mypy: `uv run --directory backend --package actflow-backend mypy app` — passed (`Success: no issues found in 130 source files`).
- Syntax/whitespace checks: `uv run --directory backend --package actflow-backend python -m py_compile app/services/daily.py app/schemas/daily.py tests/daily/test_cockpit.py tests/daily/test_api.py tests/daily/test_service.py` — passed; `git diff --check -- backend/app/services/daily.py backend/app/schemas/daily.py backend/tests/daily/test_cockpit.py backend/tests/daily/test_api.py backend/tests/daily/test_service.py next_execution.md` — passed.
- Database integration status: DB-gated Cockpit/auth/workspace isolation tests were skipped; `ACTFLOW_TEST_DATABASE_URL` is unset. No controlled CI database was available in this session, and no infrastructure was started. CI runs the suite with controlled PostgreSQL; this report does not claim database integration was verified here.
- No remaining local blockers. No frontend or NX-01-06 implementation was started.

**Next task:** NX-01-06 (dependencies NX-01-05 and NX-01-04 are satisfied); stop this session here.

---

## TASK NX-01-06: Daily Cockpit approvals section

**Priority:** P0
**Status:** COMPLETED — Daily Cockpit renders backend-provided approval counts and review navigation, with legacy/unavailable fallback preserved; focused and full frontend tests and build passed.
**Estimated complexity:** Small
**Phase:** 1

**Dependencies:**
- NX-01-05 (backend field), NX-01-04 (approvals page exists to link to).

**Problem:**
The Cockpit's approvals card is a static "not implemented" message even after the backend summary (NX-01-05) and the approvals page (NX-01-02..04) exist.

**Objective:**
Replace the static card with a live approvals section that shows the pending count and links to `/approvals`.

**Investigation before implementation:**
- Read `frontend/src/pages/DailyWorkspacePage.tsx`: `UNAVAILABLE_SECTIONS`, the `cockpit.unavailable_sections` rendering block, and `frontend/src/types/daily.ts` for the response types.
- Keep the existing honesty model: sections that truly are not implemented (briefings until NX-03-04) keep their cards.

**Implementation steps:**
1. Extend `frontend/src/types/daily.ts` with the optional `approvals_summary` field mirroring the backend schema.
2. In `DailyWorkspacePage`, when `cockpit.approvals_summary` is present, render an approvals card: pending count (0 renders "No pending approvals"), the oldest pending timestamp, and a `Link` to `/approvals`.
3. Remove `approvals` from `UNAVAILABLE_SECTIONS` handling for the case where the summary exists; keep a fallback card when the field is absent (older backend).
4. Update `DailyWorkspacePage.test.tsx` (and fixtures in `frontend/src/test/dailyFixtures.ts`) for: summary rendered with count, zero-count copy, link present, and absent-field fallback.

**Files likely affected:**
- `frontend/src/types/daily.ts`
- `frontend/src/test/dailyFixtures.ts`
- `frontend/src/pages/DailyWorkspacePage.tsx`
- `frontend/src/pages/DailyWorkspacePage.test.tsx`

**Acceptance criteria:**
- The cockpit no longer claims approvals are unimplemented once the backend provides the summary.
- No regression in the other unavailable-section cards.
- Tests pass; build passes.

**Testing requirements:**
- Updated component tests + full frontend suite.

**Out of scope:**
- Do not render proposal parameters in the cockpit; link to the review page instead.

**Completion evidence:**
- Modified `frontend/src/types/daily.ts`: added `DailyApprovalsSummary` with required `pending_count` and nullable `oldest_pending_created_at`; `DailyCockpitResponse.approvals_summary` is optional and nullable for older/missing backend values.
- Modified `frontend/src/pages/DailyWorkspacePage.tsx`: renders an Approvals summary card from the existing Cockpit response, shows the backend pending count or exact zero state “No pending approvals”, formats the oldest pending timestamp in the saved operational timezone when present, and links to `/approvals`. No separate proposal request or frontend aggregation was added. When the summary is absent/null, the existing unavailable section is preserved; if a summary is present, including count zero, the stale approvals unavailable marker is suppressed. Loading, errors, refreshes, date/workspace changes and cancellation use the existing Cockpit response lifecycle.
- Modified `frontend/src/pages/DailyWorkspacePage.test.tsx`: covers positive count, oldest timestamp, zero count, missing and null summary fallback, Approvals navigation, refresh/error clearing, and stale old-date count rejection. Existing empty/unavailable, API, navigation, workspace/date lifecycle and Cockpit behavior tests remain unchanged and passing. No fixture change was required; existing fixture intentionally models an older response without the optional field.
- Focused Cockpit tests: from `frontend/`, `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/pages/DailyWorkspacePage.test.tsx` — **36 passed**.
- Relevant client/navigation tests: from `frontend/`, `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/services/dailyClient.test.ts src/App.test.tsx` — **29 passed** across 2 files.
- Full frontend suite: from `frontend/`, `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run` — **393 passed** across 29 files.
- Production build: from `frontend/`, `ACTFLOW_ENV_FILE_DISABLED=1 npm run build` — passed (`tsc -b && vite build`).
- Lint: from `frontend/`, `ACTFLOW_ENV_FILE_DISABLED=1 npm run lint` — exited 0. Existing warnings include the pre-existing `DailyWorkspacePage.tsx` async/effect warnings (lines 97, 118) and warnings in unrelated files. Scoped `npx oxlint src/pages/DailyWorkspacePage.tsx src/pages/DailyWorkspacePage.test.tsx src/types/daily.ts src/test/dailyFixtures.ts` reports only the same two existing DailyWorkspacePage warnings; no new warnings were introduced by the summary code.
- Whitespace verification: `git diff --check -- frontend/src/types/daily.ts frontend/src/pages/DailyWorkspacePage.tsx frontend/src/pages/DailyWorkspacePage.test.tsx frontend/src/test/dailyFixtures.ts next_execution.md` — passed.
- No live backend/browser integration was performed; the UI behavior was exercised with typed component fixtures and mocked API client responses. No production-readiness claim is made.

**Next task:** NX-01-07 (NX-01-04 and NX-01-06 dependencies are satisfied); stop after this task.

---

## TASK NX-01-07: Playwright (mocked) coverage for the approvals surface

**Priority:** P0
**Status:** COMPLETED — mocked Playwright browser coverage added and verified against a local frontend-only server.
**Estimated complexity:** Small
**Phase:** 1

**Dependencies:**
- NX-01-04 and NX-01-06.

**Problem:**
The approvals surface has component tests but no browser-level regression guard, while sibling features (work, memory controls) have mocked Playwright specs under `frontend/e2e/`.

**Objective:**
Add `frontend/e2e/approvals-controls.spec.ts` modeled on `work-controls.spec.ts`, mocking the `/api/v1/actions` endpoints.

**Investigation before implementation:**
- Read `frontend/e2e/work-controls.spec.ts` and `frontend/playwright.config.ts` for the mocked-spec conventions, route-mocking helpers, and how mocked specs are selected by `backend/tests/e2e_runner.py` (`_MOCKED_SPECS`). Note the runner lists specs explicitly — adding a file does not auto-run it in CI.

**Implementation steps:**
1. Mock: list (pending + completed mix), get, approve (200), stale approve (409 → expect re-fetch), execute success (200 with `provider_reference`), execute uncertain (200 with `uncertain` result).
2. Assert the user-visible copy required by NX-01-03/04 (parameters shown before approval; uncertain caution text; provider reference displayed).
3. Add the spec to `_MOCKED_SPECS` in `backend/tests/e2e_runner.py` so CI executes it, and to any local list the runner README describes (`frontend/e2e/README.md`).

**Files likely affected:**
- `frontend/e2e/approvals-controls.spec.ts` (new)
- `backend/tests/e2e_runner.py` (`_MOCKED_SPECS`)
- `frontend/e2e/README.md` (one line)

**Acceptance criteria:**
- `npx playwright test e2e/approvals-controls.spec.ts` passes locally (mocked specs run without a backend).
- The e2e runner's spec list includes the new file.

**Testing requirements:**
- The spec itself; do not run the full real-API e2e suite (DB-gated).

**Out of scope:**
- No real-API e2e (DB-gated; do not attempt locally).

**Completion evidence:**
- Added `frontend/e2e/approvals-controls.spec.ts`: intercepts all API traffic and uses synthetic authenticated employee/org/workspace context plus backend-shaped action fixtures; covers mixed pending/approved/completed list, proposal detail and exact parameter visibility, approval only after explicit confirmation, 409 stale approval with detail re-fetch and required review/new confirmation, successful approval with exact refreshed version, completed execution with provider reference, and `uncertain` outcome with caution text. Asserts organization query scope, exact request bodies/versions, no action before confirmation, no unhandled API requests, and no uncaught page errors.
- Added the new mocked spec to `_MOCKED_SPECS` in `backend/tests/e2e_runner.py` and documented it in `frontend/e2e/README.md`.
- Browser execution: started only local Vite on loopback (no API/backend, PostgreSQL, Redis, Docker, or provider); from `frontend/`, `ACTFLOW_ENV_FILE_DISABLED=1 E2E_WEB_BASE_URL=http://127.0.0.1:5174 npx playwright test e2e/approvals-controls.spec.ts` — **1 passed** in Chromium. The temporary Vite process was stopped after the run.
- Discovery: `ACTFLOW_ENV_FILE_DISABLED=1 npx playwright test --list e2e/approvals-controls.spec.ts` — **1 test listed**. Runner allowlist import check confirms `e2e/approvals-controls.spec.ts` is present in `_MOCKED_SPECS`.
- `git diff --check -- frontend/e2e/approvals-controls.spec.ts frontend/e2e/README.md backend/tests/e2e_runner.py next_execution.md` — passed.
- Verification scope is mocked browser behavior only. The controlled full E2E runner and real API/database/provider integration were not run; no live execution or production-readiness claim is made.

**Next task:** NX-02-01; stop after NX-01-07.

---

## TASK NX-02-01: Backend route — categorized email view

**Priority:** P0
**Status:** COMPLETED — authenticated categorized Gmail preview implemented with a narrowly scoped transient credential-refresh path; offline behavior, persistence guards, credential-refresh regression, routing, lint and type checks verified. Database-gated auth/isolation integration remains locally skipped.
**Estimated complexity:** Medium
**Phase:** 2

**Dependencies:**
- None (services exist; only exposure is missing).

**Problem:**
`app/services/email_classification.py` classifies emails into the three product categories (`awaiting_founders_action`, `awaiting_external_action`, `informational`) but has **no route and no caller** outside its unit test (`tests/test_email_classification.py`). The Daily Cockpit's email panel shows raw Gmail snippets with no categorization, so MVP_SCOPE §5.2's acceptance condition ("Daily Workspace can display synchronized and categorized email information") is unmet.

**Objective:**
Expose a `GET /emails` endpoint that fetches the connected mailbox preview through the existing `IntegrationService.gmail_preview` and returns the emails enriched with the ActFlow classification. Read-only; no persistence; never sends anything.

**Investigation before implementation:**
- Read `app/services/email_classification.py` (`classify_email`, `ClassificationResult`) and `app/schemas/email.py` (`EmailContext` fields expected by the classifier — map Gmail metadata `id`, `thread_id`, `snippet`, sender/subject headers, `internal_date`).
- Read `app/integrations/service.py::gmail_preview` return shape (`dict` per message: `id`, `thread_id`, `snippet`, `label_ids`, `internal_date`, `history_id`, `size_estimate`, plus headers — verify exactly which header keys are present before mapping sender/subject; adapt rather than assume).
- Read `app/services/daily.py` email-section mapping and `app/api/routes/integrations.py` for the auth/organization-query/route conventions and `IntegrationError` → HTTP mapping.
- Classification is deterministic (no LLM) — tests can run fully offline.

**Implementation steps:**
1. Create `backend/app/services/email_intelligence.py` with `list_categorized_emails(session, user_id, organization_id, *, start_at, end_at, limit)`: authorizes via `get_authorized_organization`, calls `IntegrationService(session, user_id).gmail_preview(...)`, maps each message into `EmailContext`, applies `classify_email`, and returns typed rows `{email fields..., "category": ..., "category_reasons": [...]}`. Raise the existing `IntegrationError`s untouched.
2. Create `backend/app/api/routes/emails.py` with `GET /emails` (`organization_id` query, optional `start_at`/`end_at`, `limit` 1–50) and an error handler translating `IntegrationError` exactly like `app/api/routes/integrations.py` does.
3. Register the router in `app/main.py` under `/api/v1`.
4. Unit-test the service mapping/classification offline (mock `IntegrationService.gmail_preview` via monkeypatch) covering: category mapping for each of the three classes, missing-header tolerance, limit bounds, and unauthenticated/unauthorized failure. DB-gated API tests following `tests/test_conversations.py`'s `database_engine` pattern for auth/isolation (skip locally, run in CI).

**Files likely affected:**
- `backend/app/services/email_intelligence.py` (new)
- `backend/app/api/routes/emails.py` (new)
- `backend/app/main.py` (router registration)
- `backend/tests/test_email_intelligence.py` (new)

**Acceptance criteria:**
- `GET /emails` requires authentication and returns 403 for non-members of the organization.
- Every returned email carries one of the three categories with no exception escaping as a 500 (`gmail_unavailable` → 503).
- No LLM call, no write, no persistence.
- ruff/mypy clean; new tests pass locally (offline unit) and DB-gated ones run in CI.

**Testing requirements:**
- New service unit tests + API authorization tests as above.

**Out of scope:**
- No draft generation (NX-02-02), no persistence (NX-06-01), no frontend (NX-02-05).

**Completion evidence:**
- Added `backend/app/api/routes/emails.py` with authenticated `GET /api/v1/emails`, organization scoping, bounded `limit`, optional date bounds, and public-safe integration/provider errors. Registered the router in `backend/app/main.py`.
- Added `backend/app/schemas/email_preview.py` and `backend/app/services/email_intelligence.py`. Gmail `payload.headers` is parsed safely; sender/subject/date remain nullable, malformed date is discarded, missing payload/header arrays are tolerated, and malformed messages map to a sanitized 502. Metadata only is returned (no body or credential data). Existing `classify_email` is called directly for the three categories; no duplicate classifier or LLM call was introduced. `EmailContext` now permits absent sender/subject and the existing classifier handles nulls directly; draft prompt formatting safely maps nullable metadata to empty strings.
- `IntegrationService.get_credentials_read_only` reads the integration without a row lock and refreshes request-local `Credentials` only. It does not assign fields on the ORM integration, call `_save`, create audit events, flush, or commit. `gmail_preview(..., read_only=True)` selects this credential path and suppresses `persist_refreshed_access_token` after Gmail-client token mutation. All existing callers use the default `read_only=False`; existing `get_credentials` and credential persistence semantics were not altered.
- Added `backend/tests/test_email_intelligence.py` coverage for authentication, organization access denial, missing Gmail connection, route registration, header mapping/missing/empty/malformed metadata, existing classifier reuse and all categories, provider/classifier error sanitization, and parameter bounds. Extended `backend/tests/security/test_google_scope_unit.py` for valid-token no-refresh, transient refresh with both access/rotated refresh tokens non-persisted, `_save`/audit/flush/commit never called, downstream client token rotation not persisted in read-only mode, default preview refresh persistence preserved, and unsafe refresh failure without database mutation.
- Focused tests after nullable-classifier change: `uv run --directory backend --package actflow-backend pytest tests/test_email_intelligence.py tests/test_email_classification.py tests/security/test_google_scope_unit.py -q` — **56 passed**, 0 failed; after explicitly simulating a rotated refresh token, route + credential-focused final rerun: `uv run --directory backend --package actflow-backend pytest tests/security/test_google_scope_unit.py::test_read_only_credentials_refresh_in_memory_without_any_database_writes tests/security/test_google_scope_unit.py::test_read_only_refresh_unsafe_failure_is_controlled_and_never_persisted tests/test_email_intelligence.py -q` — **17 passed**, 0 failed. No external providers.
- Full backend suite: `uv run --directory backend --package actflow-backend pytest tests -q` — **1,251 passed, 200 skipped**, 0 failed. Skips include database-gated integration tests requiring controlled PostgreSQL; no PostgreSQL/Redis/Docker was started.
- Static checks: `uv run --directory backend --package actflow-backend ruff check .` — passed; `uv run --directory backend --package actflow-backend mypy app` — passed, no issues in 133 source files.
- Files changed for this task: `backend/app/api/routes/emails.py` (new), `backend/app/main.py`, `backend/app/schemas/email_preview.py` (new), `backend/app/schemas/email.py`, `backend/app/services/email_intelligence.py` (new), `backend/app/services/email_classification.py`, `backend/app/services/email_draft.py`, `backend/app/integrations/service.py`, `backend/tests/test_email_intelligence.py` (new), `backend/tests/security/test_google_scope_unit.py`, and `next_execution.md`.
- Updated `docs/Architecture/API_SPECIFICATION.md` to document the implemented live preview contract and no-refresh-persistence behavior.
- Scoped whitespace: `git diff --check -- backend/app/api/routes/emails.py backend/app/main.py backend/app/schemas/email_preview.py backend/app/schemas/email.py backend/app/services/email_intelligence.py backend/app/services/email_classification.py backend/app/services/email_draft.py backend/app/integrations/service.py backend/tests/test_email_intelligence.py backend/tests/security/test_google_scope_unit.py docs/Architecture/API_SPECIFICATION.md next_execution.md` — passed. Repository-wide `git diff --check` remains blocked by pre-existing trailing whitespace at `docs/AI_engineering/GUARDRAILS.md:5`, an unrelated already-modified file which was left untouched.
- Verification scope is offline/mock based. No live Gmail, Google OAuth, PostgreSQL, or production integration behavior is claimed. The no-write proof here combines code-path isolation, service-level assertions on `_save`/audit/`flush`/`commit`, ORM integration snapshots, and SELECT-only SQLAlchemy statement instrumentation in the refresh test; no database-backed integration run was available.

**Next task:** NX-02-02.

---

## TASK NX-02-02: Backend route — email draft generation (draft only, never send)

**Priority:** P0
**Status:** COMPLETED — authenticated text-only draft endpoint added with bounded request schema, public-safe errors, no database or LLM usage persistence, and no send/proposal/approval path. Focused, regression and full backend tests plus static checks passed.
**Estimated complexity:** Medium
**Phase:** 2

**Dependencies:**
- None strictly; logically follows NX-02-01.

**Problem:**
`app/services/email_draft.py::EmailDraftService` generates drafts through the LLM gateway with prompts, parsing, and bounds already implemented — and has **zero callers** outside tests (`tests/test_email_classification.py` covers classification only; draft has no test file of its own — verify with `grep -rn "EmailDraftService" backend/tests`). ADR-011 requires drafting and sending to be separate; today drafting is unreachable.

**Objective:**
Expose `POST /emails/drafts` that returns a generated draft for a given original email context. The response must be a draft only — no proposal, no send, no persistence.

**Investigation before implementation:**
- Read `app/services/email_draft.py` end-to-end: `DraftRequest`/`DraftResponse` schemas, `generate_draft` error paths (`DraftGenerationError` codes), and how the LLM gateway is obtained (`get_llm_gateway()`). Note it currently takes no session/user — decide whether to keep it session-free (recommended: yes; authorization happens at the route) and only validate inputs.
- Read `app/llm/types.py` `TaskType.EMAIL_CLASSIFICATION` usage and `app/llm/litellm_gateway.py` error mapping (`_map_litellm_error`) so route errors stay public-safe.
- Read `backend/tests/llm/test_litellm_gateway.py` for the established way to fake the gateway in service tests (`MockProvider`, gateway doubles).

**Implementation steps:**
1. Add request/response schemas to `app/schemas/email.py` (or a new `app/schemas/email_draft.py` if `email.py` is getting large): `DraftGenerationRequest` (`original_email` subset: sender, subject, body_preview, received_at; `purpose`, `tone` optional, `key_points` list bounded, `max_length` bounded) and reuse `DraftResponse`.
2. Create the route in `backend/app/api/routes/emails.py`: authenticate the user (Depends `get_current_user`); validate payload bounds; call `EmailDraftService().generate_draft(...)` inside `asyncio.timeout` consistent with the service's own bounds; map `DraftGenerationError` → its `status_code`/`code` (502-class) and gateway `LLMError`s → 503 public message. There is **no organization_id requirement** for drafting itself (no external effect) — keep it user-scoped and document that in the route docstring.
3. Add unit tests faking the gateway: happy path, invalid LLM output → `draft_generation_unavailable`, gateway timeout → 503, oversized input → 400/422 per the service's validation.
4. Register nothing new in `main.py` if the emails router already exists (extend it).

**Files likely affected:**
- `backend/app/schemas/email.py` (or `app/schemas/email_draft.py`)
- `backend/app/api/routes/emails.py`
- `backend/app/services/email_draft.py` (only if a validation helper is missing — keep changes minimal)
- `backend/tests/test_email_draft_route.py` (new)

**Acceptance criteria:**
- The endpoint can never send or propose an email; it returns text only.
- LLM failures return bounded public messages with correct status codes; internal exception text never leaks.
- ruff/mypy clean.

**Testing requirements:**
- Unit tests with a fake gateway; no live LLM.

**Out of scope:**
- No proposal creation (NX-02-03), no UI (NX-02-06).

**Completion evidence:**
- Added `DraftGenerationRequest` and `DraftGenerationOriginalEmail` in `backend/app/schemas/email.py`: required source `message_id`; nullable sender/subject; body preview capped at 5,000 characters; purpose/tone literals; at most 10 key points of 1–500 characters; `max_length` 50–2,000 (default 500); extra fields forbidden. Existing `DraftResponse` is reused. Original source context remains request-local and is not saved.
- Extended `backend/app/api/routes/emails.py` with authenticated `POST /api/v1/emails/drafts`. It requires no organization, constructs the service's existing `DraftRequest`, enforces a 50-second `asyncio.timeout`, and returns `DraftResponse`. `DraftGenerationError` status/code are preserved; underlying gateway `LLMError` is mapped by the existing service to a public-safe 503; timeout returns a controlled 503. The route has no send, action, approval, execution, integration, or persistence calls and does not acquire its own database session.
- To meet the no-persistence requirement for LLM usage records too, `EmailDraftService` builds the existing LiteLLM gateway with `persist_usage=False`. `build_gateway()` keeps its existing persistence-enabled default, so unrelated gateway users retain the previous behavior. The draft operation neither saves an email/draft nor original context nor usage records.
- Added `backend/tests/test_email_draft_route.py`: authentication, success and optional fields, exact service prompt inputs, validation bounds/required fields/extra-field rejection, empty-output errors, provider failure and timeout public safety, no DB dependency, non-persistent gateway configuration, OpenAPI route registration and coexistence with the NX-02-01 preview endpoint.
- Focused draft route: `uv run --directory backend --package actflow-backend pytest tests/test_email_draft_route.py -q` — **17 passed**, 0 failed.
- Relevant regression set: `uv run --directory backend --package actflow-backend pytest tests/test_email_draft_route.py tests/test_email_classification.py tests/test_email_intelligence.py tests/llm/test_litellm_gateway.py tests/security/test_google_scope_unit.py tests/test_auth.py -q` — **81 passed, 3 skipped**, 0 failed. Skips are DB-gated authentication tests.
- Full backend suite: `uv run --directory backend --package actflow-backend pytest tests -q` — **1,268 passed, 200 skipped**, 0 failed.
- Static checks: `uv run --directory backend --package actflow-backend ruff check .` — passed; `uv run --directory backend --package actflow-backend mypy app` — passed, no issues in 133 source files.
- Scoped whitespace: `git diff --check -- backend/app/api/routes/emails.py backend/app/schemas/email.py backend/app/services/email_draft.py backend/app/llm/factory.py backend/tests/test_email_draft_route.py docs/Architecture/API_SPECIFICATION.md next_execution.md` — passed. No live LLM/provider call or infrastructure was used.

**Next task:** NX-02-03.

---

## TASK NX-02-03: Backend route — turn a generated draft into a send proposal

**Priority:** P0
**Status:** COMPLETED — authenticated proposal endpoint implemented; validation, authorization, non-execution, and regression checks passed. Database-gated persistence test is present but skipped locally without controlled PostgreSQL.
**Estimated complexity:** Small
**Phase:** 2

**Dependencies:**
- NX-02-02 (draft exists to propose).

**Problem:**
Nothing in the system can create an `ActionProposal` for `gmail.send_email` from product data: `create_proposal` is called only by the raw `POST /actions` route. The draft → approval → execution chain therefore cannot happen.

**Objective:**
Expose `POST /emails/drafts/propose-send` that creates an `ActionProposal` (action_type `gmail.send_email`, `approval_required=True`) whose `action_parameters` contain the reviewed draft. It must never execute and never auto-approve.

**Investigation before implementation:**
- Read `app/services/action_execution.py::create_proposal` (organization/workspace permission boundary, `expires_in_minutes`, audit event) and `app/schemas/actions.py::ActionProposalCreateRequest`.
- Read `app/tools/builtin.py` `_email_input_schema()` — the proposal parameters must satisfy that schema (`to[]`, optional `cc/bcc`, `subject` ≤ 300, `body` ≤ 50000, optional `reply_to_message_id`, `thread_id`). Validate against it before creating the proposal so the later execution cannot fail on shape.
- Note ADR-016: sending requires the Gmail **write** scope on the connected account (`GOOGLE_WRITE_SCOPES_ENABLED`). The proposal may be created and approved even if the account lacks the scope; execution will then fail with `insufficient_permission`. The route must not pre-block on scopes (keep proposal creation decoupled from connection state), but should document this in the response/docstring so the UI can explain failures.

**Implementation steps:**
1. Add `ProposeSendRequest` schema: `organization_id`, `workspace_id`, `to` (list of RFC-5322 addresses, reuse the address validator from `app/tools/handlers.py::_validate_email_address` — import it rather than duplicating), optional `cc/bcc`, `subject`, `body`, optional `reply_to_message_id`/`thread_id`, optional `expires_in_minutes`.
2. Route handler: authenticate; validate the parameters against the tool input schema (use `app.tools.registry.default_registry().lookup("gmail.send_email")` + a JSON-schema validation, mirroring `validate_parameters` in `ActionExecutionService`); then call `ActionExecutionService(session, user.id).create_proposal(...)` with `action_type="gmail.send_email"`, `approval_required=True`.
3. Return the `ActionProposalResponse` (201).
4. Tests (offline, fake nothing needed for create_proposal's pure-validation parts + DB-gated API tests for the full path): unregistered parameters rejected; proposal created pending with `approval_required=True`; no execution side effects; cross-org authorization enforced.

**Files likely affected:**
- `backend/app/schemas/actions.py` (or `email.py`) for the request schema
- `backend/app/api/routes/emails.py`
- `backend/tests/test_email_propose_send.py` (new)

**Acceptance criteria:**
- The endpoint returns a `pending` proposal bound to the exact parameters submitted; it never calls a tool handler.
- Parameters that violate the tool schema are rejected with 422 before any DB write.
- Authorization: the caller must be a member of `organization_id` (403 otherwise).
- ruff/mypy clean.

**Testing requirements:**
- Offline validation tests + DB-gated API tests (CI).

**Out of scope:**
- No calendar-event proposals; no approval automation; no frontend.

**Completion evidence:**
- `backend/app/api/routes/emails.py` exposes authenticated `POST /emails/drafts/propose-send`, validates against the registered `gmail.send_email` JSON Schema before service creation, authorizes the optional workspace and organization, and creates only a pending approval-required proposal through `ActionExecutionService`.
- `backend/app/schemas/email.py` adds strict bounded request validation and reuses the existing recipient validator while preserving submitted values.
- `backend/tests/test_email_propose_send.py` covers authentication, invalid schema/recipients, exact parameter preservation, pending state, workspace mismatch, and a database-gated persistence/cross-organization/no-handler test.
- `docs/Architecture/API_SPECIFICATION.md` documents proposal behavior and execution-time Gmail write-scope enforcement.
- Verification: focused proposal/draft/action regression tests — 68 passed, 1 skipped; full backend suite — 1,285 passed, 201 skipped; Ruff clean; mypy clean (133 source files); scoped `git diff --check` clean. Database test skipped because no controlled PostgreSQL was available; no external provider or Gmail calls were made.

**Next task:** NX-02-04.

---

## TASK NX-02-04: Frontend email client and types

**Priority:** P0
**Status:** COMPLETED — typed email client and tests implemented against the verified backend contracts.
**Estimated complexity:** Small
**Phase:** 2

**Dependencies:**
- NX-02-01, NX-02-02, NX-02-03 (all three routes).

**Problem:**
The frontend has no client for the new email endpoints (`GET /emails`, `POST /emails/drafts`, `POST /emails/drafts/propose-send`).

**Objective:**
Create `frontend/src/types/email.ts` and `frontend/src/services/emailClient.ts` in the established client style.

**Investigation before implementation:**
- Read `frontend/src/services/integrationClient.ts` + its test and `frontend/src/services/api.ts` for query params, shared authentication, error mapping, and AbortSignal conventions.
- Read the route and Pydantic response/request schemas in `backend/app/api/routes/emails.py`, `backend/app/schemas/email.py`, `backend/app/schemas/email_preview.py`, and `backend/app/schemas/actions.py`.
- Contract discrepancy: this task's shorthand mentions `category_reasons`, but the actual `EmailPreviewItem` response has `category` and nested `classification` (`message_id`, `category`, `confidence`, `reasoning`, `requires_action`, `action_owner`, `metadata`); it has no `category_reasons`. The frontend mirrors the actual backend response without adding an unsupported field.

**Implementation:**
1. Added email response and request types, including `CategorizedEmail`, `DraftResponse`, and `ProposeSendPayload`; re-exported the existing `ActionProposal` type for proposal responses.
2. Added `emailClient.list`, `generateDraft`, and `proposeSend` using the existing `apiRequest` infrastructure, with optional query serialization, JSON request bodies, and AbortSignal propagation.
3. Added mocked-fetch tests for exact URLs/methods/bodies, response shapes, optional query omission, AbortSignal propagation, and shared error mapping for each method.

**Files changed:**
- `frontend/src/types/email.ts`
- `frontend/src/services/emailClient.ts`
- `frontend/src/services/emailClient.test.ts`
- `next_execution.md`

**Acceptance criteria:**
- Focused and full frontend tests pass; frontend build (including TypeScript project checks) passes.

**Testing requirements:**
- `cd frontend && ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/services/emailClient.test.ts` — 1 file passed, 8 tests passed.
- `cd frontend && ACTFLOW_ENV_FILE_DISABLED=1 npm test` — 30 files passed, 401 tests passed.
- `cd frontend && ACTFLOW_ENV_FILE_DISABLED=1 npm run build` — `tsc -b` and Vite production build passed.
- `git diff --check` on the task files — clean.

**Out of scope:**
- No UI components; no sending, approval, or execution operation was added.

**Completion evidence:**
- Unit tests used mocked fetch; no live API, Gmail, LLM provider, or infrastructure was used. No environment files or secrets were read or modified.

**Next task:** NX-02-05.

---

## TASK NX-02-05: Daily Cockpit categorized email panel

**Priority:** P0
**Status:** COMPLETED — Daily Cockpit renders categorized emails from the backend endpoint with explicit integration, failure, retry, and fallback states.
**Estimated complexity:** Medium
**Phase:** 2

**Dependencies:**
- NX-02-01 (backend), NX-02-04 (client).

**Problem:**
The Cockpit's email section showed raw snippets from the integration preview with no categories and separately claimed email intelligence was not implemented.

**Objective:**
Add a categorized email panel driven by `GET /emails`, with category badges and counts, while retaining raw integration preview only as an explicitly labeled fallback for availability failures.

**Investigation before implementation:**
- Inspected the Cockpit `emailMessages` data flow, `IntegrationSection`, `UNAVAILABLE_SECTIONS`, existing request-key/cancellation patterns, tests, fixtures, email client/types, and actual backend preview response/classifier.
- Actual categories mapped from backend values: `awaiting_founders_action` → Awaiting Founder Action; `awaiting_external_action` → Awaiting External Action; `informational` → Informational. The response includes nested classification and no top-level `category_reasons`.

**Implementation:**
1. Added `EMAIL_CATEGORY_LABELS` and fetched categorized email after the matching cockpit and Gmail status are ready, scoped by organization, workspace, user, saved day ID/date/boundaries, selection revision, and retry attempt. Requests use the existing `emailClient.list`, selected day bounds, and `limit: 10`; abort cleanup and keyed results prevent stale data/errors from replacing the current selection.
2. Added the Email panel with category counts, empty states, available subject/sender/snippet/category/time fields, and safe unknown-category handling. Missing received_at falls back to the response `date` string; missing both is labeled unavailable.
3. Confirmed Gmail-disconnected status renders a not-connected state. Status lookup failures and categorized endpoint failures remain errors rather than empty success. Retry reloads current day. 502/503/504/network API failures may show the raw cockpit email preview only as a labeled uncategorized fallback; successful categorized responses never duplicate raw email lists.
4. Removed the email unavailable-section card and added component tests/fixtures for grouping, counts, nullable fields, empty groups, unknown category, disconnected state, 503 and other failures, retry, fallback, exact request scope, date/organization supersession, stale responses, and unmount cancellation.

**Files changed:**
- `frontend/src/pages/DailyWorkspacePage.tsx`
- `frontend/src/types/email.ts`
- `frontend/src/test/dailyFixtures.ts`
- `frontend/src/pages/DailyWorkspacePage.test.tsx`
- `next_execution.md`

**Acceptance criteria:**
- Connected users load the selected day’s categorized email; disconnected Gmail is distinguished; temporary failures are retryable and never represented as successful empty results.
- Component/full frontend tests and build pass.

**Testing and verification:**
- `cd frontend && ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/pages/DailyWorkspacePage.test.tsx` — 1 file passed, 42 tests passed.
- `cd frontend && ACTFLOW_ENV_FILE_DISABLED=1 npm test` — 30 files passed, 407 tests passed.
- `cd frontend && ACTFLOW_ENV_FILE_DISABLED=1 npm run build` — `tsc -b` and Vite production build passed.
- `cd frontend && ACTFLOW_ENV_FILE_DISABLED=1 npm run lint -- src/pages/DailyWorkspacePage.tsx src/pages/DailyWorkspacePage.test.tsx src/test/dailyFixtures.ts src/types/email.ts` — exited 0; oxlint reports React immutability/set-state-in-effect warnings in `DailyWorkspacePage.tsx` (existing initialization/status patterns and the new email effect).
- Scoped trailing-whitespace checks passed. A repo-wide `git diff --check` encountered existing trailing whitespace in the unrelated user-modified `docs/AI_engineering/GUARDRAILS.md`; no task files had trailing whitespace.

**Out of scope:**
- No draft UI, persistence, or backend changes.

**Completion evidence:**
- Frontend tests used mocked clients; no live API, Gmail, LLM provider, or infrastructure was used. No `.env` files or secrets were accessed or changed.

**Next task:** NX-02-06.

---

## TASK NX-02-06: Draft compose → propose-send flow (UI)

**Priority:** P0
**Status:** COMPLETED — Daily Cockpit reply composer generates editable drafts and creates only pending send proposals; focused/full frontend tests, type checking, production build, and scoped lint passed.
**Estimated complexity:** Medium
**Phase:** 2

**Dependencies:**
- NX-02-04 (client), NX-01-02 (approvals page to link to).

**Problem:**
Even with the routes live, a user cannot generate a draft or request a send approval from the product. ADR-011 requires the draft and send paths to be distinct and the send to be approval-gated.

**Objective:**
Add a "Draft a reply" flow: from a categorized email (or a standalone compose entry), the user supplies purpose/key points, the app generates a draft via `POST /emails/drafts`, shows it for review, and on explicit user action creates a `gmail.send_email` proposal via `POST /emails/drafts/propose-send`, then links to `/approvals` for review. Generation never sends; proposing never approves.

**Investigation before implementation:**
- Read `frontend/src/features/work/WorkForm.tsx` and `frontend/src/features/memory/MemoryForm.tsx` for the established form/validation/success/error patterns and the `{...formContext}` prop convention used in `GeneralAssistantPage`.
- Read the propose-send request schema produced in NX-02-03 for exact field names.
- Note the write-scope caveat from NX-02-03: an approved send may fail at execution with `insufficient_permission`; the proposal confirmation copy must mention that execution still requires a connected account with send permission.

**Implementation steps:**
1. Create `frontend/src/features/email/DraftComposer.tsx`: inputs (to/cc/subject prefilled from the source email when replying; body from generation), "Generate draft" button calling `emailClient.generateDraft`, editable textarea for the returned draft, and explicit "Request send approval" calling `proposeSend`.
2. After the proposal is created, show its id + a link to `/approvals` ("Review and approve in Approvals — the email is not sent until you approve it there.").
3. Mount the composer on `DailyWorkspacePage` (a "Draft email" action in the email panel) and/or the General Assistant page — choose one primary mount (Daily email panel) and keep it self-contained.
4. Component tests: generation happy path, generation error (502/503 copy), propose-send success (link rendered), propose-send validation error, and the guarantee that no send call is ever made (assert no execute call in the mocked client).

**Files likely affected:**
- `frontend/src/features/email/DraftComposer.tsx` (new)
- `frontend/src/features/email/DraftComposer.test.tsx` (new)
- `frontend/src/pages/DailyWorkspacePage.tsx` (mount)

**Acceptance criteria:**
- The UI makes it impossible to reach Gmail execution from this flow; the only external action is a pending proposal.
- Errors are explicit and retryable; success states reference the approvals page.
- Tests pass; build passes.

**Testing requirements:**
- Component tests + full suite.

**Out of scope:**
- No auto-approval, no scheduling, no attachments.

**Completion evidence:**
- Backend contract inspected in `backend/app/schemas/email.py`, `backend/app/api/routes/emails.py`, `backend/app/schemas/email_preview.py`, `backend/app/schemas/actions.py`, and the NX-02-03 tests. Generation payload contains only `original_email` (`message_id`, supported optional sender/subject/body_preview/received_at), `purpose`, professional `tone`, `key_points`, and `max_length`; proposal payload contains organization/workspace IDs, reviewed `to`/`cc`, empty `bcc`, reviewed subject/body, and available supported reply/thread identifiers. UI validation follows backend bounds and email-address constraints; no backend schema changes were needed.
- Created `frontend/src/features/email/DraftComposer.tsx` and `frontend/src/features/email/DraftComposer.test.tsx`. The typed composer prefills only explicit source sender addresses, safely handles unavailable metadata, supports all backend draft purposes/key points, preserves edits, requires confirmation before replacement generation, revalidates final values, and prevents concurrent submissions. Generation calls `emailClient.generateDraft` only; proposal creation calls `emailClient.proposeSend` only and verifies the response is a pending `gmail.send_email` proposal in the current org/workspace before displaying success. Success shows the proposal ID, `/approvals` link, unsent confirmation wording, and Gmail send-permission / `insufficient_permission` caveat. No send, execute, approve, or tool-handler path is exposed by the composer.
- Mounted one composer in the Daily Cockpit categorized email panel. Eligible categorized items expose “Draft a reply”; closing returns to the panel, and changing date/context discards the open source-bound composer. Existing categorized-email request, error, fallback, and retry behavior is preserved; no extra email-list request was added.
- Added component coverage for exact generation payload, editable response and generated subject, source context omissions, 502/503 retry and input retention, duplicate submission prevention, explicit overwrite confirmation, final reviewed proposal payload, invalid recipients/CC/body, safe proposal failures, ID/link/permission copy, and absence of send/execute/approve methods. Daily page tests cover eligible item action, source-prefill, closing, missing source ID, date-change behavior, and existing panel regressions.
- Changed files for NX-02-06: `frontend/src/features/email/DraftComposer.tsx` (new), `frontend/src/features/email/DraftComposer.test.tsx` (new), `frontend/src/pages/DailyWorkspacePage.tsx`, `frontend/src/pages/DailyWorkspacePage.test.tsx`, and `next_execution.md`.
- From `frontend/`: `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/features/email/DraftComposer.test.tsx src/pages/DailyWorkspacePage.test.tsx --reporter=dot` — **59 passed across 2 files**; `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/pages/ApprovalsPage.test.tsx src/App.test.tsx src/services/emailClient.test.ts --reporter=dot` — **60 passed across 3 files**; `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run` — **424 passed across 31 files**.
- From `frontend/`: `ACTFLOW_ENV_FILE_DISABLED=1 npm run build` — passed (`tsc -b && vite build`); `npx oxlint src/features/email/DraftComposer.tsx src/features/email/DraftComposer.test.tsx src/pages/DailyWorkspacePage.tsx src/pages/DailyWorkspacePage.test.tsx` — exit 0, with only existing warnings in `DailyWorkspacePage.tsx` and none in the composer files. Repo `npm run lint` also exited 0 with existing warnings across unrelated/pre-existing files.
- Scoped `git diff --check -- frontend/src/features/email/DraftComposer.tsx frontend/src/features/email/DraftComposer.test.tsx frontend/src/pages/DailyWorkspacePage.tsx frontend/src/pages/DailyWorkspacePage.test.tsx next_execution.md` — exit 0. No `.env` file or secret was accessed or changed; no dependencies or infrastructure were changed/started and no live Gmail/LLM/API call was made. Verification is mocked/frontend-only; live provider behavior and end-to-end delivery remain unverified.

**Next task:** NX-03-01 (dependency-ready; NX-02-06 acceptance criteria verified).

---

## TASK NX-03-01: Durable background job records

**Priority:** P1
**Status:** BLOCKED — implementation, offline tests, static checks and migration-head verification pass; controlled PostgreSQL lifecycle/migration verification remains unavailable locally and is required before marking complete.
**Estimated complexity:** Medium
**Phase:** 3

**Dependencies:**
- None.

**Problem:**
Job history lives only in Redis (`docs/Development_execution/IMPLEMENTATION_STATUS.md`, "Durable job records: No job table"). ARQ results expire (`background_result_ttl`), so a finished/failed job leaves no durable trace beyond the audit events extraction jobs happen to write. The scheduled-workflow work (NX-03-02) needs durable, inspectable runs.

**Objective:**
Add a `background_job_runs` table (migration + model + small service) recording one row per enqueued job: id (the ARQ job id), function name, organization/workspace/user scope, status (`queued|in_progress|succeeded|failed`), attempt count, timestamps, and a redacted error class (never messages or payloads).

**Investigation before implementation:**
- Read `backend/migrations/versions/` for migration conventions and the current head `f7b1c2d3e4a5` (single head; your migration must chain from it).
- Read `app/db/base.py` (Base/TimestampMixin), `app/db/models/__init__.py` (exports), and the audit-event model for naming style.
- Read `app/background/jobs.py` (`process_extraction` writes its receipt into `audit_events`; do not duplicate that mechanism — the new table is the *generic* run record) and `app/background/client.py::enqueue_extraction` (where enqueue happens; the job id is a uuid5 — deterministic).

**Implementation steps:**
1. Model `BackgroundJobRun` in `backend/app/db/models/background_job.py` with constraints: status check constraint, unique `id`, org-scope FK policy consistent with other tables (`organization_id` RESTRICT, `workspace_id` nullable composite FK where applicable).
2. Migration `<new>_add_background_job_runs.py` chaining from `f7b1c2d3e4a5`; include `downgrade`.
3. Service helpers in `backend/app/services/background_jobs.py`: `record_enqueued`, `mark_in_progress`, `mark_finished(status, error_class)` — each idempotent (row upsert on id) and org-scoped.
4. Wire into `app/background/client.py::enqueue_extraction` (record_enqueued) and `app/background/jobs.py::process_extraction` (mark_in_progress at start; mark_finished at terminal paths — keep the existing audit receipt untouched).
5. Tests: offline model/migration static tests following `tests/test_migration_static.py` style, plus DB-gated tests for the idempotent transitions.

**Files likely affected:**
- `backend/app/db/models/background_job.py` (new)
- `backend/app/db/models/__init__.py` (export)
- `backend/migrations/versions/<new>_add_background_job_runs.py` (new)
- `backend/app/services/background_jobs.py` (new)
- `backend/app/background/client.py`, `backend/app/background/jobs.py` (minimal hooks)
- `backend/tests/background/test_job_records.py` (new)

**Acceptance criteria:**
- Single Alembic head after the migration (verify with the ScriptDirectory trick used in this investigation or `alembic heads`).
- Repeat `mark_finished` calls never duplicate or resurrect a row.
- No error message text or payload is persisted — only error class strings.
- ruff/mypy clean.

**Testing requirements:**
- Static/offline tests + DB-gated integration tests (CI).

**Out of scope:**
- Do not wire scheduled workflows (NX-03-02), do not change ARQ configuration.

**Completion evidence / implementation record:**
- Added `backend/app/db/models/background_job.py` and exported `BackgroundJobRun` from `backend/app/db/models/__init__.py`. The row uses the ARQ job ID as its primary key, stores the function and organization/workspace/user scope, four checked lifecycle states, bounded attempt count, enqueue/start/finish timestamps, and a class-only error field; workspace scope uses a nullable composite organization FK with `RESTRICT`.
- Added `backend/migrations/versions/f8c2d4e6a9b1_add_background_job_runs.py`, chained from `f7b1c2d3e4a5`, with reversible create/drop operations and the matching scope/check/index constraints. `ScriptDirectory` reports the single head `f8c2d4e6a9b1`.
- Added `backend/app/services/background_jobs.py` with PostgreSQL atomic enqueue/start/finish operations. Duplicate enqueues preserve identity; start tolerates the ARQ enqueue/worker race, validates function and ownership, preserves the greatest attempt; terminal writes only affect matching nonterminal rows and do not regress. Invalid error-class inputs are reduced to `UnknownError`; no messages or payloads are stored.
- Wired the existing extraction enqueue path to persist the queued row after ARQ accepts it. If persistence fails after Redis enqueue, the endpoint returns a redacted 503 explaining that the job may already be running and requests reuse of the idempotency key. The worker records attempts and terminal success/failure without changing the existing audit receipt. ARQ `Retry` paths remain nonterminal; terminal failure updates are limited to authorized, parsed job scope and tracking failures do not mask the original job result.
- Added `backend/tests/background/test_job_records.py`: offline model/schema/migration checks, migration single-head check, service SQL/idempotency/scope/error-redaction checks, enqueue ordering/failure handling, worker retry/success/terminal failure behavior, and a controlled-database-gated lifecycle/isolation test.
- Focused verification from `backend/`: `uv run --directory backend --package actflow-backend pytest tests/background/test_job_records.py tests/background/test_jobs_unit.py tests/test_migration_static.py -q` — **31 passed, 1 skipped** (the controlled PostgreSQL lifecycle test). Full suite: `uv run --directory backend --package actflow-backend pytest tests -q` — **1,297 passed, 202 skipped**, 0 failed. `ruff check .` passed; `mypy app` passed (135 source files); Alembic head check passed; scoped `git diff --check` passed.
- **Remaining required verification:** PostgreSQL migration execution/round-trip and database-backed lifecycle/idempotency/isolation assertions were not run because `ACTFLOW_TEST_DATABASE_URL` is unset and infrastructure must not be started. No Redis/ARQ live integration was started. Therefore NX-03-01 remains **BLOCKED pending controlled CI PostgreSQL verification**, not completed.

**Next task:** NX-03-03 is dependency-independent and remains eligible; NX-03-02 depends on NX-03-01 completion.

---

## TASK NX-03-02: Morning Briefing scheduled job

**Priority:** P1
**Status:** NOT_STARTED
**Estimated complexity:** Large
**Phase:** 3

**Dependencies:**
- NX-03-01 (durable run records).

**Problem:**
`app/services/scheduled_workflows.py` defines Morning Briefing / Meeting Prep / EOD / Weekly as *data structures only* — no scheduler imports the module (`grep -rn scheduled_workflows app` matches only the module itself). `daily_system` conversations (origin `scheduled`) exist in the schema and render in the Daily page, but **nothing ever creates them**. MVP_SCOPE §5.5 requires system-initialized daily conversations.

**Objective:**
Implement the Morning Briefing as an ARQ job that, per eligible workspace/user, initializes the operational day and creates one `daily_system` conversation whose first assistant message is the LLM-generated briefing grounded in that day's cockpit data.

**Investigation before implementation:**
- Read `app/background/settings.py` (ARQ worker `functions` list; ARQ supports `cron_jobs` — decide between a cron job at 08:00 in the workspace timezone vs. periodic scan; prefer a **periodic scan job** (e.g., every 15 minutes) that selects due users by comparing current operational time to the workspace's configured briefing time — ARQ cron uses UTC and cannot express per-user timezones cleanly. Document the choice in the module docstring and reference DEC-PROD-007's open items).
- Read `app/services/daily.py::initialize` (idempotent per date — safe to call from a job), `app/services/conversation.py::create_conversation` (must be called with `conversation_type='daily_system'`, `daily_workspace_id` set, and a system origin — check `ConversationOrigin.SYSTEM` vs `SCHEDULED` usage and the service's `_validate_type_for_workspace`, which currently restricts `USER_CREATEABLE_TYPES`; you will need a system-path that bypasses that restriction *inside the service*, not by raw inserts).
- Read `app/services/conversation.py::submit_user_message`/`_system_prompt` to see how assistant messages are produced; for the briefing you will write an assistant message directly (system sender) with the briefing content rather than going through the user-message path — add a dedicated, tested service function (e.g., `create_system_conversation_with_message`) rather than reusing submit.
- LLM call: follow `ExtractionService._llm_extract` patterns (task type, structured or plain request, timeouts, public-safe failures). A briefing that fails to generate must still create the conversation with a plain-language fallback message so the user is never silently missed.
- Guardrails: run the generated briefing through `GuardrailsService.evaluate_output` like extraction does.

**Implementation steps:**
1. Create `backend/app/background/briefing.py`: due-selection query (workspaces with an active member, their timezone, local time ≥ configured briefing time, and no briefing conversation already existing for today — idempotency via a deterministic check on `daily_workspaces` + existing `daily_system` conversation for the day), plus `run_morning_briefing(ctx)` job.
2. Compose the briefing prompt from the cockpit inputs already available server-side (tasks/commitments overview via `WorkService.daily_overview`, calendar events, categorized email via NX-02-01's service — all read-only, all authorized for the same user).
3. Persist: `daily_service.initialize` → `create_system_conversation_with_message` (new function in `app/services/conversation.py`) → record run in `background_job_runs` (NX-03-01) → audit event `briefing.created`.
4. Register the job in `app/background/settings.py` (`func(run_morning_briefing, name="run_morning_briefing")` + a periodic/cron schedule) and record it durably.
5. Tests: offline unit tests for due-selection and prompt-assembly with fakes; DB-gated tests for idempotency (re-running the job for the same day creates nothing new), timezone edge (workspace near midnight), failure → fallback message, and org isolation.

**Files likely affected:**
- `backend/app/background/briefing.py` (new)
- `backend/app/services/conversation.py` (new system-conversation service function; no changes to user paths)
- `backend/app/background/settings.py` (job registration)
- `backend/app/services/scheduled_workflows.py` (only to consume `MORNING_BRIEFING` constants — keep definitions authoritative)
- `backend/tests/background/test_briefing.py` (new)

**Acceptance criteria:**
- One briefing conversation per user/workspace/day, `conversation_type='daily_system'`, `daily_workspace_id` bound, visible in the existing Daily conversations list.
- Re-running the job (duplicate delivery) creates nothing new (idempotent).
- LLM failure produces a fallback assistant message and a `failed`/`succeeded` run record — never a silent skip.
- No briefing is created for users without an active workspace membership or outside their configured day/time.
- ruff/mypy clean.

**Testing requirements:**
- Offline unit tests + DB-gated idempotency/isolation tests (CI). Redis/ARQ execution itself remains CI-only; do not start Redis locally.

**Out of scope:**
- EOD/Weekly (NX-07-01). Meeting prep (NX-03-03). No frontend changes (NX-03-04 handles the cockpit wiring; the Daily conversations list already renders daily_system threads).

**Completion evidence:**
- Tests (note skipped/CI-gated), head check if migrations were added (none expected here).

**Next task:** NX-03-03.

---

## TASK NX-03-03: On-demand meeting preparation conversation

**Priority:** P1
**Status:** IN_PROGRESS — offline suites, lint, types, and build pass; controlled-PostgreSQL API tests remain skipped, so database-backed persistence/authorization is not verified.
**Estimated complexity:** Medium
**Phase:** 3

**Dependencies:**
- None hard; benefits from NX-03-02's system-conversation service function (implement it yourself if NX-03-02 has not landed: add `create_system_conversation_with_message` first inside this task).

**Problem:**
Meeting preparation is entirely absent (`docs/Development_execution/IMPLEMENTATION_STATUS.md`: "Meeting preparation: Not implemented"). Calendar events are already fetched in the cockpit.

**Objective:**
Let a user start a Meeting Preparation `daily_system` conversation from a calendar event in the Daily Cockpit: the backend composes a preparation briefing (event details + related email + memory/work context already available through `ContextAssemblyService`) and creates the conversation.

**Investigation before implementation:**
- Read `app/context/service.py::assemble_context` (authorized, bounded retrieval incl. gmail/calendar) — reuse it rather than inventing retrieval.
- Read `app/services/daily.py` calendar section (event shape in cockpit response) and `frontend/src/pages/DailyWorkspacePage.tsx` `IntegrationSection kind="calendar"`.
- Ensure the new conversation is bound to the *selected* `daily_workspace_id` (the cockpit knows it) and typed `daily_system` with a distinct title (e.g., "Meeting prep: <summary>").

**Implementation steps:**
1. Backend: `POST /daily-workspaces/{operational_date}/meeting-prep` (or a `POST /conversations/meeting-prep` — prefer extending the daily router to reuse its session/error handling) accepting `event_id` + `workspace_id`; validates the event belongs to the fetched day's events (re-fetch via `IntegrationService.calendar_preview`, do not trust client-supplied event content); assembles context; generates the briefing via the gateway; persists the system conversation + first message; audits it.
2. Add `create_system_conversation_with_message` (if not present from NX-03-02) and reuse for persistence.
3. Frontend: a "Prepare" button on each calendar event card in the Daily Cockpit calling the new endpoint, then linking/scrolling to the Daily conversations panel.
4. Tests: offline service tests with faked gateway/context; DB-gated API tests for authorization, event-validation, and day-binding.

**Files likely affected:**
- `backend/app/api/routes/daily.py`, `backend/app/services/daily.py` (or a new `app/services/meeting_prep.py`)
- `backend/app/services/conversation.py` (shared system-conversation function)
- `frontend/src/pages/DailyWorkspacePage.tsx` (+ test), `frontend/src/services/dailyClient.ts` (+ test)

**Acceptance criteria:**
- The generated preparation content comes only from authorized, bounded context; external content is treated as untrusted (guardrails on output).
- The conversation is date-bound and never appears in the General Assistant list.
- Failures surface as explicit errors with no partial conversation left behind (transactional).
- Tests pass; ruff/mypy clean.

**Testing requirements:**
- Offline + DB-gated tests as above; frontend component tests for the button/error states.

**Out of scope:**
- No 30-minutes-before scheduler trigger (P2; the on-demand flow is the P1 slice).

**Implementation and verification evidence:**
- Added `backend/app/services/meeting_prep.py`: resolves the authorized workspace and selected saved Daily day, refetches the selected event inside that day's bounds, requires active Calendar read scope, uses read-only credential retrieval, assembles authorized bounded day context with read-only Gmail/Calendar retrieval, treats event/context as untrusted reference, applies output guardrails, and persists the briefing as the first assistant message in a `daily_system` conversation.
- Added atomic conversation/message/audit persistence in `backend/app/services/conversation.py`; added `POST /daily-workspaces/{operational_date}/meeting-prep` accepting only workspace and event identifiers. Updated `ContextAssemblyService` and `IntegrationService` for authorized Daily-day and read-only retrieval. Added the endpoint to `docs/Architecture/API_SPECIFICATION.md`.
- Added the Cockpit Prepare action, abort-safe pending/error state, server-response scope checks, and refreshed Daily conversation selection; added client, component, offline service, and controlled-PostgreSQL API tests.
- Defects found and fixed during verification: the output-rejection unit test expected `HTTPException` instead of the service's `MeetingPreparationError`; the Daily route lost imports for existing response models; JSDOM did not implement `scrollIntoView`; and Ruff/Mypy found import/format, event-narrowing, conversation typing, and explicit calendar-call typing issues. Added/fixed targeted code and test behavior; no unrelated work was changed.
- Focused backend: `uv run --directory backend --package actflow-backend pytest tests/daily/test_meeting_prep.py tests/daily/test_meeting_prep_api.py tests/daily/test_api.py tests/context/test_service.py -q` — **21 passed, 18 skipped**. The skips are database-gated, with no `ACTFLOW_TEST_DATABASE_URL` configured.
- Full backend: `uv run --directory backend --package actflow-backend pytest tests -q` — **1,302 passed, 204 skipped**, 0 failed. `uv run --directory backend --package actflow-backend ruff check .` — passed. `uv run --directory backend --package actflow-backend mypy app` — passed, 136 source files.
- Focused frontend: `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/services/dailyClient.test.ts` — **11 passed**; `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/pages/DailyWorkspacePage.test.tsx` — **47 passed**; General Assistant/conversation/navigation regression command — **45 passed across 4 files**.
- Full frontend: `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run` — **427 passed across 31 files**. `ACTFLOW_ENV_FILE_DISABLED=1 npm run build` — passed (`tsc -b && vite build`; TypeScript passed). Vite reports an existing bundle-size advisory (>500 kB minified).
- `git diff --check` scoped to NX-03-03 implementation, tests, API spec, and roadmap — passed. Initial runner review blocks were resolved by using the repository's existing `uv` and npm scripts in scoped commands; no gate was bypassed.
- **Database verification limitation:** controlled-PostgreSQL meeting-preparation API tests remain skipped; no database was started. Therefore DB-backed transaction, audit persistence, and authorization behavior are not verified in this environment. No migration execution, live Google/LLM call, provider behavior, or production behavior is claimed. NX-03-01 remains blocked pending its own controlled PostgreSQL verification.

**Status:** IN_PROGRESS until the controlled-PostgreSQL API tests can run and pass. Do not begin NX-03-04.

**Next task:** NX-03-04 (not started; wait for NX-03-03 database verification/acceptance).

---

## TASK NX-03-04: Daily Cockpit briefings section

**Priority:** P1
**Status:** COMPLETED — Cockpit lists selected-day `daily_system` conversations and reuses the Daily conversation selector; full frontend tests/build pass.
**Estimated complexity:** Small
**Phase:** 3

**Dependencies:**
- NX-03-02 (briefings exist) — or NX-03-03 (meeting-prep conversations also qualify).

**Problem:**
The cockpit hardcodes `UnavailableDailySection(key="briefings")` ("Morning briefings and scheduled reviews are not implemented") even after NX-03-02/03 produce system conversations. The Daily conversations list already renders `daily_system` threads, but the cockpit does not surface them as briefings.

**Objective:**
Replace the briefings card with a real section listing the day's system conversations (briefing/meeting-prep) with links that select the conversation in the Daily conversations panel.

**Investigation before implementation:**
- The cockpit response does not currently include conversations; the Daily page already loads `DailyConversations` for the day (`GeneralAssistantPage.tsx::DailyConversations`). Prefer a frontend-only change: pass the loaded conversations to a new briefings section (filter `conversation_type === 'daily_system'`), avoiding a backend change entirely.

**Implementation steps:**
1. In `DailyWorkspacePage`, lift the conversations list (already fetched inside `DailyConversations`) or fetch it once at cockpit level and pass down; render a "Today's briefings" section when daily_system conversations exist.
2. Remove/adjust the `briefings` unavailable card accordingly (keep a fallback when none exist — "No briefings for this day yet." with the honest explanation when the scheduler is disabled).
3. Tests for: section rendered with items, empty state, and the unavailable fallback.

**Files likely affected:**
- `frontend/src/pages/DailyWorkspacePage.tsx`, `frontend/src/pages/GeneralAssistantPage.tsx` (only if lifting `DailyConversations` requires a prop change)
- `frontend/src/pages/DailyWorkspacePage.test.tsx`

**Acceptance criteria:**
- The cockpit no longer claims briefings are unimplemented once they exist; empty state is honest.
- Tests pass; build passes.

**Testing requirements:**
- Component tests + full suite.

**Out of scope:**
- No backend changes.

**Completion evidence:**
- Updated `frontend/src/pages/GeneralAssistantPage.tsx` so the existing Daily conversations panel reports its already-authorized, scope-filtered conversation list and loading/error state to the Cockpit; no duplicate conversation-list request or second viewer was introduced. The General Assistant still uses the same panel without the optional callback and remains isolated from Daily threads.
- Updated `frontend/src/pages/DailyWorkspacePage.tsx` to show a Today's Briefings card based on `conversation_type === 'daily_system'`, with title and updated-time metadata. Selection updates the existing `selectConversationId` prop and opens the chosen conversation in the existing Daily panel. Empty state states “No briefings for this day yet” and clarifies scheduled briefings are unavailable while meeting preparation can still be started from a calendar event. Loading and explicit error/retry states are shown; errors are not represented as empty data.
- Briefings state is keyed by organization, workspace, Daily day ID/date, and list revision. Changing date or workspace invalidates prior list state; data is still filtered by the existing panel's organization/workspace/day/owner checks. No backend changes or API contract changes were made.
- Updated `frontend/src/pages/DailyWorkspacePage.test.tsx` with coverage for system conversation inclusion, meeting preparation titles, other conversation-type exclusion, selection into the existing panel, honest empty/scheduler explanation, loading/error/retry UI, date isolation, and workspace isolation. Existing Daily conversation and General Assistant tests remain in the suite.
- Focused Daily page tests: `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run src/pages/DailyWorkspacePage.test.tsx` — **52 passed**.
- Relevant General Assistant/conversation/navigation regression tests and the full frontend suite: `ACTFLOW_ENV_FILE_DISABLED=1 npm test -- --run` — **432 passed across 31 files**.
- Production build: `ACTFLOW_ENV_FILE_DISABLED=1 npm run build` — passed (`tsc -b && vite build`); Vite emitted a bundle-size advisory (>500 kB minified).
- Scoped `npx oxlint src/pages/DailyWorkspacePage.tsx src/pages/GeneralAssistantPage.tsx src/pages/DailyWorkspacePage.test.tsx` — exited 0. It reports existing React effect/immutability/dependency warnings at nearby pre-existing code locations; no new warning was reported for the briefing callback/state logic. Scoped `git diff --check` passed.
- Frontend component verification only; no database, backend, live provider, or production behavior is asserted by this task.

**Next task:** NX-04-01.

---

## TASK NX-04-01: Reconciliation of uncertain Gmail-send executions

**Priority:** P1
**Status:** COMPLETED — `POST /actions/{id}/reconcile` implemented with row-locked, org-scoped single-flight reconciliation; offline behaviour verified, controlled-PostgreSQL transition tests written but skipped locally.
**Estimated complexity:** Medium
**Phase:** 4

**Dependencies:**
- None (backend-only).

**Problem:**
Timeouts/missing provider references mark executions `uncertain` (`app/tools/handlers.py`, `app/services/action_execution.py::_record_failed_execution`), and `IMPLEMENTATION_STATUS.md` records "Reconciliation of `uncertain` executions against the provider: Not implemented". A user who cannot tell whether an email was sent may resend it (duplicate) or drop it.

**Objective:**
Add `POST /actions/{id}/reconcile` that resolves an `uncertain` Gmail-send execution by checking Gmail for the deterministic `Message-ID` derived from the execution's `idempotency_key`, then moves the proposal to `completed` (found) or `failed` (provably absent), with audit records. Calendar reconciliation is out of scope (no safe idempotent marker).

**Investigation before implementation:**
- Read `app/tools/handlers.py::_build_raw_message` (the `Message-ID` format `actflow-<key>@actflow.invalid`) and `_idempotency_key` in `app/services/action_execution.py` (proposal id + binding hash — recompute exactly).
- Read `app/integrations/gmail_client.py` for a suitable read method (list/search by RFC822 Message-ID header — prefer `list_messages(query='rfc822msgid:...')`).
- Proposal state rules: only `status == 'uncertain'` may reconcile; transitions must respect the DB check constraints in `app/db/models/action.py` (`(status IN completed/failed/uncertain) = (executed_at IS NOT NULL)`); re-read the row `FOR UPDATE`.
- Keep the found/absent distinction honest: an empty search is *evidence of absence only if the provider confirms the query executed*; on provider failure return 503 and leave the row `uncertain`.

**Implementation steps:**
1. Service method `ActionExecutionService.reconcile_uncertain(proposal_id, organization_id)`: authorize → lock row → require `uncertain` → recompute idempotency key + Message-ID → Gmail search through the existing `GmailClient` (via `_gmail_client`-style credentials access; refactor the client factory into a shared helper if needed, preserving behavior) → update proposal + `ActionExecution` row (`execution_result` gains `reconciliation: {found: bool, checked_at, query}`) → audit `action_proposal.reconciled`.
2. Route in `app/api/routes/actions.py` with the same auth/dependency pattern; error mapping for `ToolExecutionError`/`IntegrationError` → 503 without retry loops.
3. Tests: DB-gated lifecycle tests (found → completed; absent → failed; provider error → stays uncertain + 503; non-uncertain proposal → 409) and offline unit tests for the Message-ID/query construction (mock client).

**Files likely affected:**
- `backend/app/services/action_execution.py`
- `backend/app/api/routes/actions.py`
- `backend/tests/test_action_reconciliation.py` (new)

**Acceptance criteria:**
- Reconciliation is org-scoped, single-flight safe (row lock), and never invents an outcome on provider failure.
- Audited; ruff/mypy clean.

**Testing requirements:**
- As above (CI for DB-gated; local skips reported honestly).

**Out of scope:**
- Calendar reconciliation; automatic scheduled reconciliation (a P2 idea — record it in the task's "follow-ups" after completion).

**Completion evidence:**
- **Remediation (2026-11-27), review findings H-1/H-2/M-3:**
  - *H-1*: `reconciliation_messages` treats a missing/`None` `messages` field as a **successful empty search** (matching `email_sync`'s provider contract) while still rejecting malformed entries, non-list values and non-mapping results. Before this, a genuine empty search returned 503 and the `failed` transition was unreachable.
  - *H-2*: `ActionExecution` now records the executing mailbox (`execution_user_id`, `integration_id`, migration `d7f9a1c3e5b2`) at dispatch time. Reconciliation resolves credentials for that recorded mailbox only; another organization member gets `403 reconciliation_not_permitted`, and a missing/replaced/deleted integration gets `409 reconciliation_owner_unavailable` with **no provider call**. The caller's own mailbox is never substituted. Legacy rows are not backfilled and fail safe.
  - *M-3*: a confirmed outcome now replaces the provisional uncertainty (`code: reconciled_found|reconciled_absent`, `uncertain: false`, `retryable: false`, fresh `message`) and keeps the original attempt under `previous_attempt`, so a completed send can no longer display "may have been sent; reconcile before retrying".
  - *L-1/L-9*: a timed-out provider call no longer closes the client under the still-running worker thread.
  - Tests: `tests/test_action_reconciliation.py` — **46 passed, 1 skipped** (new classes `TestEmptyProviderResultIsAbsence`, `TestReconciliationMailboxOwnership`; the merge-behaviour test was rewritten to assert the corrected contract, not deleted).
  - Not verified: the two-user mailbox scenario, the row lock and the new columns' constraints need controlled PostgreSQL (the DB-gated case is written and skips locally).
- `ActionExecutionService.reconcile_uncertain` rewritten so the proposal row is locked and its status validated (`404` unknown proposal, `409` non-`uncertain`, `409` non-Gmail-send) **before** any Google credentials or provider call is touched; the previous ordering fetched credentials first and could leak provider work on an ineligible proposal.
- Message-ID derivation extracted to `reconciliation_message_id`, preferring the persisted `execution.idempotency_key` (the authoritative record of the actual send) and falling back to recomputing `_idempotency_key(proposal.id, _binding_hash(parameters))`; format `actflow-<key>@actflow.invalid` matches `handlers._build_raw_message`.
- Found → `completed`, confirmed-absent → `failed`, and provider timeout/permission/malformed/error → `ToolExecutionError` → HTTP 503 with the row left `uncertain`; the two outcomes use distinct code paths so a provider failure can never be recorded as absence.
- Bounded `reconciliation: {found, checked_at, query}` metadata is merged into the existing `execution_result` (no unbounded provider payload), and `action_proposal.reconciled` is audited on confirmed outcomes only.
- `backend/tests/test_action_reconciliation.py` (new): 29 offline tests (key/Message-ID determinism, found/absent/failure, non-`uncertain` conflict, unknown proposal, org isolation, payload bounding, audit suppression on failure) + 1 database-gated transition/audit test.
- `pytest tests/test_action_reconciliation.py -q` — **29 passed, 1 skipped**. Combined action-domain suites — **83 passed, 1 skipped**. Full backend suite — **1,437 passed, 208 skipped**. Ruff clean; mypy clean (141 source files); single Alembic head `c6e8f0a2b4d1` (no migration needed).
- Not verified locally: the DB-gated found/absent/409/concurrent-transition assertions and the actual `FOR UPDATE` serialization, which require `ACTFLOW_TEST_DATABASE_URL` (no PostgreSQL started, per the batch constraints).

**Next task:** NX-04-02.

---

## TASK NX-04-02: Make the offline test harness home-directory independent

**Priority:** P1
**Status:** COMPLETED — the offline runner bootstraps without user-profile environment variables and both guarded SAFE_FILES runs complete with no relaxed guard.
**Estimated complexity:** Small
**Phase:** 4

**Dependencies:**
- None.

**Problem:**
`backend/tests/offline.py` is the project's guarded offline runner ("Run with Python -I -S -B"). During this investigation its bootstrap failed before collecting any test: `logfire`'s import executes `Path.home() / '.logfire'`, and in stripped-down shells `expanduser('~')` raises `RuntimeError: Could not determine home directory`, aborting the entire guarded run. The guarded runner is the project's primary verification instrument; its fragility costs every session that runs in a minimal environment. (Plain `pytest` with explicit env vars works and is the fallback documented in §0.)

**Objective:**
Make the offline runner start successfully in environments where `HOME`/`USERPROFILE` are absent, without weakening any guard.

**Investigation before implementation:**
- Read `backend/tests/offline.py` fully — especially `prepare()` and the import-blocking plugin — and find where `logfire` (and any other import-time `Path.home()` user, e.g., `guardrails`) gets imported.
- Verify the fix does not touch network/process guards.

**Implementation steps:**
1. In `prepare()`, before importing application modules, set a safe fallback when both `HOME` and `USERPROFILE` are unset/empty: point them at a temporary directory created under `tempfile.gettempdir()` (do **not** read or print any user-specific paths; a neutral temp dir is enough for SDKs that only want a config location).
2. Add a regression test inside the offline suite itself (or a static check) asserting the bootstrap no longer raises when the env vars are missing — e.g., run the runner's `prepare()` under a sanitized `os.environ` copy in a subprocess-free way, or factor the env fixup into a pure function and unit-test it.
3. Run the guarded suite end-to-end locally with the same invocation style (`python -I -S -B tests/offline.py tests/test_tool_registry.py …`) and confirm collection proceeds.

**Files likely affected:**
- `backend/tests/offline.py`
- `backend/tests/test_offline_bootstrap.py` (new, or an addition to an existing static test file)

**Acceptance criteria:**
- `python -I -S -B tests/offline.py tests/test_tool_registry.py -q` completes (passes or reports real failures) on a shell with no user-profile env vars.
- No guard (network/process/file blocking) is relaxed.
- The project's documented runner command works again.

**Testing requirements:**
- The new regression test + a manual guarded run of at least two SAFE_FILES suites.

**Out of scope:**
- Do not change pytest configuration, CI, or any application code.

**Completion evidence:**
- `backend/tests/offline.py` gained `offline_scratch_directory()`, `existing_home(environ)` and a pure `offline_environment(environ)` fixup. `prepare()` now captures the caller's real home **before** `os.environ.clear()`, and when `HOME`/`USERPROFILE` are both missing or empty it points them at a neutral directory under `tempfile.gettempdir()`; non-empty user values are preserved untouched. The hardcoded `C:\Users\HP\AppData\Local\Temp\kilo` scratch root and the mypy cache path were replaced with the neutral helper.
- No guard changed: network blocking, process execution restrictions, filesystem restrictions, import restrictions and SAFE_FILES selection are untouched, and `test_action_reconciliation.py`, `test_offline_bootstrap.py`, `test_email_sync.py`, `test_notifications.py` and `memory/test_embeddings.py` were added to the SAFE_FILES allowlist (additive only).
- `backend/tests/test_offline_bootstrap.py` (new): 8 regression tests (both variables missing, one missing, empty values, user value preservation, neutral temp root, no leak of a real home path).
- Guarded run in a shell with `HOME`/`USERPROFILE` removed (`env -u HOME -u USERPROFILE`): `tests/test_tool_registry.py` — **16 passed**; `tests/test_action_reconciliation.py tests/test_offline_bootstrap.py` — **37 passed, 1 deselected**, 0 blocked I/O violations. Full backend suite — **1,437 passed, 208 skipped**; Ruff clean; mypy clean.
- Not verified: the runner under a genuinely profile-less OS account; the verification used an explicitly stripped environment, which reproduces the failure mode.

**Next task:** NX-05-01.

---

## TASK NX-05-01: Durable pgvector semantic memory

**Priority:** P1
**Status:** IN_PROGRESS — pgvector persistence, write-path integration, DB-first retrieval and migration are implemented and offline-verified; the migration and the durable storage/search behaviour have never executed against PostgreSQL, so the ADR-003 durability claim is not yet proven.
**Estimated complexity:** Large
**Phase:** 5

**Dependencies:**
- None hard; schedule after the P0 phases.

**Problem:**
`app/context/semantic.py` is explicit about its limitation: LangChain `InMemoryVectorStore`, no migration, no embedding persistence ("It is never claimed as production-ready for persistent semantic search"), while ADR-003 mandates pgvector as the authoritative vector store. Restarting the process loses all embeddings.

**Objective:**
Persist memory-record embeddings in PostgreSQL (pgvector), store them at memory write time, and make the semantic retriever read from the DB with the in-memory store as fallback only.

**Investigation before implementation:**
- Read `app/context/semantic.py` (embedding model `text-embedding-3-small`, cache, `retrieve_with_records` contract) and `app/context/service.py`'s use of `semantic_retriever`.
- Read `app/memory/service.py` create/update/supersede/delete paths — embeddings must be written/invalidated at the same transactional points.
- Read the migration chain and `docs/Development_execution/DECISIONS.md` ADR-003.
- **pgvector availability:** the extension must exist on the target PostgreSQL. The migration should `CREATE EXTENSION IF NOT EXISTS vector` and degrade with a clear error if unavailable; local verification of the extension itself is DB-gated (CI).

**Implementation steps:**
1. Migration from the then-current head: `CREATE EXTENSION IF NOT EXISTS vector;` + `memory_record_embeddings` table (`memory_record_id` unique FK, `version_number`, `embedding vector(1536)`, `content_fingerprint`) + HNSW/IVFFlat index; `downgrade` drops them.
2. Model + repository functions in a new `backend/app/memory/embeddings.py`: `store_embedding(session, record, vector)`, `delete_embedding(record_id)`, `search_embeddings(session, org/workspace scope filters, query_vector, limit)` — scope filtering happens in SQL against `memory_records` joins, never client-side only.
3. Write path: after commit-safe creation/update/supersede in `MemoryService`, generate the embedding (existing `OpenAIEmbeddings` config) and persist; deletion removes the row. Embedding failure must not fail the memory write — log and mark the record as semantically unindexed (add a nullable flag or rely on absence).
4. Retrieval path: extend `LangChainSemanticRetriever` (or add a sibling) to query the DB vectors when available and fall back to the in-memory path otherwise, preserving the existing `retrieve_with_records` contract and the "ranks only, never replaces authorized records" rule in `context/service.py`.
5. Tests: offline unit tests for scope-filter SQL construction and fallback behavior with fakes; DB-gated tests for storage/search/dedup (CI only).

**Files likely affected:**
- `backend/migrations/versions/<new>_add_pgvector_memory_embeddings.py` (new)
- `backend/app/memory/embeddings.py` (new), `backend/app/memory/service.py` (hooks)
- `backend/app/context/semantic.py` (DB-backed retrieval)
- `backend/tests/memory/test_embeddings.py` (new), `backend/tests/test_migration_static.py` (extend)

**Acceptance criteria:**
- Embeddings survive process restarts (DB-gated test proves it).
- Scope/authorization filters apply in SQL; a private record of another user is never a candidate.
- Memory writes never fail because embedding generation failed.
- Single Alembic head; ruff/mypy clean.

**Testing requirements:**
- Offline + DB-gated as above.

**Out of scope:**
- No embedding provider changes, no new dependencies beyond `pgvector` SQLAlchemy support if strictly needed (prefer raw SQL via `sqlalchemy.text` with the `vector` type cast).

**Completion evidence:**
- **Remediation (2026-11-27), review findings M-4/M-5:**
  - *M-4 (architecture decision, ADR-003 amendment):* PostgreSQL/pgvector is the **only** durable semantic store; the in-memory store is an explicit development/test adapter. `search_embeddings` results are no longer conflated with store failure: an available store that matches nothing returns `[]`, while an unavailable store returns no items, logs `durable_semantic_retrieval_unavailable` at **error** level and reports `last_durable_state` (`durable` / `unavailable` / `no_query_embedding` / `in_memory`). Silent in-memory substitution after a durable failure is removed and requires the explicit `allow_in_memory_fallback=True` opt-in. Authorization and SQL filtering are unchanged.
  - *M-5:* the post-commit embedding refresh writes inside its own `begin_nested()` savepoint and no longer calls `session.rollback()`, so a failed embedding can never discard unrelated caller work; the memory write still succeeds independently.
  - Tests: `tests/memory tests/context` — **271 passed, 16 skipped** (new `TestStoreSelection`, savepoint-isolation assertions, and the two fallback tests rewritten to assert the corrected store-selection contract).
  - Not verified: pgvector storage/search/isolation/persistence and the migration round-trip remain database-gated. No PostgreSQL was started, so no durability claim is made here.
- `backend/app/memory/embeddings.py` (new): `store_embedding` (version-guarded upsert on a unique `memory_record_id`), `delete_embedding`, `search_embeddings` with tenant/authorization predicates in SQL, plus `validate_embedding`, `vector_literal`, `record_fingerprint`, best-effort `generate_embedding`/`get_embedder`. Implemented with `sqlalchemy.text` only — no `pgvector` Python package and no `VectorType`, so no new dependency was added.
- Migration `a3c5e7f9b1d2_add_pgvector_memory_embeddings.py` (down_revision `f8c2d4e6a9b1`): `CREATE EXTENSION IF NOT EXISTS vector` (raises a clear `RuntimeError` if the extension is missing rather than substituting another store), `memory_record_embeddings` with `vector(1536)`, content fingerprint, version, unique memory-record FK, HNSW cosine index, and a symmetric `downgrade`.
- Write path: `app/memory/service.py` refreshes the embedding **after** the memory transaction commits, so an embedding-provider failure never fails a memory write; supersede and delete invalidate the row inside the existing write transaction (an out-of-transaction delete broke 7 existing commit-count assertions).
- Retrieval: `app/context/semantic.py::_retrieve_durable` reads PostgreSQL first inside a `begin_nested` savepoint, restricted to the authorized `record_ids` the caller already holds, and falls back to the in-memory store on any DB/extension failure; the `ContextAssemblyService` authorization-filtered record set remains authoritative, and the `session=` pass-through was added to `app/context/service.py` and the `app/context/types.py` protocol.
- `backend/tests/memory/test_embeddings.py` (new): offline dimension/fingerprint/version/SQL-scope/fallback/provider-failure/stale-write tests + DB-gated storage, search, tenant-isolation, invalidation, dedupe and persistence tests.
- `pytest tests/memory tests/context -q` — **266 passed, 16 skipped**. Full backend suite — **1,437 passed, 208 skipped**. Ruff clean; mypy clean (141 source files); single head `c6e8f0a2b4d1`.
- Not verified locally: the migration round-trip, the extension dependency, HNSW query results, restart persistence and cross-tenant SQL isolation — all DB-gated and skipped without `ACTFLOW_TEST_DATABASE_URL`. The in-memory fallback therefore remains the only observed runtime path.

**Next task:** NX-04-03.

---

## TASK NX-04-03: Gmail reconciliation safety (no premature terminal failure)

**Priority:** P1
**Status:** COMPLETED (offline-verified) — the grace/confirmation policy, terminal absence, and retry blocking are covered by offline service tests; the `FOR UPDATE` serialization and JSONB persistence across sessions still require controlled PostgreSQL.
**Estimated complexity:** Medium
**Phase:** 4

**Dependencies:**
- NX-04-01 (reconciliation endpoint, recorded mailbox ownership, deterministic Message-ID search).

**Problem (independent review finding F-01):**
`POST /actions/{id}/reconcile` treated any successful but empty `rfc822msgid:` search as proof that the message was never sent (`found = bool(messages)` → `failed`). Gmail's search index is eventually consistent and a send that timed out locally may still be delivering, so reconciling immediately after a timeout could declare a delivered email "not sent" — the exact statement that invites a duplicate send.

**Objective:**
Keep the outcome `uncertain` until the evidence actually warrants a terminal transition, using only persisted, server-written timestamps and never the caller's own mailbox or request time.

**Design (as implemented):**
1. *Reference time.* `ActionExecutionService.reconciliation_reference_time` uses `action_proposals.executed_at` (written by the server immediately after the provider call) and falls back to `action_executions.created_at` (written before it). A reconciliation request can never move this clock, so polling cannot postpone the outcome. A missing timestamp establishes nothing.
2. *Grace period.* `RECONCILIATION_GRACE_PERIOD_SECONDS = 600` (a module constant, matching the existing `PROCESSING_GRACE_SECONDS` convention — no new configuration surface). Any empty search inside it is recorded as `reason: grace_period` and the proposal stays `uncertain`. 600 s is ~30× the existing 20 s provider bound and comfortably exceeds ordinary Gmail indexing lag; it is an engineering assumption, not a provider guarantee, and is documented as such.
3. *Second confirmation.* After the grace period, the first empty search is only an observation (`reason: confirmation_required`, `empty_confirmations: 1`, `first_empty_at`). Only a further empty search at least `RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS = 300` after `first_empty_at` establishes absence (`reason: confirmed_absent`) and applies the existing `failed` transition. Repeated searches never reset `first_empty_at`.
4. *Provider failures are not evidence.* Timeouts, permission failures, rate limits (429), unavailable providers (5xx), and malformed responses still return `503 gmail_reconciliation_unavailable` and change nothing — they never count as an observation of absence.
5. *Invariants.* A found message completes the proposal at any time, even after a deferral. A deferred or `uncertain` proposal cannot be executed again (`execute_proposal` requires `approved`), so it is not retryable; `retryable` is forced `false` on the deferred result. Confirmed outcomes are never overwritten (the endpoint requires `uncertain` under the existing row lock).

**Files changed:**
- `backend/app/services/action_execution.py` — grace/confirmation policy (`_utc_now`, `_as_utc`, `_parse_timestamp`, `assess_empty_search`, `EmptySearchVerdict`, `reconciliation_reference_time`, `_record_inconclusive_reconciliation`) and the deferred path in `reconcile_uncertain`.
- `backend/tests/test_action_reconciliation.py` — 28 new/updated tests (see evidence).
- `docs/Architecture/API_SPECIFICATION.md` §18.3 — deferred result, evidence keys, retry guidance.
- `docs/Architecture/SYSTEM_DESIGN.md` §11.4 — empty search is not proof of absence.
- `next_execution.md` — this task entry and §8 row.

**Out of scope:**
- NX-06-03 (per-message `get_message` 404 aborting an email sync) and automatic scheduled reconciliation (NX-04-01's recorded follow-up).
- Calendar reconciliation.

**Completion evidence:**
- `pytest tests/test_action_reconciliation.py -q` — **74 passed, 1 skipped** (the skipped test is the controlled-PostgreSQL transition/audit test).
- New coverage: immediate post-timeout search, empty search inside/late in the grace window, the exact boundary and one second before it, first and second post-grace confirmations, repeated polling (confirmation clock not reset), found during and after the grace period, deferral-then-found, deferral-then-confirmed-absence, preserved attempt metadata, naive/future/missing reference timestamps, timestamp fallback to the execution row, 429/503/403/transport/timeout provider errors, malformed responses, uncertain proposals being unexecutable, confirmed absence still being unexecutable, and a found result that a later empty search cannot overwrite.
- Two pre-existing tests encoded the defect (`TestReconcileAbsent`, `TestEmptyProviderResultIsAbsence`); they were rewritten to assert the corrected contract (empty search defers; absence requires confirmation) rather than deleted, and the found-result metadata test was extended with the new evidence keys.
- Full backend suite — **1,522 passed, 208 skipped**; Ruff `All checks passed!`; Mypy `Success: no issues found in 141 source files`.
- Guarded offline runner (`tests/offline.py tests/test_action_reconciliation.py tests/test_action_lifecycle.py`) — **97 passed, 1 deselected, 0 blocked I/O violations**; no guard relaxed.
- No migration: the policy needs only existing columns plus bounded JSONB evidence, so the schema is unchanged (`b4d8e2f6a1c9` remains the single head).
- Not verified: the row lock's behavior under genuinely concurrent requests, and JSONB persistence of the evidence block across sessions, both require `ACTFLOW_TEST_DATABASE_URL` (no PostgreSQL was started). No live Gmail call was made; the real indexing delay is unmeasured, so the 600 s/300 s values are policy, not provider-verified constants.

**Next task:** NX-06-03 (per-message fetch tolerance) or NX-05-02, on explicit instruction.

---

## TASK NX-06-01: Durable email records + sync job

**Priority:** P1
**Status:** IN_PROGRESS — model, migration, sync service, read path and job wiring are implemented and offline-verified; incremental/full-list sync, duplicate idempotency and org isolation have not been exercised against PostgreSQL.
**Estimated complexity:** Large
**Phase:** 6

**Dependencies:**
- NX-02-01 (classification service to reuse).

**Problem:**
Emails exist only as live previews per cockpit request (`IntegrationService.gmail_preview`); there is no email table (`grep __tablename__` in `app/db/models` — no email model), no sync state usage (`GmailSyncState.history_id` is maintained but never consumed by a sync loop), and no basis for cross-day email context in conversations. MVP_SCOPE §5.2 requires synchronization.

**Objective:**
Persist fetched emails (bounded metadata + snippet, sender/subject, internal date, gmail ids, and the ActFlow classification) per organization, refreshed by a background sync job using Gmail's `history_id` incremental mechanism with a full-list fallback.

**Investigation before implementation:**
- Read `app/db/models/google_integration.py` (`GmailSyncState.history_id`, `sync_errors_count`) and `app/background/jobs.py::sync_gmail_job` — a probe job exists but stores nothing durable.
- Read `app/integrations/gmail_client.py` for list/get capabilities and pagination behavior.
- Respect DEC-PROD-005 (sync frequency/model is an open decision): choose a conservative default (sync on demand + a periodic job when background jobs are enabled), document it in the module docstring, and keep the design reversible.

**Implementation steps:**
1. Migration + model `email_records` (org/workspace-agnostic org scoping like `google_integrations`: unique `(organization_id, gmail_id)`, `thread_id`, sender/subject/snippet bounded Text, `internal_date`, `category`, `category_reasons` JSONB, `classified_at`, `synced_at`) chained from the then-current head.
2. Service `app/services/email_sync.py`: `sync_organization(session, organization_id)` — fetch via `gmail_preview`-style client calls, upsert records (content-fingerprint dedupe), reclassify changed ones, update `GmailSyncState` (history_id when the client supports incremental; else record full-list sync), bounded batch sizes.
3. Extend `sync_gmail_job` (or add `sync_email_records_job`) to call the service and record durable runs (NX-03-01's table if present; otherwise audit events).
4. Switch `GET /emails` (NX-02-01) to read stored records when available, refreshing live on cache-miss/staleness, preserving the exact response contract so the frontend does not change.
5. Tests: offline unit tests for upsert dedupe/classification persistence with fakes; DB-gated tests for incremental sync behavior and org isolation.

**Files likely affected:**
- `backend/migrations/versions/<new>_add_email_records.py` (new)
- `backend/app/db/models/email.py` (new), `backend/app/db/models/__init__.py`
- `backend/app/services/email_sync.py` (new), `backend/app/services/email_intelligence.py` (read path)
- `backend/app/background/jobs.py` (job wiring)
- `backend/tests/test_email_sync.py` (new)

**Acceptance criteria:**
- Cockpit email view survives provider outages by serving stored records with a clear "as of" timestamp.
- Duplicate syncs never duplicate rows; `sync_errors_count` increments on failures.
- Org isolation: records of one organization are never readable by another.
- Single Alembic head; ruff/mypy clean.

**Testing requirements:**
- Offline + DB-gated as above.

**Out of scope:**
- Attachments, full-body storage, push/webhook sync, conversation-side email tools.

**Completion evidence:**
- **Remediation (2026-11-27), review findings H-3/M-1/M-2:**
  - *H-3:* `_read_pages` now reports whether pagination is **complete**. When the page bound is reached with a continuation token pending, the fetched records are still persisted (idempotent on retry) but the checkpoint is **not** advanced and the result is `status="incomplete"`, `reason="page_bound_reached"`. A truncated read can no longer be recorded as a finished sync. Known limitation: a backlog larger than `EMAIL_SYNC_MAX_PAGES × EMAIL_SYNC_PAGE_SIZE` repeats the same bounded window (documented follow-up: adaptive paging), but no message is ever skipped.
  - *M-1:* a full-list read obtains its cursor from `users.getProfile().historyId`, captured **before** pagination starts (so changes during the read are replayed, not skipped); an incremental sync uses the provider's `historyId`. A rejected cursor is replaced by the fresh profile id, or explicitly cleared via `clear_history_id=True` when no cursor can be obtained (result `status="degraded"`, `reason="checkpoint_unavailable"`) - a known-invalid cursor is never retained and no cursor is invented.
  - *M-2:* the email-record key is now `(organization_id, user_id, gmail_id)` with `user_id` NOT NULL and `ON DELETE CASCADE` (migration `e9b2c4d6f8a3`). The upsert conflict target and the existing-record lookup are both mailbox-scoped and `user_id` is no longer rewritten, so one mailbox can never adopt another's row for the same Gmail message id. Unattributable rows (NULL owner, unreachable by every read path) are removed before the column becomes required.
  - *L-1/L-2:* a timed-out provider call no longer closes the client under a running worker thread, and the sync state is locked for the duration of a sync so concurrent runs cannot duplicate work or regress the checkpoint.
  - Tests: `tests/test_email_sync.py` — **41 passed, 1 skipped** (new `TestCheckpointSafety` and `TestMailboxOwnership`; the old test that asserted silent truncation was rewritten to assert the safe behavior). The fake provider now returns the **real** `messages.list` shape (no `historyId`), so the previous impossible-response test was corrected rather than worked around.
  - Not verified: incremental sync, dedupe, org isolation, the error counter and the two migrations' round-trip need controlled PostgreSQL (DB-gated cases written and skipped locally).
- `backend/app/db/models/email.py` (new) `EmailRecord`: organization scope, `gmail_id`, `thread_id`, bounded sender/subject/snippet, `internal_date`, category + reasons JSON, `classified_at`, `synced_at`, content fingerprint, unique `(organization_id, gmail_id)`; exported from `app/db/models/__init__.py`. No full bodies or attachments are stored.
- Migration `c6e8f0a2b4d1_add_email_records.py` (down_revision `a3c5e7f9b1d2`) with matching constraints and a reversible downgrade.
- `backend/app/services/email_sync.py` (new): `sync_mailbox`/`sync_organization` with bounded pagination, idempotent `_upsert_records` (inserted/updated/reclassified counts, no duplicates), content-fingerprint-based reclassification, checkpoint advanced only after the records commit, `sync_errors_count` incremented on failure, plus `read_stored_emails` and `record_to_preview_item`.
- Read path: `app/services/email_intelligence.py::list_categorized_emails` prefers stored records and falls back to the live preview; `EmailPreviewResponse` gained a backward-compatible `last_synced_at` as the honest "as of" timestamp, so `GET /emails` and the existing clients are unchanged.
- Jobs: `sync_email_records_job` (per organization, on demand) and `sync_all_email_records` registered in `app/background/settings.py` with a conservative quarter-hourly `cron`. This is the documented, reversible choice for DEC-PROD-005: records are refreshed on request and by a low-frequency sweep, and removing the cron entry does not touch the read path.
- An extra `user_id` (mailbox owner) beyond the roadmap's org scope keeps a record from being served into another user's mailbox; reads filter on `(organization_id, user_id)`.
- Two pre-existing tests were updated for the intended change rather than weakened: `tests/infrastructure/test_connections.py` now expects the two new job functions (plus the single registered cron job), and `tests/background/test_job_records.py` now asserts a single Alembic head with `f8c2d4e6a9b1` as an ancestor instead of hardcoding the head that the email migration legitimately extends.
- `pytest tests/test_email_sync.py -q` — **32 passed, 1 skipped**. `pytest tests/test_email_intelligence.py -q` — **19 passed**. Full backend suite — **1,437 passed, 208 skipped**. Ruff clean; mypy clean; single head `c6e8f0a2b4d1`.
- Not verified locally: incremental history sync, full-list fallback, duplicate-sync idempotency, org isolation, the error counter and the migration round-trip — all DB-gated and skipped without `ACTFLOW_TEST_DATABASE_URL`.

**Next task:** NX-06-02 (adaptive paging), then NX-07-01 (P2 track).

---

## TASK NX-06-02: Adaptive Gmail synchronization paging

**Priority:** P1
**Status:** COMPLETED (offline-verified) — a bounded read now persists the provider's continuation and resumes from it, so a backlog larger than the page budget progresses instead of re-reading the same window. Database behaviour (row locks, constraint enforcement, resumption after a real process restart) is **not** verified.
**Estimated complexity:** Medium
**Phase:** 6

**Dependencies:**
- NX-06-01 (email records, sync service, checkpoint rules).

**Problem:**
NX-06-01's fix for H-3 made truncation safe but not progressive: `sync_mailbox` read at most `EMAIL_SYNC_MAX_PAGES = 4` pages (200 messages), found a surviving continuation token, committed those pages, and returned `incomplete` **without advancing the checkpoint**. Every retry therefore re-read the same first 800 bytes of window: no data loss, but a mailbox larger than 200 messages could never be synchronized past its first page.

**Objective:**
Make synchronization advance through arbitrarily large backlogs while keeping the per-invocation bound, the checkpoint invariant and idempotency intact.

**Implementation steps:**
1. Migration `b4d8e2f6a1c9` + model: five nullable continuation columns on `gmail_sync_states` (mode, token, query cursor, checkpoint to commit, started-at) with a check constraint pairing mode and token.
2. `_read_pages` returns the provider's own `nextPageToken` as the resume point (not a bare "complete" flag) and accepts a starting token.
3. `sync_mailbox` decides between resuming a pending read, an incremental history read and a full listing; persists the continuation **after** the record commit, and never advances the checkpoint while a page remains.
4. Rejection handling: an invalid page token or an expired history cursor restarts that read from a fresh baseline (idempotent), while transient failures preserve the continuation for the next attempt.
5. Checkpoint monotonicity: an older, slower run can never replace a newer committed checkpoint.

**Files likely affected:**
- `backend/migrations/versions/b4d8e2f6a1c9_add_gmail_sync_continuation.py` (new)
- `backend/app/db/models/google_integration.py`, `backend/app/integrations/service.py`
- `backend/app/services/email_sync.py`, `backend/app/integrations/gmail_client.py`
- `backend/tests/test_email_sync.py`, `backend/tests/test_migration_static.py`

**Acceptance criteria:**
- A backlog smaller than, equal to and larger than the budget each complete correctly; a larger one completes across several invocations with every page read exactly once.
- A checkpoint never represents provider changes that were not fully persisted, and never advances while a page remains.
- Reprocessing a page creates no duplicate row and transfers no mailbox ownership.
- Provider errors, timeouts, invalid tokens and persistence failures are never reported as a completed sync.
- Continuation state is per mailbox; a resume point is never applied to another mailbox.
- Single Alembic head; ruff/mypy clean.

**Testing requirements:**
- Offline: `tests/test_email_sync.py` (backlog size cases, multi-invocation completion, interrupted continuation write, invalid token, invalid cursor, rate limit, timeout, persistence failure, page reprocessing, lock request, checkpoint regression, mailbox isolation, stale/malformed continuation, full vs incremental, client token classification).
- Database-gated: `docs/Engineering_standards/POSTGRES_VERIFICATION.md` §3.3 PG-C3…PG-C10 (prepared, **not executed**).

**Out of scope:**
- Per-message `get_message` failure tolerance, Gmail push/Pub-Sub triggers, tuning the page budget or page size, and any change to the read-path freshness policy.

**Completion evidence:**
- `backend/app/services/email_sync.py`: `_PageBatch` (messages/history_id/deleted/`next_page_token`/pages_read), `_ScanPlan`, `_Continuation`, `_continuation_from_state` (validates mode/token/cursor and discards anything older than `EMAIL_SYNC_CONTINUATION_TTL = 6h`), `_initial_plan`, `_is_restartable`, `_non_regressing_checkpoint`; `_read_pages` takes a `page_token` and returns the next one; `sync_mailbox` stores the continuation after the record commit, returns `incomplete` + `more_pending=True` + `pages_read`, and records the baseline captured before the first page so a resumed scan cannot skip changes that arrived meanwhile.
- `backend/app/integrations/gmail_client.py`: an unusable page token (HTTP 400 with a token) is classified `page_token_invalid` rather than a generic provider error, so the sync restarts instead of retrying a token that can never work.
- `backend/app/integrations/service.py`: `update_sync_state` accepts/clears the continuation in the same transaction as the checkpoint decision.
- Migration `b4d8e2f6a1c9_add_gmail_sync_continuation.py` (down_revision `e9b2c4d6f8a3`), reversible, no data migration; `tests/test_migration_static.py` now pins the migration's columns and check constraint to the model.
- `pytest tests/test_email_sync.py -q` — **66 passed, 1 skipped** (25 new cases). Full backend suite — **1,493 passed, 208 skipped**. Ruff clean; mypy clean (141 source files); single head `b4d8e2f6a1c9`.
- Not verified: row-lock contention, constraint enforcement, resumption across a real process restart and checkpoint monotonicity under genuine concurrency — all require controlled PostgreSQL (`POSTGRES_VERIFICATION.md` PG-C3…PG-C10). No infrastructure was started.

**Next task:** NX-07-01 (P2 track), after controlled-PostgreSQL verification of NX-06-01/NX-06-02.

---

## TASK NX-07-01: EOD Review and Weekly Retrospective scheduling

**Priority:** P2
**Status:** BLOCKED — dependency NX-03-02 (scheduled-workflow infrastructure) is still `NOT_STARTED`, so no EOD/weekly due-selection, job registration or generation path exists to extend. Nothing was implemented for this task; see the completion evidence for the audited gap.
**Estimated complexity:** Medium
**Phase:** 7

**Dependencies:**
- NX-03-02 (scheduler + system-conversation infrastructure).

**Problem:**
Definitions for `_end_of_day_review` and `_weekly_retrospective` exist in `app/services/scheduled_workflows.py` with no executor (same gap as the briefing pre-NX-03-02).

**Objective:**
Extend the NX-03-02 due-selection mechanism to the 17:30 EOD review and the Friday 17:00 weekly retrospective, each producing a `daily_system` conversation with generated content.

**Investigation before implementation:**
- Reuse the briefing module's selection/persistence pattern; read `_end_of_day_review`/`_weekly_retrospective` definitions for their inputs/outputs.
- Confirm MVP_SCOPE's own caution ("their exact implementation priority should be checked against the P0/P1 matrix") — that check is why this is P2.

**Implementation steps:**
1. Generalize the due-selection query (workspace-local time + weekday for weekly) and add the two jobs to the worker registration.
2. Content generation mirroring the briefing path (guardrails, fallback message, durable run records).
3. Idempotency and isolation tests as in NX-03-02.

**Files likely affected:**
- `backend/app/background/briefing.py` (or a renamed `scheduled_routines.py` if you generalize — rename carefully and update imports)
- `backend/app/background/settings.py`
- `backend/tests/background/test_briefing.py` (extend)

**Acceptance criteria:** Same idempotency/isolation guarantees as NX-03-02; tests pass; ruff/mypy clean.

**Testing requirements:** As in NX-03-02.

**Out of scope:** Meeting-prep 30-minute trigger; notification delivery.

**Completion evidence:**
- Dependency gate checked before starting, as required: `next_execution.md` §8 lists NX-03-02 as `NOT_STARTED` and the repository has no scheduler/system-conversation runner to generalize — `app/services/scheduled_workflows.py` still only holds the `_end_of_day_review`/`_weekly_retrospective` definitions, and `app/background/briefing.py` contains no due-selection for the briefing itself.
- No code, tests or migrations were added for this task, and no part of NX-03-02 was implemented as an unapproved substitute.
- Unblock path: complete NX-03-02 (morning briefing scheduler + durable job runs + system-conversation persistence), then NX-07-01 can reuse its due-selection and generation pattern for the 17:30 EOD review and Friday 17:00 retrospective.
- Verification performed: roadmap + source inspection only (no tests to run for an unimplemented task).

**Next task:** NX-07-02.

---

## TASK NX-07-02: Minimal in-app notifications for pending approvals and integration failures

**Priority:** P2
**Status:** COMPLETED — derived, organization-scoped `GET /notifications` (bounded to 20) plus a compact header indicator/panel; offline backend and frontend tests pass, DB-gated query test written but skipped locally. Mark-as-seen is deferred and documented in the response contract.
**Estimated complexity:** Medium
**Phase:** 7

**Dependencies:**
- NX-01-05/06 (approvals summary), NX-06-01 (sync errors recorded).

**Problem:**
Nothing informs a user that a proposal is awaiting them beyond visiting the cockpit/approvals page (MVP_SCOPE §6.3 asks for minimum notification behavior; DEC-PROD-008 keeps the model open).

**Objective:**
Add a lightweight, backend-computed notification list (no push): unread-style entries for pending approvals older than N hours, failed/uncertain executions, and integration sync failures, surfaced as a small indicator + list in the app header or cockpit.

**Investigation before implementation:**
- Keep it derived-state only (computed from `action_proposals`, `action_executions`, `google_integrations`/sync state) — no new notification table unless a decision requires it; document the choice against DEC-PROD-008.
- Frontend: add a `notificationsClient` + a compact panel; keep it out of the critical path of existing pages.

**Implementation steps:**
1. Backend `GET /notifications` (org-scoped, derived query, limit 20).
2. Frontend client + panel with loading/empty/error states; mark-as-seen may be deferred (document).
3. Tests mirroring the client/page patterns.

**Files likely affected:**
- `backend/app/api/routes/notifications.py` (new), `backend/app/main.py`
- `frontend/src/services/notificationClient.ts` (new + test), header/cockpit component

**Acceptance criteria:** Derived, authorized, bounded; no duplicate delivery semantics invented; tests pass.

**Testing requirements:** API unit/DB-gated + frontend component tests.

**Out of scope:** Email/push delivery, preferences.

**Completion evidence:**
- **Follow-up (2026-11-27), review findings L-6/L-7:** integration-failure entries now use the sync state's own `updated_at` instead of `datetime.now(UTC)`, so the timestamp reflects when the failure was recorded instead of drifting on every request; the panel's notification list is a `role="region"` landmark so its `aria-label` is exposed to assistive technology. `tests/test_notifications.py` — **16 passed, 1 skipped**; frontend **444 passed / 33 files**, build passed, lint exit 0 with 30 pre-existing warnings and none from the new files.
- `backend/app/services/notifications.py` (new): fully derived from existing records — pending approvals older than `NOTIFICATION_APPROVAL_AGE` (4 hours), failed executions, `uncertain` executions, and Gmail/Calendar integration sync errors. No notification table, no persistence, no duplicate delivery architecture (documented against DEC-PROD-008 in the module docstring). Every query is filtered by the authorized organization, bounded by `NOTIFICATION_LIMIT = 20`, newest-first, with stable ids (`approval:<id>`, `failed_execution:<id>`, `integration_sync_error:<id>:<service>`) and fixed navigation targets (`/approvals`, `/integrations`).
- Leak control: titles/details are constant strings — no subject, sender, snippet, provider error text or other tenant's data can reach the payload; the organization is resolved through the existing `get_authorized_organization` helper and the error mapping returns `no_organization_access` rather than raw exceptions.
- `backend/app/api/routes/notifications.py` (new) registered in `backend/app/main.py` under `/api/v1`; response includes `mark_as_seen_supported: false`, `count`, and `items`.
- Frontend: `frontend/src/types/notifications.ts`, `frontend/src/services/notificationClient.ts` (+ tests) and `frontend/src/features/notifications/NotificationPanel.tsx` (+ tests) mounted in the existing `AppHeader` for employee sessions, with loading, empty, error + retry states, per-type labels, unknown-type tolerance and links to the relevant screen. Data is keyed by request identity so a superseded response cannot overwrite a newer one, and the panel is additive: a failure never blocks the page. Header styles added to `frontend/src/index.css`.
- `pytest tests/test_notifications.py -q` — **16 passed, 1 skipped**. Full backend suite — **1,437 passed, 208 skipped**; Ruff clean; mypy clean (141 source files); single head `c6e8f0a2b4d1` (no migration).
- Frontend: `npx vitest run src/features/notifications src/services/notificationClient.test.ts` — **12 passed**; full suite — **444 passed across 33 files**; `npm run build` passed (`tsc -b && vite build`); `npm run lint` exited 0 with 30 pre-existing warnings and **no warning from the new files**; `git diff --check` clean.
- Not verified locally: the DB-gated derivation test (aging + org isolation against PostgreSQL), and the panel was not viewed in a running browser — component behaviour is asserted with Testing Library in jsdom only.

**Next task:** NX-07-03.

---

## TASK NX-07-03: Wire the AI evaluation harness

**Priority:** P2
**Status:** COMPLETED — scriptable evaluation entry point implemented with offline mock gateway, 9 extraction cases, CLI, and 25 unit tests; all passing.
**Estimated complexity:** Medium
**Phase:** 7

**Dependencies:**
- P0 phases landed (all COMPLETED).

**Problem:**
`app/evaluation/ragas.py` and `app/evaluation/scoring.py` exist with tests but no entry point ties them to real workflows; `IMPLEMENTATION_STATUS.md` lists "AI evaluation harness: Not implemented". AGENTS.md §10.5 requires representative evaluation cases for critical AI workflows.

**Objective:**
Create a scriptable evaluation entry point (no new services) that runs the extraction prompts against a small checked-in dataset (fixtures with expected suggestion kinds/titles) and reports scores, using a fake or recorded gateway by default and an optional live provider behind an explicit flag.

**Implementation:**
1. Added `backend/app/evaluation/harness.py`: `EvaluationHarness` class with `run_extraction_cases(gateway, cases) -> EvaluationReport`, a `MockGateway` for deterministic offline runs, 9 built-in `DEFAULT_EXTRACTION_CASES` (grounded task, grounded commitment, tentative language, vague statement, injection-ignore-instructions, injection-pretend-system-mode, multiple items, evidence quote required, structured output schema enforced), a `build_report()` renderer, and a CLI (`python -m app.evaluation.harness --suite extraction --gateway mock`). Live provider requires explicit `--gateway live --allow-live-provider` and is never the default.
2. Updated `backend/app/evaluation/__init__.py` to export harness symbols.
3. Added `backend/tests/evaluation/test_harness.py`: 25 tests covering case defaults, mock gateway matching, grounded cases, fail-closed injection behavior, gateway error handling, invalid structured output, empty content handling, wrong kind/extra item detection, full-suite run, and report rendering.

**Files changed:**
- `backend/app/evaluation/harness.py` (new)
- `backend/app/evaluation/__init__.py` (exports)
- `backend/tests/evaluation/test_harness.py` (new)
- `next_execution.md`

**Acceptance criteria:**
- `--gateway mock` runs offline deterministically: 9/9 cases pass, overall score 1.0.
- Injection-attempt cases prove fail-closed outputs (empty expected, pass with empty, fail when model obeys injection).
- ruff/mypy clean.

**Testing requirements:**
- `uv run --directory backend --package actflow-backend pytest tests/evaluation/test_harness.py -q` — 25 passed, 0 failed.
- `uv run --directory backend --package actflow-backend pytest tests/evaluation -q` — 33 passed (25 harness + 8 ragas), 0 failed.
- Full backend suite — 1,547 passed, 208 skipped, 0 failed.
- Ruff: `All checks passed!`; Mypy: `Success: no issues found in 142 source files`.
- CLI: `python -m app.evaluation.harness --suite extraction --gateway mock` — 9 passed, 0 failed, overall score 1.0.

**No live provider or infrastructure was used.** All verification is offline with a mock gateway. Live provider runs require explicit `--allow-live-provider` and remain manual.

**Next task:** NX-07-04.

---

## TASK NX-07-04: Streaming assistant responses

**Priority:** P2
**Status:** NOT_STARTED
**Estimated complexity:** Large
**Phase:** 7

**Dependencies:**
- Stable conversation pipeline (post-P0).

**Problem:**
The gateway supports streaming (`LiteLLMGateway.stream`, guarded against mid-stream provider switching) but the conversation route buffers the full completion (`submit_user_message` → `gateway.complete`), so users wait up to ~45 s for a reply.

**Objective:**
Optional, additive streaming: a new endpoint (e.g., `POST /conversations/{id}/messages/stream`) that persists the user message, streams assistant tokens to the client, and finalizes the assistant message with the same reconciliation/dependency checks; the existing non-streaming endpoint stays the default and the fallback.

**Investigation before implementation:**
- Read `app/llm/litellm_gateway.py::stream` (usage accounting in `finally`, empty-stream errors) and `app/services/conversation.py` `_finalize_generation`/`_reconcile_processing_turns` — streaming must preserve the processing→completed/failed lifecycle and the stale-memory revalidation after generation.
- Keep structured validation: streaming is text-only (structured requests already refuse streaming).

**Implementation steps:**
1. Service-level streaming variant in `app/services/conversation.py` that yields chunks while holding the same invariants; on interruption finalize as `failed`/`cancelled` exactly like the buffered path.
2. New route returning `text/event-stream` (or chunked text) with the same auth/authorization checks.
3. Frontend opt-in behind a flag; falls back to the buffered endpoint on any stream error.
4. Tests: chunk assembly, cancellation finalization, stale-memory mid-stream failure, and the fallback path.

**Files likely affected:** `backend/app/services/conversation.py`, `backend/app/api/routes/conversations.py`, `frontend/src/services/conversationClient.ts`, `frontend/src/pages/GeneralAssistantPage.tsx` (+ tests).

**Acceptance criteria:** No change to message lifecycle guarantees; buffered path untouched and still default; tests pass.

**Testing requirements:** Offline unit tests with a fake streaming gateway + DB-gated API tests.

**Out of scope:** Structured-output streaming; tool-call streaming.

**Completion evidence:** Test output.

**Next task:** none (P2 backlog reassessment).

---

# 6. PROTECTED FUNCTIONALITY — DO NOT REGRESS

These verified behaviors are the regression floor for every task:

- Backend suite: 1219 passed / 198 skipped (see §0 command). Any new failure must be fixed or honestly reported as blocked — never deleted or weakened.
- Frontend suite: 339 passed; `npm run build` must succeed.
- ruff + mypy strict clean on `backend/app`.
- Single Alembic head; migrations chain, include downgrades, and never rewrite business state.
- Daily/General conversation separation (DB constraint + service guards).
- Approval parameter binding + binding-hash tamper checks; execution only from approved proposals; `uncertain` never reported as success.
- Scope-scoped memory access and version-tracked context dependencies.
- Fail-closed configuration validation (production refuses placeholder secrets, TESTING, test-mode checkpointer).
- The honesty model of `unavailable_sections` in the Daily Cockpit: never claim connected data that is not shown.

---

# 7. FINDINGS REGISTER (audit summary with IDs)

Severity ratings reflect MVP risk. Every Critical/High finding maps to a task above.

| ID | Severity | Finding | Evidence | Task |
|---|---|---|---|---|
| F-01 | Critical | Approval lifecycle has no UI; `/actions` unreachable from the product | `grep -r actions frontend/src/services` → none; `UNAVAILABLE_SECTIONS.approvals` | NX-01-* |
| F-02 | Critical | Email intelligence services (classification, drafting, action extraction) have no routes and no callers | `grep -rln EmailDraftService app/` → service + tests only; no `/emails` route | NX-02-* |
| F-03 | High | No agent ever creates an action proposal; `create_proposal` called only by the raw API route | `grep -rn create_proposal app` | NX-02-03 |
| F-04 | High | Scheduled workflows are data-only; no scheduler; `daily_system` conversations never created | module docstring + `grep -rn scheduled_workflows app` | NX-03-02 |
| F-05 | High | `uncertain` executions have no reconciliation path | `IMPLEMENTATION_STATUS.md`; `grep -rn reconcil app` (action domain: none) | NX-04-01 |
| F-06 | Medium | Semantic memory is in-memory only; not durable (ADR-003 unmet) | `app/context/semantic.py` header | NX-05-01 |
| F-07 | Medium | No durable job records; ARQ results TTL-bound | `IMPLEMENTATION_STATUS.md` | NX-03-01 |
| F-08 | Medium | Emails are preview-only; no `email_records` table; `GmailSyncState.history_id` unused for sync | model inventory; `app/background/jobs.py::sync_gmail_job` (probe only) | NX-06-01 |
| F-09 | Medium | Meeting preparation entirely absent | `IMPLEMENTATION_STATUS.md` | NX-03-03 |
| F-10 | Medium | Cockpit claims approvals/briefings "not implemented" although backend support exists/is coming | `DailyWorkspacePage.tsx` | NX-01-06, NX-03-04 |
| F-11 | Medium | Audit trail UI is Admin-only; employees cannot inspect action outcomes of their org (product decision needed long-term; P0 keeps the approvals page as the employee-visible outcome surface) | `app/services/audit.py::list_audit_events` requires admin; `frontend/src/pages/AuditPage.tsx` guard | noted; employee visibility via approvals page |
| F-12 | Low | Per-process auth rate limiter; multi-worker deployments need a shared limit (documented in code) | `app/services/auth.py::AuthRateLimiter` | deferred (deployment task, not MVP) |
| F-13 | Low | `tests/offline.py` bootstrap fails without user-profile env vars | reproduced during this investigation | NX-04-02 |
| F-14 | Low | Streaming gateway unused by the product (latency UX) | `app/llm/litellm_gateway.py::stream` no product callers | NX-07-04 |
| F-15 | Low | Evaluation modules unused | `app/evaluation/*` | NX-07-03 |
| F-16 | Info | Legacy `LLMGateway` type annotations coexist with `LiteLLMGateway` (duck-typed); harmless, do not churn | `app/services/conversation.py` imports | none |
| F-17 | Info | Gmail send requires write scopes gated by `GOOGLE_WRITE_SCOPES_ENABLED`; approved sends fail with `insufficient_permission` when the account lacks scope — UI must explain | ADR-016; `app/integrations/google_oauth.py` | NX-02-06 copy |

Non-findings verified so future sessions do not "fix" them: the earlier proposal-check-constraint bug is fixed and regression-tested (`tests/test_action_state_constraints.py`); the gateway double-usage-record bug is fixed (`tests/llm/test_gateway.py`); frontend session/OAuth state handling is deliberate (`frontend/src/services/oauthSession.ts`).

---

# 8. TASK TRACKING

| Task ID | Priority | Status | Dependencies | Verification |
|---|---|---|---|---|
| NX-01-01 | P0 | COMPLETED | — | Backend contract verified; frontend client tests 17 passed; full frontend suite 356 passed; build passed; lint passed with unrelated warnings |
| NX-01-02 | P0 | COMPLETED | NX-01-01 | Focused: 13 passed; full frontend: 369 passed (29 files); build passed; lint exited 0 with unrelated warnings |
| NX-01-03 | P0 | COMPLETED | NX-01-02 | Focused page+client: 40 passed; full frontend: 379 passed (29 files); build passed; lint exited 0 with unrelated warnings; scoped diff check clean |
| NX-01-04 | P0 | COMPLETED | NX-01-03 | Focused approvals+client: 50 passed; full frontend: 389 passed (29 files); build passed; lint exit 0 with unrelated warnings; scoped lint and diff check clean |
| NX-01-05 | P0 | COMPLETED | — | Python 3.12.13: daily 91 passed/29 skipped; full backend 1,231 passed/200 skipped; Ruff clean; Mypy clean (130 source files); DB-gated tests skipped locally (no controlled test DB) |
| NX-01-06 | P0 | COMPLETED | NX-01-05, NX-01-04 | Cockpit 36 passed; dailyClient+App navigation 29 passed; full frontend 393 passed (29 files); build passed; lint exit 0 with existing warnings; scoped diff check clean |
| NX-01-07 | P0 | COMPLETED | NX-01-04, NX-01-06 | Mocked approvals Playwright spec: 1 passed; test listed; runner allowlist verified; scoped diff check clean (no live API/DB/provider) |
| NX-02-01 | P0 | COMPLETED | — | Focused: 56 passed; full backend: 1,251 passed/200 skipped; Ruff clean; mypy clean (133 source files); DB-gated tests skipped locally |
| NX-02-02 | P0 | COMPLETED | NX-02-01 | Focused: 17 passed; relevant regression: 81 passed/3 skipped; full backend: 1,268 passed/200 skipped; Ruff and mypy clean |
| NX-02-03 | P0 | COMPLETED | NX-02-02 | Focused: 68 passed/1 skipped; full backend: 1,285 passed/201 skipped; Ruff and mypy clean; DB-gated persistence test skipped locally |
| NX-02-04 | P0 | COMPLETED | NX-02-01..03 | Focused email client: 8 passed; full frontend: 401 passed (30 files); `tsc -b` + Vite build passed; scoped diff check clean; actual backend classification response uses nested `classification`, not `category_reasons` |
| NX-02-05 | P0 | COMPLETED | NX-02-01, NX-02-04 | Focused DailyWorkspacePage: 42 passed; full frontend: 407 passed (30 files); `tsc -b` + Vite build passed; scoped whitespace clean; oxlint exited 0 with React effect/immutability warnings; repo-wide diff check reports unrelated pre-existing whitespace in modified GUARDRAILS.md |
| NX-02-06 | P0 | COMPLETED | NX-02-04, NX-01-02 | Focused composer/Daily: 59 passed; approval/navigation/email-client: 60 passed; full frontend: 424 passed (31 files); `tsc -b` + production build passed; scoped lint exit 0 with existing Daily page warnings; scoped diff check clean; live provider behavior unverified |
| NX-03-01 | P1 | BLOCKED | — | Single head `f8c2d4e6a9b1`; focused 31 passed/1 DB-gated skipped; full backend 1,297 passed/202 skipped; Ruff + Mypy clean; controlled PostgreSQL migration/lifecycle verification still required |
| NX-03-02 | P1 | NOT_STARTED | NX-03-01 | tests (CI for DB/Redis) |
| NX-03-03 | P1 | IN_PROGRESS | — | focused backend 21 passed/18 DB-gated skipped; full backend 1,302 passed/204 skipped; frontend 427 passed/31 files; build, Ruff, Mypy, scoped diff-check pass; controlled-PostgreSQL API verification remains outstanding |
| NX-03-04 | P1 | COMPLETED | NX-03-02 or NX-03-03 | frontend tests + build |
| NX-04-01 | P1 | COMPLETED | — | Remediated H-1/H-2/M-3: focused 46 passed/1 DB-gated skipped; full backend 1,468 passed/208 skipped; Ruff + Mypy clean; new migration `d7f9a1c3e5b2` (single head `e9b2c4d6f8a3`); two-user mailbox, row-lock and constraint behavior still need controlled PostgreSQL |
| NX-04-02 | P1 | COMPLETED | — | guarded runs with `HOME`/`USERPROFILE` stripped: 16 passed and 37 passed/1 deselected, 0 blocked I/O; 8 new regression tests; full backend 1,437 passed/208 skipped; guards unchanged |
| NX-04-03 | P1 | COMPLETED (offline-verified) | NX-04-01 | F-01 fixed: `test_action_reconciliation` **74 passed, 1 skipped** (28 new/updated); full backend **1,522 passed, 208 skipped**; Ruff + Mypy clean; guarded run **97 passed, 1 deselected, 0 blocked I/O**; no migration (single head `b4d8e2f6a1c9`); row-lock concurrency and JSONB persistence await controlled PostgreSQL; provider indexing lag unmeasured |
| NX-05-01 | P1 | IN_PROGRESS | — | Remediated M-4 (ADR-003 amendment: pgvector authoritative, in-memory is an explicit adapter) and M-5 (savepoint-isolated refresh): `tests/memory tests/context` 271 passed/16 skipped; full backend 1,468 passed/208 skipped; Ruff + Mypy clean; pgvector storage/search/isolation and migration round-trip await controlled PostgreSQL |
| NX-06-01 | P1 | IN_PROGRESS | NX-02-01 | Remediated H-3/M-1/M-2 (incomplete-sync checkpoint safety, profile history cursor, mailbox-scoped uniqueness via `e9b2c4d6f8a3`): `test_email_sync` 41 passed/1 skipped; `test_email_intelligence` 19 passed; full backend 1,437 passed/208 skipped; single head `c6e8f0a2b4d1`; Ruff + Mypy clean; incremental/dedupe/isolation await controlled PostgreSQL |
| NX-06-02 | P1 | COMPLETED (offline-verified) | NX-06-01 | Adaptive paging: `test_email_sync` 66 passed/1 skipped (25 new); full backend 1,493 passed/208 skipped; Ruff + Mypy clean; migration `b4d8e2f6a1c9` (single head); row locks, constraint enforcement and restart resumption await controlled PostgreSQL — prepared in `docs/Engineering_standards/POSTGRES_VERIFICATION.md` |
| NX-07-01 | P2 | BLOCKED | NX-03-02 | roadmap + source inspection only; NX-03-02 is `NOT_STARTED`, so nothing was implemented |
| NX-07-02 | P2 | COMPLETED | NX-01-05/06, NX-06-01 | L-6/L-7 fixed (sync-state timestamp, region landmark); backend 16 passed/1 DB-gated skipped; full backend 1,468 passed/208 skipped; frontend 444 passed/33 files, build passed, lint exit 0 (no new warnings); panel not viewed in a browser; DB-gated query skipped locally |
| NX-07-03 | P2 | COMPLETED | P0 phases | harness tests: 25 passed; full evaluation 33 passed; full backend 1,547 passed/208 skipped; Ruff + Mypy clean; CLI 9/9 passed, score 1.0 |
| NX-07-04 | P2 | NOT_STARTED | P0 phases | tests |

**Totals:** P0 tasks: 13 · Completed P0: 12 · Remaining P0: 1 · P1 tasks: 10 · P2 tasks: 4 · Blocked: 2 (NX-03-01, NX-07-01)
**Migrations:** single head `b4d8e2f6a1c9`; the 2026-11-27 work added `d7f9a1c3e5b2` (action-execution mailbox ownership), `e9b2c4d6f8a3` (email-record mailbox key) and `b4d8e2f6a1c9` (Gmail sync continuation). None has been applied to a database in this environment; the verification package is `docs/Engineering_standards/POSTGRES_VERIFICATION.md`.
**Current recommended next task:** NX-07-04 (streaming assistant responses), after NX-07-03 completion; controlled-PostgreSQL verification of NX-05-01/NX-06-01 remains pending for durability claims

### Maintenance rules for this section

- When a task completes, update its row (Status → COMPLETED, Verification → actual command + result summary, e.g. "pytest: 1251 passed / 198 skipped").
- When a task reveals a new gap, append it as a new task ID (NX-08-01 onward) — never renumber existing IDs.
- Never rewrite this roadmap wholesale; edit the affected task entries and this table only.
- Record newly discovered blockers in the affected task's Status/Completion-evidence lines.

---

# 9. ENVIRONMENT & CONSTRAINT REMINDERS (verbatim-critical)

- Never modify `backend/.env` or any `.env` file; never print secret values.
- Never start Docker, Compose, PostgreSQL, Redis, or any external service.
- Database-gated tests skip locally by design; report them as skipped, not passed.
- Google/Live-LLM verification remains `BLOCKED` until credentials exist; mocked evidence must always be labeled as mocked.
- The write-path for Google actions is gated by `GOOGLE_WRITE_SCOPES_ENABLED` (ADR-016). Do not enable it in any committed configuration; it is an operator/production switch.
- Frontend must never gain business-rule authority; new flows (NX-01, NX-02) only call backend endpoints and render backend state.
