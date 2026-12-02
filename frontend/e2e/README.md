# Frontend + API E2E (Controlled Environment)

Real-API Playwright tests exercise the actual backend and PostgreSQL in a uniquely owned schema. Intercepted-API tests verify browser behavior separately. Neither mode proves live model, OAuth or external-provider integration.

## Safety Rules

- Establish the actual local host, port, database, role and isolation before setting `ACTFLOW_TEST_DATABASE_URL`. Prefer a fresh temporary PostgreSQL cluster; a name containing `test` proves nothing.
- Never reset public/shared data or call `drop_all()`. The runner creates a unique schema and verifies its name, OID, owner and marker before dropping only that schema.
- Default application-engine connections and external model calls are blocked. Real-API cases verify test-only ownership headers before creating their unique users/organizations/workspaces.
- Keep servers loopback-only and stop them after verification. Mock responses and browser results must never be reported as live provider success.

## Prerequisites

- An independently verified local PostgreSQL 15+ target (16+ preferred) whose role may create owned schemas.
- Repository Python/frontend dependencies and Playwright Chromium installed using the existing toolchain.

## Controlled Servers

Terminal 1, from the repository root. The URL is a template, not proof of isolation; replace it only with the verified target:

```powershell
$env:ACTFLOW_TEST_DATABASE_URL='postgresql+asyncpg://isolated_role@127.0.0.1:55437/verified_database'
$env:FRONTEND_ORIGIN='http://127.0.0.1:15174'
uv run --directory backend python -m tests.e2e_server --port 18027
```

Terminal 2, from the repository root:

```powershell
$env:VITE_API_BASE_URL='http://127.0.0.1:18027/api/v1'
npm --prefix frontend run dev -- --host 127.0.0.1 --port 15174 --strictPort
```

## Browser Verification

```powershell
$env:E2E_CONTROLLED_API='1'
$env:E2E_API_BASE_URL='http://127.0.0.1:18027/api/v1'
$env:E2E_WEB_BASE_URL='http://127.0.0.1:15174'
npm --prefix frontend run e2e
```

List cases without running them:

```powershell
npm --prefix frontend run e2e:list
```

## Evidence Scope

For a single bounded command that starts/stops its own backend and Vite instead of manually managed servers, use the same verified database environment, keep the configured URLs consistent, and run from the repository root:

```powershell
$env:E2E_CONTROLLED_API='1'
uv run --directory backend python -m tests.e2e_runner --api-port 18027 --web-port 15174 --timeout-seconds 900
```

CI preserves its PostgreSQL 16 service and obtains exact expected server-address/system-identifier proof using `tests.ci_database`; the harness never relaxes to arbitrary private/remote hosts. CI uses API port 8001/frontend 5174 consistently. The supervisor was exercised locally on Windows; Docker-backed hosted CI remains a separate verification requirement.

`member-management.spec.ts` covers existing authentication, members, invitations and ownership. `memory-api.spec.ts` exercises reviewed memory persistence, lifecycle, isolation and deletion. `work-api.spec.ts` covers reviewed conversation provenance, independent catch-up dates, responsibility permissions, links, completion/fulfillment and archival without status propagation. Memory/work run on desktop/mobile against actual API/PostgreSQL. Real cases require the explicit control flag/ownership headers; without them they skip rather than touch uncertain data.

`memory-controls.spec.ts`, `work-controls.spec.ts`, and `approvals-controls.spec.ts` intercept all API traffic and need only the frontend. They provide mocked-browser evidence, not database/provider evidence. The approvals case covers parameter review, stale approval refresh/re-review, explicit execution, provider-reference display, and uncertain outcome caution. Semantic retrieval, live model behavior, OAuth delivery and external action execution require separate verification.
