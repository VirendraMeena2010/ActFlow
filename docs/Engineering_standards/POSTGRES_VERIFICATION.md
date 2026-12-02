# POSTGRES_VERIFICATION.md

# ActFlow — Controlled PostgreSQL Verification Package

**Document Type:** Verification Procedure
**Status:** Prepared, not executed
**Companion documents:** `TESTING.md` (§7 Database and Migration Testing), `DATABASE_SCHEMA.md`, `API_SPECIFICATION.md`

---

# 1. Purpose and honesty rules

This document defines how the ActFlow database layer is verified against a real
PostgreSQL instance. It exists because the offline suite cannot prove database
behaviour: SQL is compiled for the PostgreSQL dialect but never executed, row
locks are requested but never contended, unique constraints and foreign keys are
declared but never enforced, and pgvector never ranks a vector.

Nothing in this document has been executed for the 2026-11-27 remediation and
adaptive-paging work. Every scenario below is a **prepared procedure**, and no
result may be recorded as "database-verified" until it is run in an explicitly
authorized environment.

Rules that apply to every run:

1. The database is named explicitly through `ACTFLOW_TEST_DATABASE_URL`. Never
   point it at development, staging or production data.
2. The harness only uses a loopback PostgreSQL service, or a pinned service whose
   address and system identifier are supplied through
   `ACTFLOW_TEST_EXPECTED_SERVER_ADDRESS` / `ACTFLOW_TEST_EXPECTED_SYSTEM_IDENTIFIER`.
   It refuses anything else (`UnsafeTestDatabaseError`).
3. Every test runs inside a freshly created, uniquely named, ownership-marked
   schema (`actflow_test_<hex>`) that is dropped afterwards. Only that schema is
   touched, and only if its ownership marker matches the current lease.
4. Provider calls remain faked. A database run proves database behaviour only; it
   never upgrades a result to "external-provider verified".
5. A scenario is **verified** only when the expected database state, the expected
   API result and the expected audit/log record were all observed. A green test
   with an unexplored assertion is not evidence.

## 1.1 Evidence levels

| Level | Meaning |
|---|---|
| Static | Schema/migration read by AST and ORM metadata; no server involved |
| Offline-test | Behaviour proven with fakes and no infrastructure |
| Database-integration | Executed against a real PostgreSQL instance in an isolated schema |
| External-provider | Executed against real Gmail/Calendar/embedding providers |
| End-to-end | Full stack through the running application |
| Production | Observed in the deployed system |

The 2026-11-27 work is **static and offline-test verified only**.

## 1.2 Harness behaviour worth knowing before running

`backend/tests/database.py` provides two modes through `isolated_database()`:

- `migrate=False` (default) creates the ORM tables from `Base.metadata` inside the
  isolated schema. This proves ORM behaviour, **not** migration correctness.
- `migrate=True` runs `alembic upgrade head` on the same scoped connection and
  version table. This is the mode that exercises the migration chain.

The `database_engine` pytest fixture uses the default mode. Migration verification
therefore needs either the explicit `migrate=True` calls in §5.2 or a dedicated
scratch database.

---

# 2. Migration chain verification

## 2.1 Static facts already established (no server)

| Check | Result |
|---|---|
| Single head | `b4d8e2f6a1c9` (`add_gmail_sync_continuation`) |
| Single root | `bd76c6acedd1` (initial foundation) |
| Linear ancestry from head to root | Yes; every parent exists, no orphan revisions, no cycles |
| Every revision defines `upgrade()` and `downgrade()` | Yes (`tests/test_migration_static.py`) |
| No module-level call expressions in revisions | Yes |
| `d7f9a1c3e5b2` (execution mailbox ownership) | Adds two nullable UUID columns, two `SET NULL` foreign keys, one index; no backfill |
| `e9b2c4d6f8a3` (email record mailbox key) | Deletes unreachable `user_id IS NULL` rows, swaps the unique key to `(organization_id, user_id, gmail_id)`, changes the user foreign key to `CASCADE`, sets `user_id` NOT NULL |
| `b4d8e2f6a1c9` (Gmail sync continuation) | Adds five nullable continuation columns plus one check constraint; no backfill |
| pgvector migration `a3c5e7f9b1d2` | Creates the `vector` extension requirement, the embedding table, a unique record key, an HNSW cosine index; fails explicitly when the extension is unavailable |

What static inspection **cannot** establish: whether the SQL applies cleanly, in
order, on a real server; whether the HNSW index builds within the statement
timeout on a populated table; whether the check constraints accept the values
the application writes; whether locks behave as intended.

## 2.2 Dynamic steps

| Step | Command reference | Pass condition |
|---|---|---|
| Fresh apply | §5.1 | `alembic upgrade head` completes; `alembic_version` reads `b4d8e2f6a1c9` |
| Round-trip | §5.2 | `downgrade base` then `upgrade head` completes twice in a row with no residue |
| Targeted downgrade | §5.3 | `downgrade e9b2c4d6f8a3` removes the five continuation columns and the check constraint; re-upgrade restores them |
| Constraint inventory | §5.4 | Unique keys, foreign keys, delete behaviour and indexes match `DATABASE_SCHEMA.md` §36 |
| Data migration safety | §5.5 | `e9b2c4d6f8a3` fails loudly on a NULL-owner row it cannot attribute, rather than silently inventing an owner |

## 2.3 Known data-migration behaviour to confirm

- **`e9b2c4d6f8a3` deletes `email_records` rows whose `user_id` is NULL.** This is
  intentional (no read path can reach them) but destructive. On a database with
  such rows, confirm the count *before* applying, and confirm no reachable row is
  removed.
- **`d7f9a1c3e5b2` does not backfill ownership.** Historical `action_executions`
  rows keep `execution_user_id = NULL` and therefore cannot be reconciled
  (they return `409 reconciliation_owner_unavailable`). Confirm that legacy rows
  are rejected rather than attributed to the reconciling user.
- **`b4d8e2f6a1c9` leaves existing `gmail_sync_states` rows without a
  continuation.** Confirm such rows behave exactly as before (incremental sync
  from the stored `history_id`).

---

# 3. Scenario catalogue

Each scenario lists: preconditions, test data, action, expected database state,
expected API result, expected audit/log result, cleanup, and the condition that
makes it a failure. Existing modules are named where coverage already exists;
new scenarios are proposed for `backend/tests/db/test_postgres_verification.py`.

## 3.1 A — Action execution ownership and reconciliation

Existing coverage: `tests/test_action_reconciliation.py::TestReconciliationDatabaseGated`.

### PG-A1 — Owner reconciles their own send
- Preconditions: organization with two active members A and B; both have active Google integrations; A executed a Gmail send whose outcome is uncertain.
- Data: `action_proposals(status='uncertain', action_type='gmail_send_email')`; `action_executions(status='uncertain', execution_user_id=A, integration_id=A's integration, idempotency_key=K)`.
- Action: `POST /actions/{proposal_id}/reconcile?organization_id=<org>` as A with the provider faked to return one message.
- Expected database state: proposal and execution both `completed`; `execution_result.code='reconciled_found'`, `uncertain=false`, `retryable=false`, `reconciliation.found=true`, original attempt preserved under `previous_attempt`; `version_number` incremented once.
- Expected API result: `200`, `status='completed'`.
- Expected audit/log: exactly one `action_proposal.reconciled` row with `details.found=true` and `actor_user_id=A`.
- Cleanup: delete proposal, execution, audit rows; drop the schema lease.
- Failure condition: any other terminal state, a second audit row, or `uncertain` surviving anywhere in the payload.

### PG-A2 — A colleague cannot reconcile someone else's send
- Preconditions: PG-A1 data; B is a member of the same organization with their own active integration.
- Action: the same request as B.
- Expected database state: unchanged — proposal still `uncertain`, execution `uncertain`, `version_number` unchanged, no audit event.
- Expected API result: `403 reconciliation_not_permitted`.
- Expected audit/log: no `action_proposal.reconciled` event; no provider call (assert the fake was not invoked).
- Cleanup: as PG-A1.
- Failure condition: B's mailbox was searched, or any row changed.

### PG-A3 — Legacy execution without recorded ownership
- Data: `action_executions(status='uncertain', execution_user_id=NULL, integration_id=NULL)`, proposal `uncertain`.
- Action: reconcile as the original user A.
- Expected database state: unchanged.
- Expected API result: `409 reconciliation_owner_unavailable`.
- Expected audit/log: no reconciliation event, no provider call.
- Cleanup: delete rows.
- Failure condition: ownership inferred from the caller, or the proposal resolves.

### PG-A4 — Deleted integration
- Data: PG-A1 data, then soft-delete (`deleted_at`) or set `status='revoked'` on A's integration.
- Action: reconcile as A.
- Expected database state: proposal stays `uncertain`; integration row unchanged apart from the deliberate edit.
- Expected API result: `409 reconciliation_owner_unavailable`.
- Expected audit/log: no reconciliation event, no provider call.
- Cleanup: delete rows.
- Failure condition: a substitute integration is used.

### PG-A5 — Organization mismatch
- Preconditions: A belongs to org1 only; the proposal belongs to org2.
- Action: `POST /actions/{id}/reconcile?organization_id=<org1>` as A.
- Expected API result: `404 action_proposal_not_found` (the proposal is not visible through org1).
- Expected database state: unchanged in both organizations.
- Failure condition: a 403/409 leaks the existence of another organization's proposal, or any row is touched.

### PG-A6 — Row-lock serialization
- Data: one `uncertain` proposal.
- Action: two concurrent transactions call `reconcile_uncertain` for the same proposal; the first holds the `FOR UPDATE` lock while the provider is faked to block.
- Expected database state: exactly one terminal transition; `version_number` increments once; one audit row.
- Expected API result: one `200`, one `409 proposal_not_uncertain` (or a serialization retry that then observes the terminal state).
- Expected audit/log: one `action_proposal.reconciled` event.
- Cleanup: delete rows.
- Failure condition: both requests mutate the row, or two audit events appear.

### PG-A7 — Concurrent requests at the database level
- Action: issue `SELECT ... FOR UPDATE` from two sessions on the same proposal; commit the first after observing the second blocked (`pg_stat_activity` / lock wait).
- Expected: the second waits, then reads the terminal state.
- Failure condition: the second reads a stale snapshot and proceeds to the provider.

### PG-A8 — Foreign-key delete behaviour
- Action: delete user A (or the integration) after a completed execution.
- Expected database state: the execution row survives with `execution_user_id`/`integration_id` set to NULL (`ON DELETE SET NULL`); the proposal row is unchanged.
- Expected API result: the execution still lists, and further reconciliation returns `409 reconciliation_owner_unavailable`.
- Failure condition: the execution row is cascade-deleted, losing audit history.

## 3.2 B — Email record ownership

Existing coverage: `tests/test_email_sync.py` (offline) plus the DB-gated case.

### PG-B1 — Two mailboxes hold the same Gmail message id
- Preconditions: one organization, users A and B, both with integrations.
- Data: the same `gmail_id` upserted once for A and once for B.
- Expected database state: two rows with the same `(organization_id, gmail_id)` and different `user_id`; `uq_email_records_org_user_gmail` holds.
- Failure condition: `23505` on a single overwritten row, or one row with a rewritten `user_id`.

### PG-B2 — Both records stay independently accessible
- Action: read each mailbox through `read_stored_emails`.
- Expected API result: each caller sees exactly their own row; cross-mailbox reads return empty.
- Failure condition: either mailbox sees the other's record.

### PG-B3 — Upserts never transfer ownership
- Data: A's row exists; run B's sync upsert for the same `gmail_id`.
- Expected database state: A's row untouched (`user_id` unchanged, `updated_at` unchanged); B's row inserted.
- Failure condition: `ON CONFLICT` updates A's row, or `user_id = excluded.user_id` appears in the statement.

### PG-B4 — Deletion is mailbox-scoped
- Data: PG-B1 rows; the provider reports the message deleted for B.
- Action: B's sync applies the deletion.
- Expected database state: B's row gone; A's row intact.
- Failure condition: both rows deleted.

### PG-B5 — Historical NULL owners during migration
- Data: a database upgraded to `d7f9a1c3e5b2` containing `email_records` rows with `user_id IS NULL`.
- Action: upgrade to `e9b2c4d6f8a3`.
- Expected database state: NULL-owner rows removed; every remaining row has a non-NULL owner; total row count equals `before - null_rows` (assert the exact number captured before upgrading); `user_id` is NOT NULL and the FK is `ON DELETE CASCADE`.
- Failure condition: any reachable row is removed, or the count differs from the prediction.

### PG-B6 — User deletion cascade
- Action: delete user B.
- Expected database state: B's email records are removed; A's remain.
- Failure condition: the delete is refused by a FK, or A's records are removed.

## 3.3 C — Email synchronization and adaptive paging

Existing coverage: `tests/test_email_sync.py::TestEmailSyncDatabaseGated` (offline fakes plus one DB case).

### PG-C1 — Initial full sync
- Preconditions: active integration; empty `email_records`; `gmail_sync_states` row without `history_id`.
- Action: `sync_mailbox` with a faked provider returning two pages, profile `historyId="1000"`.
- Expected database state: records inserted; `gmail_sync_states.history_id='1000'`; `last_synced_at` set; no continuation columns populated.
- Failure condition: checkpoint set before rows commit, or continuation left behind.

### PG-C2 — Incremental history sync
- Data: `history_id='1000'`; provider returns changed messages and a head of `1050`.
- Expected database state: changed rows upserted; checkpoint `1050`; deletions applied only to that mailbox.
- Failure condition: checkpoint jumps without the provider head, or a deletion crosses mailboxes.

### PG-C3 — Large multi-invocation backlog (adaptive paging)
- Data: a backlog of 10+ pages; `EMAIL_SYNC_MAX_PAGES = 4`; profile `historyId="1000"`.
- Action: run `sync_mailbox` repeatedly until the result is `synced`.
- Expected database state after the first invocation: rows for the first four pages; `history_id` **unchanged (NULL)**; `continuation_mode='full'`, `continuation_token` = the token of the unread page, `continuation_checkpoint='1000'`, `continuation_started_at` set.
- Expected database state after completion: `history_id='1000'`; all five continuation columns NULL; every page stored exactly once (assert `count(*)` equals the distinct message ids).
- Expected API result: `incomplete` (`more_pending=true`, `pages_read=4`) then `synced`.
- Expected audit/log: `email_sync_incomplete` then `email_sync_completed`, with no tokens or message content in either.
- Failure condition: the second invocation re-reads page 1, or the checkpoint advances while pages remain.

### PG-C4 — Restart during a partial sync
- Action: complete PG-C3's first invocation, then clear the `email_records` rows (simulating a lost batch) and resume.
- Expected: the resume still starts from the stored token; the re-read of the unread page inserts the missing rows; no page is skipped.
- Failure condition: rows for the unread window are never stored.

### PG-C5 — Continuation write failure after the record commit
- Action: force the continuation `UPDATE` to fail (revoke `UPDATE` on `gmail_sync_states`, or raise inside the service) after records commit.
- Expected database state: records durable; no continuation; `history_id` unchanged.
- Expected API result: an error surfaces; the run is never reported as synced.
- Failure condition: the run reports synced, or records are rolled back while the checkpoint advances.

### PG-C6 — Invalid continuation token
- Data: `continuation_mode='full'`, `continuation_token='expired'`; provider rejects that token with `400`.
- Expected: the read restarts from the first page; the stale continuation is replaced or cleared; `history_id` advances only after the restart completes.
- Expected audit/log: `email_sync_read_restarted` with `code=page_token_invalid`.
- Failure condition: an infinite retry of the same token, or a checkpoint advance.

### PG-C7 — Invalid history cursor
- Data: `history_id='1'` (outside the provider replay window); provider returns `404`.
- Expected: a single bounded full listing runs; the checkpoint becomes the fresh profile baseline; the rejected cursor never survives.
- Avoided failure: `history_id='1'` retained for the next run.

### PG-C8 — Concurrent syncs and checkpoint regression
- Action: two sessions call `sync_mailbox` for the same mailbox; the second starts after the first commits its record batch but before it writes the checkpoint.
- Expected database state: the state row is locked for each read+persist window; the final `history_id` is the **higher** value; no update lowers it (assert `int(final) >= int(previous)` and that `email_sync_checkpoint_regression_ignored` was logged when the older value reached the guard).
- Failure condition: the final checkpoint is lower than an already-committed one without the guard firing, or both runs advance the checkpoint past unread pages.

### PG-C9 — Duplicate page processing
- Action: deliver the same page twice (resume after a rejected token).
- Expected database state: one row per `(organization_id, user_id, gmail_id)`; counts unchanged after the second delivery.
- Failure condition: duplicate rows or a rewritten `user_id`.

### PG-C10 — Mailbox isolation of continuation state
- Action: user A leaves a pending continuation; user B syncs in the same organization.
- Expected: B's sync reads its own `gmail_sync_states` row and starts at its own first page; A's continuation is untouched.
- Failure condition: B resumes from A's token, or A's continuation is cleared by B.

## 3.4 D — Semantic memory (pgvector)

Existing coverage: `tests/memory/test_embeddings.py::TestEmbeddingsDatabaseGated` (skips when the extension is absent).

### PG-D1 — Extension availability
- Action: `SELECT extversion FROM pg_extension WHERE extname='vector'`.
- Expected: present. If absent, `a3c5e7f9b1d2` must fail with its explicit message, not silently skip.
- Failure condition: the migration "succeeds" without the extension, or retrieval silently degrades without an error-level log.

### PG-D2 — Migration upgrade and downgrade
- Action: `upgrade head`, `downgrade -1`, `upgrade head` around the embedding migration.
- Expected: table, unique key, indexes and the HNSW index recreate cleanly; no orphan objects remain after downgrade.
- Failure condition: leftover indexes or a failed second upgrade.

### PG-D3 — Vector type conversion
- Action: insert a 1536-dimension vector; attempt a 1535-dimension insert.
- Expected: the valid insert stores; the invalid one raises a dimension error at the database.
- Failure condition: a wrong-dimension vector is stored.

### PG-D4 — HNSW index creation
- Action: build the index on a populated table; inspect `pg_indexes`.
- Expected: `USING hnsw (embedding vector_cosine_ops)` present and usable (the planner picks it for a KNN query).
- Failure condition: index missing, or a sequential scan is forced at scale.

### PG-D5 — Embedding insert and retrieval
- Data: two authorized records with embeddings, one query vector.
- Expected: nearest-first ordering with cosine scores; only authorized `record_ids` returned, even when a closer record exists in another organization.
- Failure condition: a foreign record appears, or ordering is wrong.

### PG-D6 — Empty durable result
- Action: search with an available store and no matching rows.
- Expected: `[]` and `last_durable_state='durable'`.
- Avoided failure: `[]` reported as `unavailable`, or an in-memory substitute.

### PG-D7 — Durable-store outage
- Action: revoke `SELECT` on `memory_record_embeddings` (or drop the table inside a rolled-back transaction) and run retrieval.
- Expected: no items, `last_durable_state='unavailable'`, `durable_semantic_retrieval_unavailable` logged at **error** level, no in-memory fallback.
- Failure condition: semantic items are returned from memory, or the failure is silent.

### PG-D8 — Savepoint isolation
- Action: force the embedding write to fail inside `_refresh_embedding` while the caller has uncommitted work.
- Expected: the caller's work survives; the memory write itself still commits; no session-wide rollback.
- Failure condition: the caller's rows disappear, or the whole conversation is lost.

### PG-D9 — Cross-tenant retrieval rejection
- Action: request retrieval for organization A with a record id owned by organization B.
- Expected: zero results for B's record.
- Failure condition: any B-owned content appears in A's context.

### PG-D10 — Deleted and stale embeddings
- Action: supersede or delete a memory record; then change a record's content without refreshing its embedding.
- Expected: the superseded/deleted record never returns; a fingerprint/version mismatch excludes the stale embedding.
- Failure condition: stale content is retrieved.

## 3.5 E — Notifications

### PG-E1 — Organization isolation
- Data: organizations A and B, each with a pending old proposal and a failed execution.
- Expected API result: each caller sees only its own organization's notifications.
- Failure condition: a foreign identifier or count leaks.

### PG-E2 — Query limits
- Data: 50 pending proposals older than the threshold.
- Expected API result: at most 20 items, newest first.
- Failure condition: an unbounded response.

### PG-E3 — Deleted records
- Action: soft-delete (`deleted_at`) a proposal/execution.
- Expected: it produces no notification.
- Failure condition: a deleted record still notifies.

### PG-E4 — Failed versus uncertain execution
- Data: one `failed` and one `uncertain` proposal within the window.
- Expected API result: `failed_execution` and `uncertain_execution` with distinct fixed copy and the correct `executed_at`.
- Failure condition: an uncertain outcome is presented as a plain failure, or copy contains provider text.

### PG-E5 — Sync failure timestamps
- Data: a `gmail_sync_states` row with `sync_errors_count > 0` and a known `updated_at`.
- Expected: `created_at` equals that `updated_at`, not the request time; a second request returns the same timestamp.
- Failure condition: the timestamp drifts between requests.

---

# 4. Global acceptance criteria

A database verification run is complete only when all of the following hold:

1. `alembic upgrade head` and `downgrade base` → `upgrade head` both succeed on a fresh database, twice in a row.
2. Every scenario in §3 was executed and its expected database state, API result and audit/log record were observed.
3. No scenario produced a state that a read path cannot reach, and no checkpoint advanced past unpersisted records.
4. No test was weakened, skipped or marked expected-failure to obtain a pass.
5. The run left no schema, row or lock behind (lease cleanup verified).
6. Results are recorded with the evidence level "Database-integration verified" and the exact commit, server version and extension versions.

Provider behaviour remains unverified after this package. Gmail search semantics,
history retention windows and embedding-provider determinism require an external
environment and are out of scope here.

---

# 5. Prepared commands (not executed)

All commands assume `cd backend`. They are recorded for a future, explicitly
authorized controlled run and were **not** run for this change.

## 5.1 Migration application

```bash
# Explicit loopback test database; never development or production.
export ACTFLOW_TEST_DATABASE_URL='postgresql+asyncpg://<user>:<password>@127.0.0.1:5432/<scratch_db>'
export ACTFLOW_ENV_FILE_DISABLED=1

# Apply the whole chain to a scratch database.
uv run alembic upgrade head
uv run alembic current -v          # expect b4d8e2f6a1c9
```

## 5.2 Migration round-trip

```bash
uv run alembic downgrade base
uv run alembic upgrade head
uv run alembic downgrade base
uv run alembic upgrade head        # a second round-trip proves reversibility
```

Harness equivalent (applies migrations inside an isolated schema):

```bash
uv run python - <<'PY'
import asyncio
from tests.database import isolated_database

async def main() -> None:
    async with isolated_database(migrate=True):
        print("migrated to head inside an isolated schema")

asyncio.run(main())
PY
```

## 5.3 Targeted downgrade of the new revisions

```bash
uv run alembic downgrade e9b2c4d6f8a3   # drops the five continuation columns
uv run alembic upgrade head             # restores them
```

## 5.4 Schema and constraint inventory

```bash
uv run alembic upgrade head
uv run python - <<'PY'
import asyncio
import os
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

async def main() -> None:
    engine = create_async_engine(os.environ["ACTFLOW_TEST_DATABASE_URL"])
    async with engine.connect() as connection:
        for query in (
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'email_records'::regclass",
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'gmail_sync_states'::regclass",
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'action_executions'::regclass",
            "SELECT indexname, indexdef FROM pg_indexes WHERE tablename IN ('email_records', 'memory_record_embeddings', 'action_executions', 'gmail_sync_states')",
            "SELECT extname, extversion FROM pg_extension WHERE extname = 'vector'",
        ):
            for row in (await connection.execute(text(query))).all():
                print(row)
    await engine.dispose()

asyncio.run(main())
PY
```

## 5.5 Data-migration safety

```bash
# Capture the rows that e9b2c4d6f8a3 will delete, before applying it.
uv run python - <<'PY'
import asyncio
import os
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

async def main() -> None:
    engine = create_async_engine(os.environ["ACTFLOW_TEST_DATABASE_URL"])
    async with engine.connect() as connection:
        row = (await connection.execute(text(
            "SELECT count(*) FROM email_records WHERE user_id IS NULL"
        ))).scalar_one()
        print("unreachable rows that the migration will delete:", row)
    await engine.dispose()

asyncio.run(main())
PY

uv run alembic upgrade head
```

## 5.6 Focused database integration tests

```bash
# Requires ACTFLOW_TEST_DATABASE_URL; without it every case skips by design.
uv run pytest tests/test_action_reconciliation.py -q
uv run pytest tests/test_email_sync.py -q
uv run pytest tests/memory/test_embeddings.py -q
uv run pytest tests/test_notifications.py -q
uv run pytest tests/test_migration_static.py -q   # static, no database needed
```

## 5.7 Full backend suite with database access

```bash
uv run pytest tests -q
# Expect the previously skipped database cases to run instead of skipping.
```

## 5.8 Concurrency tests

```bash
# Row locks only mean something with two real connections.
uv run pytest tests/test_action_reconciliation.py -q -k "database"
uv run pytest tests/test_email_sync.py -q -k "database"
```

Proposed dedicated module: `backend/tests/db/test_postgres_verification.py`, one
test per scenario in §3, each using `isolated_database(migrate=True)` and the
`database_engine` fixture. It does not exist yet.

## 5.9 CI binding (repository convention)

CI pins the exact PostgreSQL service rather than trusting the URL:

```bash
export ACTFLOW_TEST_EXPECTED_SERVER_ADDRESS='127.0.0.1'
export ACTFLOW_TEST_EXPECTED_SYSTEM_IDENTIFIER='<pg_control_system system_identifier>'
uv run python -m tests.ci_database      # verifies the supplied service matches the pinned pair
```

Without the pair, the harness applies strict loopback checks and refuses any
non-local server.

---

# 6. Result recording template

| Scenario | Executed | DB state observed | API observed | Audit/log observed | Notes |
|---|---|---|---|---|---|
| PG-A1 | No | — | — | — | Not run |
| … | | | | | |

Until every row records an observation, the correct status for the database layer
is **"prepared, not verified"**.
