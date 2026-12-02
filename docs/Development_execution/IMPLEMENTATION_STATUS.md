# Implementation Status

**Last updated:** 2026-11-25
**Environment used for verification:** local workstation without Docker, PostgreSQL or
Redis (explicitly not permitted), so every database-, queue- and provider-dependent
check is marked as unverified rather than passing.

This document records what is actually true of the code today. It deliberately
separates "the code exists" from "the behaviour was executed".

## Classification key

| Label | Meaning |
| --- | --- |
| Implemented | The code path exists and is wired to real callers. |
| Unit-tested | Covered by automated tests that executed successfully in this environment. |
| Integration-tested | Exercised against real PostgreSQL/Redis/frontend build in a CI-like environment. |
| Live-verified | Exercised against the real external provider (Google, LLM vendor). |
| Production-verified | Observed working in a deployed production environment. |
| Not implemented | Absent or explicitly a stub. |
| Blocked | Cannot be verified here for an environmental reason. |

## This iteration

### Real action execution

| Item | Status | Evidence |
| --- | --- | --- |
| Five built-in tools (`gmail.send_email`, `gmail.create_draft`, `calendar.create_event`, `calendar.update_event`, `calendar.cancel_event`) registered in the tool registry | Implemented, Unit-tested | `app/tools/builtin.py`, `app/tools/handlers.py`, `tests/test_tool_handlers.py` |
| Parameter validation before any provider call (recipient syntax, extra-field rejection, timezone-aware datetimes, length bounds) | Implemented, Unit-tested | `_parse`, `tests/test_tool_handlers.py` |
| Provider error classification into `reauthorization_required`, `insufficient_permission`, `event_not_found`, `provider_rate_limited`, `provider_unavailable`, `provider_error` | Implemented, Unit-tested | `_classify_gmail_error`, `_classify_calendar_error` |
| Timeout / missing-provider-reference outcomes marked `uncertain`, never success | Implemented, Unit-tested | `tests/test_tool_handlers.py`, `tests/test_action_execution_real.py` |
| Execution only from an approved proposal, re-read inside the executing transaction | Implemented, Unit-tested | `ActionExecutionService.execute_proposal` |
| Approval binding hash (tool identity + canonical parameters) prevents post-approval tampering | Implemented, Unit-tested | `tests/test_action_execution_real.py::test_*tamper*` |
| Deterministic idempotency key and deterministic Gmail `Message-ID` | Implemented, Unit-tested | `_idempotency_key`, `_build_raw_message` |
| Cross-tenant read/approve/execute rejected on the actions API | Implemented, Unit-tested | `_require_org` in `app/services/action_execution.py` |
| Google write scopes gated behind `GOOGLE_WRITE_SCOPES_ENABLED` (default off) | Implemented, Unit-tested | `app/integrations/google_oauth.py`, ADR-016 |
| Real Gmail send/draft and Calendar create/update/cancel against Google | Implemented, Blocked | No connected Google account or credentials usable here |
| Reconciliation of `uncertain` executions against the provider | Not implemented | Manual repair recorded; automatic reconciliation absent |

### Infrastructure, configuration and safety

| Item | Status | Evidence |
| --- | --- | --- |
| Secrets have no hardcoded defaults; production refuses placeholder or missing secrets | Implemented, Unit-tested | `tests/test_source_safety_static.py`, `tests/test_auth_service_unit.py` |
| Redis required in production when background jobs are enabled; startup fails closed when a required dependency is down | Implemented, Unit-tested | `app/lifespan.py`, `tests/infrastructure/test_connections.py` |
| Lifespan cleanup cannot mask the primary startup error | Implemented, Unit-tested | `tests/test_runtime_security_unit.py` |
| Alembic single head (two-parent merge); JSONB parameter columns; `uncertain` action status; approval binding column; unique execution idempotency key | Implemented, Statically verified offline | `alembic heads` = one head; `upgrade head --sql` and `downgrade f7b1c2d3e4a5:base --sql` both render |
| Action proposal lifecycle check constraints accept every documented state and reject incoherent ones | Implemented, Unit-tested | `tests/test_action_state_constraints.py` |
| Fresh upgrade/downgrade, re-upgrade on a disposable PostgreSQL | Blocked | No PostgreSQL server and no Docker daemon in this environment |
| Docker image build | Blocked | `docker` CLI present (`29.5.3`) but the daemon is not running |
| Frontend production build | Implemented, Integration-tested | `npm run build` succeeds |
| Frontend unit/component suite | Implemented, Unit-tested | 339 tests in 27 files |
| CI secret scanning (gitleaks) and dependency audit (pip-audit, npm audit) | Implemented, Blocked | `.github/workflows/ci.yml` `security` job; not run here |
| Immutable image pinning, migration step, staging deploy, approval-gated production deploy, tag-based rollback | Implemented, Blocked | `.github/workflows/deploy.yml` + compose `${ACTFLOW_*_IMAGE}`; requires a real deploy target |

## Not implemented

| Area | State |
| --- | --- |
| Scheduled workflows (morning briefing, 30-minute meeting prep, end-of-day, weekly) | `app/background/scheduled_workflows.py` exists but is imported by no route, worker or scheduler. |
| Durable job records | No job table; job history lives only in Redis. |
| Durable semantic memory (pgvector) | `app/context/semantic.py` uses an in-memory vector store; no migration, no embedding persistence. |
| Email intelligence API and UI | Services exist; no routes and no frontend surface. |
| Approval / email action UI | Backend API only; no operator-facing approval screen. |
| Meeting preparation | Not implemented. |
| AI evaluation harness | Not implemented. |
| Metrics, traces, alerting rules | Structured logs exist; no metrics endpoint, alert definitions or SLOs. |
| Performance and load tests | Not implemented. |

## Backend test baseline

`pytest tests` now reports **1219 passed, 198 skipped, 0 failed**; `ruff check .`
and `mypy app` are clean. The 19 failures recorded in the previous iteration were
resolved individually rather than deleted or relaxed:

| Failing test | Cause | Resolution |
| --- | --- | --- |
| `tests/llm/test_gateway.py::test_circuit_breaker_concurrent_half_open_probe`, `test_circuit_epoch_ignores_stale_success_and_releases_cancelled_probe`, `test_cancelled_gateway_half_open_probe_does_not_stick` | `CircuitBreaker` rejected `recovery_seconds=0`, the only way to exercise half-open probes deterministically | Product defect: the cooldown check treated zero as invalid. Now accepts `0` and rejects only negative/non-finite values |
| `tests/llm/test_gateway.py::test_retry_deadline_counts_only_actual_attempts` | Deadline expiry during retry backoff appended a second usage record for one attempt | Product defect: double-counted usage. Exactly one record per actual attempt |
| `tests/llm/test_gateway.py::test_failed_persistence_preserves_error_and_logs` | Failed-record persistence logged a generic message | Product defect (observability): failure/cancellation paths log a distinct, context-specific message |
| `tests/observability/test_langfuse.py::test_workflow_metadata_drops_content_and_validation_inputs` | Asserted on `client.create_event`, the SDK call replaced by the current observation API | Outdated test: rewritten against `start_observation`; the content-dropping assertions are unchanged and stricter |
| `tests/observability/test_langfuse.py::test_handler_is_noop_when_disabled`, `test_handler_traces_when_enabled` | Referenced a `_should_trace()` helper that does not exist | Outdated test: asserts the observable behaviour (no event recorded when disabled, metadata-only events when enabled) instead of a private helper |
| `tests/observability/test_langfuse.py::test_handler_methods_do_not_raise_when_disabled` | Wrapped synchronous LangChain callbacks in `asyncio.run` | Outdated test: callbacks are synchronous by contract; the test now calls them directly and additionally asserts no telemetry is emitted |
| `tests/security/test_google_oauth.py::test_build_authorization_url_returns_valid_url` (1) and 9 `tests/security/test_google_scope_unit.py` cases | Set Google client credentials without `INTEGRATION_ENCRYPTION_KEY`, which configuration validation rejects | Incorrect test configuration: the fail-closed validator is correct and unchanged; the tests now supply a test-only Fernet key and reset the settings cache |

What the tests caught is recorded above as a product defect rather than as a test
limitation, and the fail-closed validators that rejected the Google fixtures were
kept unchanged.

## Phase 2 production review (2026-11-25)

### Fixed

| Finding | Severity | Resolution |
| --- | --- | --- |
| `ck_action_proposals_approval` and `ck_action_proposals_executing` rejected every post-approval status: approving a proposal, and moving it to `executing`/`completed`, violated the database check | Blocker (data integrity) | Corrected in the model and in `f7b1c2d3e4a5` (unexecuted); regression test covers all states |
| Staging/production never pulled the published image: compose had no `image:` and the workflow set an unused `ACTFLOW_IMAGE_TAG`, so the host would have built locally | High (deploy integrity) | Compose pins `${ACTFLOW_BACKEND_IMAGE}` / `${ACTFLOW_FRONTEND_IMAGE}`; the workflow exports the exact GHCR reference |
| Rollback (`workflow_dispatch` with `image_tag`) rebuilt and re-pushed the old tag, mutating an immutable reference | High (deploy integrity) | Build/push steps are skipped when `image_tag` is supplied |
| No deployment step ran migrations | High (schema drift) | One-shot `migrate` compose service, run before `up` |
| The migration aborted on unparseable legacy `TEXT` values | Medium (migration) | Exception-safe JSONB conversion; unparseable values become `{}`/NULL |
| Downgrade recreated the narrow execution constraint while `uncertain` rows could exist | Medium (migration) | Downgrade refuses with an explicit reason instead of rewriting business state |
| Deadline expiry during retry backoff double-counted usage records | Medium | One record per actual attempt |
| Execution idempotency was application-only | Medium | Unique index on `action_executions.idempotency_key` |
| Langfuse buffer was never flushed at shutdown | Low (observability) | `langfuse_observer.shutdown()` in lifespan cleanup |
| Calendar partial updates sent `timeZone: null` | Low (integration) | Omitted unless supplied |
| Tool schema advertised a `send` parameter the models forbid | Low (contract) | Property removed |

### Reviewed and unchanged

- Execution requires organization membership, `status='approved'`, the expected
  version, and an approval binding hash; a changed binding is rejected.
- `SELECT ... FOR UPDATE` plus the `executing` transition prevents concurrent
  double execution of one proposal.
- Provider failures are classified (retryable, reauthorization, rate limit,
  unavailable); unconfirmed outcomes are stored as `uncertain`, never success.
- `TESTING` cannot weaken production: configuration rejects it in `production`
  and the database gate is fail-closed outside `TESTING`.
- No credential is hardcoded in application source and no log statement emits a
  password, token or key.

### Remaining production blockers

| Blocker | Why it cannot be closed here |
| --- | --- |
| Migration upgrade/downgrade/re-upgrade against PostgreSQL | No PostgreSQL server and no Docker daemon |
| Docker build, GHCR push, staging deploy, rollback rehearsal | No registry credentials, deploy host or deploy secrets; production is out of scope |
| GHCR authentication on the deploy host | Private packages need `docker login ghcr.io` on the target host (or public packages) |
| Live Gmail send / Calendar create against a real account | No connected Google account; write scopes are opt-in |
| Real LLM provider end-to-end execution | No provider credentials in this environment |

### Credential rotation checklist (operator action)

Values previously exposed in tracked source must be treated as compromised.
Rotate each, update the corresponding deployment secret, and confirm the value no
longer appears in the repository or its history:

1. `DATABASE_URL` password (managed PostgreSQL role).
2. `REDIS_URL` password (`requirepass`).
3. `LLM_OPENAI_API_KEY` — revoke the exposed key, issue a new one.
4. `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`.
5. `LOGFIRE_TOKEN`.
6. `JWT_SECRET_KEY` — invalidates active sessions (`token_version` must be handled).
7. `GOOGLE_CLIENT_SECRET` — rotate in Google Cloud Console if it was ever committed.
8. `INTEGRATION_ENCRYPTION_KEY` — do **not** rotate without a token re-encryption
   plan; it encrypts stored OAuth credentials.

Rotation does not remove values from Git history: the CI `gitleaks` job must pass
before the repository is considered clean.

## Next steps, in order

1. Run `alembic upgrade head` and `downgrade` roundtrips against a disposable
   PostgreSQL, then the CI `backend` job end to end.
2. Verify one approved Gmail send and one Calendar create against a real account
   with `GOOGLE_WRITE_SCOPES_ENABLED=true`; confirm the audit trail and idempotency.
3. Add durable job records and wire `scheduled_workflows.py` to a scheduler.
4. Add the pgvector migration, embedding persistence and metadata filtering.
5. Surface email intelligence and approvals in the frontend.
6. Implement the evaluation harness, metrics/alerts and load tests.
