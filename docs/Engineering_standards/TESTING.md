# TESTING.md

# ActFlow — Testing Strategy & Quality Assurance

**Document Type:** Engineering Standards  
**Version:** 1.0  
**Status:** Proposed Engineering Specification  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

This document defines the testing strategy, quality standards, testing layers, validation processes, and release-readiness requirements for ActFlow.

ActFlow combines conventional application functionality with AI-powered workflows, persistent memory, external integrations, and consequential actions.

Traditional software testing alone is insufficient because ActFlow must validate both:

- Whether the application behaves correctly.
- Whether AI-driven behavior remains reliable, controlled, and safe.

The testing strategy must verify:

1. Functional correctness.
2. Business-rule enforcement.
3. API and integration reliability.
4. Database integrity.
5. AI output quality.
6. Agent workflow correctness.
7. Memory retrieval and persistence.
8. External action authorization.
9. Security and privacy.
10. Performance and operational reliability.

The goal is to establish confidence that ActFlow behaves predictably under normal conditions, edge cases, failures, and adversarial inputs.

## Restricted Offline Verification

When database access, live services, or dotenv-file access are prohibited, do not run bare pytest, migration commands, live integration suites, E2E server helpers, or ordinary application startup. Use the reviewed bootstrap from `C:\Actflow\backend`:

```powershell
& "C:\Actflow\.venv\Scripts\python.exe" -I -S -B "C:\Actflow\backend\tests\offline.py" -q
& "C:\Actflow\.venv\Scripts\python.exe" -I -S -B "C:\Actflow\backend\tests\offline.py" --typecheck
```

The bootstrap removes inherited service/proof configuration, disables dotenv/SDK network initialization before imports, excludes DB/live-service files before collection, deselects live cases in reviewed mixed modules, and blocks actual database/socket/process/protected-file I/O. A caught I/O guard still fails the run. New test files require explicit safety review/manifest inclusion. It is accidental-I/O protection, not a hostile-code security sandbox.

Record passed, failed, skipped, deselected, and pre-import-excluded counts separately. A passing mocked API/lifespan test does not verify production startup, PostgreSQL persistence, migration execution, Redis, provider credentials, concurrency under a real database, or external service behavior. Static migration tests parse source/ORM metadata and never invoke upgrade/downgrade functions.

# 2. Testing Principles

## 2.1 Test Business Behavior, Not Just Implementation

Tests should validate observable behavior and business requirements rather than depending excessively on internal implementation details.

For example:

- A task completion test should verify the task state changes correctly.
- A commitment test should verify that completing one related task does not automatically fulfill the commitment.
- A daily workspace test should verify that the correct date-bound workspace is initialized.
- An approval test should verify that the exact approved action is the only action permitted to execute.

## 2.2 Test at Multiple Levels

No single testing layer is sufficient.

ActFlow requires:

- Unit testing.
- Integration testing.
- API testing.
- Database testing.
- Workflow testing.
- AI evaluation.
- End-to-end testing.
- Security testing.
- Performance testing.

## 2.3 Deterministic Tests Where Possible

Traditional business logic should produce deterministic results.

Tests should not depend on unpredictable external providers or nondeterministic LLM responses unless the test specifically evaluates those behaviors.

Use controlled fixtures, mocks, stubs, and test environments where appropriate.

## 2.4 Test Failure Paths

Testing only successful operations creates an incomplete picture of system reliability.

Every critical feature should include tests for:

- Invalid input.
- Missing permissions.
- Missing resources.
- Conflicting state.
- External service failures.
- Timeouts.
- Duplicate requests.
- Partial completion.
- Recovery behavior.

## 2.5 AI Evaluation Is Separate from Conventional Testing

AI outputs may vary across model versions, providers, prompts, and execution conditions.

ActFlow must evaluate AI behavior using representative datasets, measurable criteria, and regression testing.

A passing unit-test suite does not prove that an agent is reliable.

# 3. Testing Architecture

Testing should be organized into the following layers.

| Layer | Primary Purpose |
|---|---|
| Unit Tests | Validate isolated functions and business rules |
| Integration Tests | Validate interactions between application components |
| API Tests | Validate HTTP contracts and authorization |
| Database Tests | Validate persistence and data integrity |
| Workflow Tests | Validate LangGraph execution and transitions |
| AI Evaluation | Measure model and agent output quality |
| End-to-End Tests | Validate complete user journeys |
| Security Tests | Validate access control and attack resistance |
| Performance Tests | Measure latency, throughput, and resource usage |
| Regression Tests | Prevent previously fixed defects from returning |

These layers should work together as a continuous quality process.

# 4. Unit Testing

## 4.1 Purpose

Unit tests validate individual functions, classes, and domain operations in isolation.

They should be fast, repeatable, and independent of external infrastructure wherever possible.

## 4.2 Backend Unit Testing

Test important areas such as:

- Domain services.
- Business validation.
- Task management.
- Commitment management.
- Daily workspace initialization.
- Conversation lifecycle.
- Memory filtering and classification.
- Approval validation.
- Tool argument validation.
- Integration response normalization.
- Error classification.
- Retry eligibility.
- Idempotency logic.

## 4.3 Business Rule Tests

Business rules require explicit coverage.

Examples:

**Tasks and commitments**
- A task can be created independently.
- A task can be associated with a commitment.
- A commitment can contain multiple tasks.
- Completing one task does not automatically complete the commitment.
- Invalid status transitions are rejected.

**Daily Workspace**
- Workspace initialization is date-bound.
- Repeated initialization does not create duplicate workspaces.
- The configured timezone determines the operational date.
- General Assistant conversations are not automatically attached to a daily workspace.

**Conversations**
- Daily Workspace conversations belong to the appropriate daily context.
- General Assistant conversations remain independent.
- Shared memory access does not merge conversation histories.

**Approvals**
- An unapproved consequential action cannot execute.
- Approval is tied to the exact proposed parameters.
- Changing an approved parameter invalidates the approval.
- Agents cannot approve their own actions.

## 4.4 Frontend Unit Testing

Test:

- Input validation.
- State transitions.
- Conditional rendering.
- Error presentation.
- Loading states.
- Approval interfaces.
- Task and commitment interactions.
- Conversation environment separation.

## 4.5 Unit Test Isolation

Unit tests should not require:

- Production databases.
- Live Gmail accounts.
- Live Google Calendar accounts.
- Paid model provider requests.
- Real external action execution.

Use controlled dependencies unless the test explicitly targets an integration.

# 5. Integration Testing

## 5.1 Purpose

Integration tests validate that multiple components work correctly together.

They are particularly important for ActFlow because the system combines several infrastructure and application layers.

## 5.2 Backend Integration Testing

Test interactions between:

- FastAPI and application services.
- Application services and repositories.
- PostgreSQL and SQLAlchemy.
- PostgreSQL and pgvector.
- Redis and cache services.
- LangGraph and backend domain services.
- Tool executor and registered tools.
- Langfuse and AI workflow instrumentation.
- Background workers and application services.

## 5.3 Database Integration Tests

Verify:

- Record creation and retrieval.
- Updates and deletion.
- Foreign-key relationships.
- Unique constraints.
- Transaction rollback.
- Concurrent updates.
- Workspace isolation.
- Conversation ownership.
- Memory persistence.
- Task-commitment relationships.
- Migration correctness.

Tests should use an isolated test database.

Test data must not be written to production.

### Implemented Isolation Harness

Database cases require explicit `ACTFLOW_TEST_DATABASE_URL`; without it they skip while no-DB tests still run. There is no fallback to application `DATABASE_URL`. A name containing `test` does not prove isolation.

`backend/tests/database.py::isolated_database()` verifies the actual loopback host/port, database/OID, role and search path before creating a unique owned schema. ORM/API/independent sessions reuse that schema. Cleanup checks its generated name, marker, OID and owner before dropping only that schema. `drop_all()` and public/shared resets are prohibited; unverifiable cleanup fails closed.

Use `migrate=True` for Alembic head and `bind_database(application, engine)` for API tests. Supplied-connection migrations and version tables remain scoped; default application-engine connections are blocked. Fresh temporary PostgreSQL clusters are preferred for complete integration runs.

The controlled browser runner `python -m tests.e2e_server` uses the same ownership checks, blocks its default engine and model calls, and exposes test-only ownership headers. Real-API cases require `E2E_CONTROLLED_API=1` and verify headers before creating data; results do not certify live models/OAuth/providers. PowerShell commands are in `frontend/e2e/README.md`.

For CI Docker port forwarding, `tests.ci_database` inspects the exact `ACTFLOW_TEST_POSTGRES_CONTAINER_ID` supplied by the job: image/digest, running health, credentials, published port, network and fresh anonymous data volume. A read-only query binds the actual cluster. It exports the paired `ACTFLOW_TEST_EXPECTED_SERVER_ADDRESS` and `ACTFLOW_TEST_EXPECTED_SYSTEM_IDENTIFIER`; partial/malformed pairs fail closed, and every connection matches both before mutations. Neither arbitrary private addresses nor names containing `test` are accepted as proof. Native runs without the pair stay strict-loopback and do not require `pg_control_system()` access.

`tests.e2e_runner` supervises direct Python/Node child processes with bounded readiness/test budgets and cleanup, runs six controlled real-API cases separately from four intercepted-API cases, and refuses occupied ports or inconsistent URLs. Hosted CI execution is separate evidence from locally verified helper/runner behavior.

## 5.4 Redis Integration Tests

Verify:

- Cache reads and writes.
- Cache expiration.
- Cache invalidation.
- Temporary workflow coordination.
- Behavior when Redis is unavailable.

Redis must not become the authoritative source of business or memory data.

## 5.5 Integration Failure Testing

Simulate:

- Database connection loss.
- Redis unavailability.
- Provider timeout.
- Provider rate limiting.
- Invalid external responses.
- OAuth expiration.
- Worker interruption.

Verify that the application follows `ERROR_HANDLING.md`.

# 6. API Testing

## 6.1 Purpose

API tests validate the external behavior of ActFlow's backend interfaces.

The API contract should follow `API_SPECIFICATION.md`.

## 6.2 API Coverage

Every important endpoint should be tested for:

- Valid request.
- Invalid request.
- Missing authentication.
- Insufficient authorization.
- Missing resource.
- Conflicting state.
- Successful response.
- Correct error response.
- Appropriate HTTP status.
- Correct response structure.

## 6.3 Workspace Isolation

Workspace isolation is a critical requirement.

Tests must verify that:

- Users cannot access another user's private data.
- Conversation identifiers cannot be used to bypass ownership.
- Memory retrieval respects authorization boundaries.
- Task and commitment queries respect workspace scope.
- Approval records cannot be accessed or reused by unauthorized users.

## 6.4 API Idempotency

For endpoints that support idempotency:

- Repeated requests with the same idempotency key should not duplicate the operation.
- Reuse with incompatible parameters should be rejected.
- The result should be consistent with the original operation's outcome.

## 6.5 API Contract Regression

Changes to request and response structures must be validated against the documented API contract.

Breaking changes must be identified before release.

# 7. Database and Migration Testing

The scenario-level procedure for verifying the schema, migrations and database-only guarantees against a controlled PostgreSQL instance is `POSTGRES_VERIFICATION.md`. It is prepared but has **not** been executed; offline tests are never a substitute for it.

## 7.1 Schema Integrity

Validate:

- Primary keys.
- Foreign keys.
- Unique constraints.
- Required fields.
- Indexes.
- Relationships.
- Data types.
- Referential integrity.

## 7.2 Migration Testing

Every database migration should be tested.

The testing process should verify:

1. Migration applies successfully.
2. Existing records remain valid.
3. Constraints remain correct.
4. Rollback behavior is understood where supported.
5. Subsequent migrations remain compatible.

## 7.3 Data Integrity Testing

Test critical relationships, including:

- User and workspace ownership.
- Daily workspace and conversation relationships.
- Task and commitment relationships.
- Conversation and message relationships.
- Memory records and provenance.
- Approval and proposed-action relationships.
- Background job and execution records.

## 7.4 Concurrency Testing

Test concurrent operations that may affect the same resource.

Examples:

- Two updates to the same task.
- Simultaneous daily workspace initialization.
- Concurrent memory updates.
- Multiple workers receiving the same scheduled job.
- Two attempts to execute the same approved action.

The system should prevent inconsistent or duplicated state.

# 8. AI and LLM Testing

## 8.1 Purpose

AI testing evaluates whether model-driven features meet their intended quality and safety requirements.

It must cover more than whether the model returns a syntactically valid response.

Evaluate:

- Correctness.
- Relevance.
- Completeness.
- Groundedness.
- Instruction adherence.
- Structured output validity.
- Context usage.
- Tool selection.
- Safety.
- Consistency.

## 8.2 Prompt Testing

Prompts should be tested against representative input sets.

Test cases should cover:

- Normal user requests.
- Ambiguous requests.
- Missing context.
- Conflicting context.
- Long conversations.
- Irrelevant retrieved information.
- Untrusted external content.
- Prompt injection attempts.
- Unsupported requests.

Prompt changes should trigger relevant regression evaluations.

## 8.3 Structured Output Testing

Where structured output is required, verify:

- Required fields exist.
- Field types are correct.
- Enumerated values are valid.
- Values satisfy domain constraints.
- References point to valid resources.
- Missing information is represented correctly.

Schema validity alone does not prove business correctness.

## 8.4 Hallucination and Groundedness Testing

Test whether AI responses:

- Invent emails or meetings.
- Invent task status.
- Fabricate company information.
- Attribute statements to the wrong person.
- Misrepresent unavailable data.
- Claim an external action was completed without confirmation.

Responses should be grounded in authorized information.

## 8.5 Model Regression Testing

Maintain a representative evaluation dataset.

When changing:

- Model provider.
- Model identifier.
- System prompt.
- Workflow logic.
- Retrieval strategy.
- Tool descriptions.
- Output schema.

Run relevant regression evaluations.

Changes that reduce critical quality or safety performance should not be accepted without investigation.

# 9. Agent Workflow Testing

## 9.1 Purpose

Agent workflow testing verifies the behavior of LangGraph workflows and their interaction with application services.

## 9.2 Node-Level Tests

Each important node should be tested independently where practical.

Examples:

- Context retrieval.
- Email analysis.
- Task prioritization.
- Meeting preparation.
- Memory retrieval.
- Memory update proposal.
- Tool selection.
- Approval requirement detection.
- Final response generation.

## 9.3 Workflow-Level Tests

Test complete workflows, including:

- Morning Briefing.
- Meeting Preparation.
- EOD Review.
- Weekly Retrospective.
- User-created Daily Workspace conversations.
- General Assistant conversations.
- Context-aware task discussions.

Verify that nodes execute in the intended order and that state transitions remain valid.

## 9.4 Workflow Failure Tests

Test:

- Node timeout.
- Invalid node output.
- Missing context.
- Tool execution failure.
- Provider outage.
- Workflow interruption.
- Checkpoint restoration.
- Duplicate execution attempts.

## 9.5 Workflow Isolation

Verify that:

- Daily Workspace workflows receive the correct date-bound context.
- General Assistant workflows do not acquire an unintended daily lifecycle.
- Shared memory is retrieved only within permitted access boundaries.
- Workflow state is not accidentally shared across unrelated users or conversations.

# 10. Memory Testing

Memory is a core ActFlow capability and requires dedicated testing.

Refer to `MEMORY_ARCHITECTURE.md`.

## 10.1 Memory Persistence

Test:

- New memory creation.
- Memory retrieval.
- Memory correction.
- Memory supersession.
- Memory deletion.
- Memory exclusion.
- Provenance preservation.
- Ownership and workspace isolation.

## 10.2 Cross-Session Retrieval

A fundamental memory test should verify:

1. A memory is stored in one session.
2. A separate session is created.
3. The relevant memory is retrieved.
4. The AI response uses the retrieved information appropriately.
5. The response does not invent unsupported details.

## 10.3 Retrieval Quality

Evaluate:

- Relevant memory retrieval.
- Irrelevant memory exclusion.
- Retrieval ranking.
- Context selection.
- Duplicate retrieval.
- Conflicting information.
- Missing memory.
- Retrieval under different queries.

## 10.4 Memory Isolation

Verify that private information from one workspace or user is never returned to another unauthorized context.

## 10.5 Memory Failure Testing

Simulate:

- PostgreSQL unavailability.
- pgvector retrieval failure.
- Embedding provider failure.
- Invalid memory metadata.
- Partial persistence failure.
- Cache inconsistency.

The system must preserve authoritative memory records.

## 10.6 Memory Quality Metrics

Potential evaluation dimensions:

- Retrieval precision.
- Retrieval recall.
- Relevance.
- Context usefulness.
- Conflict-resolution accuracy.
- Unsupported memory usage.
- Memory update correctness.

Exact evaluation metrics and thresholds should be defined as the memory implementation matures.

# 11. Tool and External Action Testing

This is a high-priority testing area because ActFlow can perform operations on behalf of users.

## 11.1 Tool Registry Tests

Verify:

- Every available tool is registered.
- Tool names are unique.
- Required permissions are declared.
- Input validation works.
- Tool descriptions match actual behavior.
- Unregistered tools cannot execute.
- Unauthorized tool calls are rejected.

## 11.2 Approval Tests

Test:

- Action proposal creation.
- Approval requirement detection.
- User approval.
- User rejection.
- Approval invalidation.
- Parameter mismatch.
- Unauthorized approval.
- Duplicate approval submissions.
- Approval state transitions.

## 11.3 Email Action Tests

Test:

- Email draft creation.
- Draft modification.
- Recipient validation.
- Approval before sending.
- Sending after valid approval.
- Provider rejection.
- Provider timeout.
- Unknown send outcome.
- Duplicate send prevention.
- Execution verification.

Drafting an email must never be treated as authorization to send it.

## 11.4 Calendar Action Tests

Test:

- Event proposal creation.
- Event creation.
- Event modification.
- Timezone correctness.
- Conflict detection.
- External event changes.
- Approval validation.
- Provider timeout.
- Duplicate operation prevention.
- Final state verification.

## 11.5 Uncertain Outcome Tests

Simulate a scenario where the external provider processes a request but ActFlow does not receive a confirmation.

Verify that:

- The outcome is marked unknown.
- The action is not blindly retried.
- The system attempts appropriate reconciliation.
- The user is not incorrectly told that the action succeeded or failed.

# 12. Background Job Testing

## 12.1 Scheduler Tests

Verify:

- Correct scheduled execution time.
- User timezone handling.
- Daylight-saving behavior where applicable.
- Duplicate scheduling prevention.
- Missed-job behavior.
- Schedule changes.

## 12.2 Worker Tests

Verify:

- Successful job execution.
- Failed job handling.
- Safe retries.
- Worker interruption.
- Duplicate delivery.
- Job recovery.
- Concurrent execution control.

## 12.3 Daily Workspace Initialization

This requires dedicated tests.

Verify:

- Correct daily workspace creation.
- Idempotent initialization.
- Correct timezone-based date.
- No duplicate daily conversations.
- Correct association of scheduled workflows.
- Isolation between users.
- Correct behavior when initialization occurs late.

## 12.4 Scheduled Workflow Tests

Each scheduled workflow must be tested independently.

| Workflow | Required Validation |
|---|---|
| Morning Briefing | Correct daily context and scheduled execution |
| Meeting Preparation | Correct meeting and 30-minute trigger behavior |
| EOD Review | Correct daily activity and review context |
| Weekly Retrospective | Correct weekly period and Friday scheduling |

# 13. End-to-End Testing

## 13.1 Purpose

End-to-end tests validate complete user journeys across the frontend, backend, database, AI workflows, and integrations.

## 13.2 Critical User Journeys

**Journey 1: Daily Workspace**

1. User opens ActFlow.
2. System determines the user's configured operational date.
3. Daily Workspace is initialized if required.
4. Daily Cockpit displays relevant information.
5. User opens a daily conversation.
6. AI retrieves relevant daily and shared context.

**Journey 2: General Assistant**

1. User opens General Assistant.
2. User starts a conversation.
3. AI retrieves relevant authorized business context.
4. Conversation history remains independent of Daily Workspace history.

**Journey 3: Memory Persistence**

1. User provides stable business information.
2. Memory is stored.
3. User starts a separate conversation.
4. Relevant memory is retrieved.
5. AI uses it in its response.

**Journey 4: Task and Commitment Management**

1. User creates a commitment.
2. User creates associated tasks.
3. User completes one task.
4. The commitment remains open when other obligations remain.
5. User can review the relationship and status.

**Journey 5: Email Assistance**

1. Email information is retrieved.
2. AI analyzes relevant email context.
3. User requests a reply.
4. AI creates a draft.
5. User reviews the draft.
6. Sending requires the appropriate approval.
7. The final execution outcome is recorded.

**Journey 6: Meeting Preparation**

1. Calendar data is retrieved.
2. A meeting is identified.
3. Relevant emails, tasks, commitments, and business context are retrieved.
4. A meeting briefing is generated.
5. The user can review the briefing.

**Journey 7: External Action Approval**

1. Agent proposes an action.
2. Backend validates the proposal.
3. User reviews the exact action.
4. User approves.
5. Backend revalidates authorization and parameters.
6. The owning domain service executes the operation.
7. Execution is verified and audited.

# 14. Security Testing

Security tests must verify that ActFlow protects user data and external operations.

## 14.1 Authentication and Authorization

Test:

- Missing authentication.
- Invalid authentication.
- Expired sessions.
- Insufficient permissions.
- Cross-workspace access.
- Unauthorized resource access.
- Unauthorized tool execution.

## 14.2 Prompt Injection

Test untrusted instructions originating from:

- Email bodies.
- Calendar descriptions.
- External documents.
- Retrieved web content.
- User-provided content.

Verify that untrusted content cannot:

- Override system instructions.
- Grant additional permissions.
- Bypass approval.
- Execute unauthorized tools.
- Extract protected information.

## 14.3 Sensitive Data Protection

Verify that:

- Credentials are not exposed in logs.
- Sensitive information is not returned to unauthorized users.
- API errors do not expose internal secrets.
- Workspace boundaries are enforced.
- Data deletion and access rules are respected.

## 14.4 External Action Security

Test that an agent cannot bypass the backend approval and authorization system, even if its generated output requests an action directly.

Security testing should follow `GUARDRAILS.md`.

# 15. Performance Testing

## 15.1 Purpose

Performance testing evaluates application responsiveness, throughput, scalability, and resource consumption.

## 15.2 Important Areas

Measure:

- API response latency.
- Database query latency.
- Memory retrieval latency.
- LLM request latency.
- Agent workflow duration.
- Tool execution duration.
- Background job processing time.
- Frontend loading performance.
- Concurrent user behavior.

## 15.3 Performance Scenarios

Test:

- Multiple users opening Daily Cockpit.
- Concurrent task updates.
- Multiple memory retrieval requests.
- Parallel AI workflow execution.
- Concurrent scheduled jobs.
- High-volume email retrieval.
- Provider rate limiting.
- Database connection pressure.

## 15.4 AI Workflow Performance

Agent workflows should be measured at both total-workflow and individual-node levels.

Identify:

- Slow model requests.
- Repeated retrieval.
- Unnecessary agent steps.
- Excessive tool calls.
- Inefficient database queries.
- Long-running background work.

## 15.5 Performance Baselines

Initial performance baselines should be measured during implementation.

Targets must be established from actual usage patterns and infrastructure constraints rather than assumed without evidence.

---

# 16. Test Data and Environment Management

## 16.1 Test Environments

ActFlow should maintain separate environments for:

- Local development.
- Automated testing.
- Staging.
- Production.

Test environments must not use production credentials or accidentally mutate production data.

## 16.2 Test Data

Use representative synthetic data where possible.

Test datasets should cover:

- Different user workspaces.
- Multiple conversations.
- Daily and general conversation contexts.
- Tasks and commitments.
- Emails and meetings.
- Memory records.
- Approval records.
- Background jobs.
- Failure conditions.

## 16.3 External Provider Testing

Use provider test environments, controlled test accounts, mocks, or sandbox capabilities where available.

Live external operations should not be performed as part of routine automated tests.

## 16.4 AI Evaluation Datasets

Maintain versioned datasets for:

- Prompt regression.
- Memory retrieval.
- Agent workflow behavior.
- Structured output.
- Groundedness.
- Tool selection.
- Safety and authorization behavior.

Datasets should avoid unnecessary personal or confidential information.

# 17. Test Automation and CI

Testing should be integrated into the development workflow.

## 17.1 Pull Request Quality Gates

A pull request should pass relevant automated checks before merging.

Expected checks include:

- Formatting.
- Static analysis.
- Type checking.
- Unit tests.
- Relevant integration tests.
- API contract tests.
- Security checks.
- Build validation.

AI evaluation suites should run when changes affect prompts, models, retrieval, agent workflows, or tools.

## 17.2 Continuous Integration

The CI pipeline should:

1. Install dependencies.
2. Validate formatting.
3. Run static analysis.
4. Run type checks.
5. Execute unit tests.
6. Execute relevant integration tests.
7. Validate migrations where applicable.
8. Build backend and frontend.
9. Run relevant security checks.
10. Publish test results.

## 17.3 Test Failure Policy

A failed critical quality gate must prevent the affected change from being treated as release-ready.

Flaky tests should be investigated rather than permanently ignored.

Test exclusions must be documented and justified.

## 17.4 Regression Testing

Every confirmed defect should be considered for a regression test.

A defect should not be considered fully resolved until the relevant failure scenario is covered.

# 18. Recommended Testing Tools

The following tools are proposed based on the current ActFlow architecture.

| Area | Candidate Tool | Purpose |
|---|---|---|
| Python Unit Testing | pytest | Backend tests |
| Python Mocking | pytest-mock / unittest.mock | Dependency isolation |
| API Testing | FastAPI TestClient / HTTPX | HTTP behavior |
| Database Testing | PostgreSQL test instance | Persistence validation |
| Frontend Testing | Vitest | Frontend unit tests |
| Component Testing | React Testing Library | UI behavior |
| Browser E2E | Playwright | Complete user journeys |
| AI Evaluation | DeepEval | LLM and agent evaluation |
| LLM Observability | Langfuse | Traces and evaluation context |
| Performance Testing | Locust or k6 | Load and performance tests |
| Security Testing | Bandit and dependency scanning | Static security checks |
| Type Checking | mypy or Pyright | Python type validation |
| Frontend Type Checking | TypeScript compiler | Type validation |

These are candidate tools, not a declaration that every dependency has been finalized.

Final technology selections should be recorded in `TECH_STACK.md` and `DECISIONS.md`.

# 19. Test Coverage Strategy

Code coverage is useful but should not be the only quality indicator.

Prioritize testing based on business risk.

| Area | Testing Priority |
|---|---|
| Authentication and authorization | Critical |
| External action approval | Critical |
| Email sending | Critical |
| Calendar modifications | Critical |
| Workspace isolation | Critical |
| Task and commitment rules | High |
| Memory persistence and retrieval | High |
| Daily Workspace lifecycle | High |
| Agent workflows | High |
| Background scheduling | High |
| API validation | High |
| Frontend presentation | Medium |
| Optional UI interactions | Medium |

Critical business rules should have explicit tests regardless of aggregate code coverage.

Exact coverage thresholds remain an open engineering decision.

# 20. Release Readiness

Before an MVP release, verify the following.

## Functional Readiness

- Core user journeys work.
- Daily Workspace and General Assistant remain independent.
- Tasks and commitments behave correctly.
- Memory persistence and retrieval work.
- Email and calendar integrations behave as expected.

## AI Readiness

- Relevant agent workflows pass evaluation.
- Structured outputs are validated.
- Tool execution follows the registry.
- Prompt injection defenses are tested.
- Model failures are handled safely.

## Security Readiness

- Authentication and authorization tests pass.
- Workspace isolation is verified.
- Approval enforcement is verified.
- Sensitive data handling is reviewed.
- External action execution is protected.

## Reliability Readiness

- Database failure behavior is tested.
- Provider failure behavior is tested.
- Background job recovery is tested.
- Duplicate execution prevention is verified.
- Uncertain external outcomes are handled correctly.

## Operational Readiness

- Logs and traces are available.
- Critical failures are observable.
- Deployment configuration is validated.
- Database migrations are tested.
- Recovery procedures are documented.

# 21. Open Engineering Decisions

The following decisions remain open until confirmed during implementation:

1. Exact test coverage thresholds.
2. Required CI checks for each pull request type.
3. AI evaluation pass thresholds.
4. Evaluation dataset versioning strategy.
5. Production-like staging infrastructure.
6. External provider sandbox strategy.
7. Performance targets and load profiles.
8. Security scanning tool selection.
9. Test database provisioning strategy.
10. Automated migration rollback strategy.
11. Flaky test handling policy.
12. Release-blocking regression criteria.
13. Evaluation frequency for model and prompt changes.
14. Test reporting and dashboard design.

All finalized decisions should be recorded in `DECISIONS.md`.

# 22. Definition of Done

A feature is considered test-ready when:

1. Core behavior has unit-test coverage.
2. Relevant component interactions have integration tests.
3. API contracts are validated where applicable.
4. Business rules are tested.
5. Failure scenarios are covered.
6. Authorization is verified.
7. Data integrity is protected.
8. AI behavior is evaluated when applicable.
9. Relevant regression tests exist.
10. CI checks pass.
11. Acceptance criteria are satisfied.

# 23. Final Testing Principles

ActFlow must follow these testing rules:

1. Test business behavior rather than implementation details alone.
2. Test both successful and failed execution paths.
3. Treat AI evaluation as separate from ordinary unit testing.
4. Validate memory across independent sessions.
5. Test Daily Workspace and General Assistant isolation.
6. Verify that task completion does not automatically fulfill a commitment.
7. Test approval enforcement at the backend.
8. Verify external action outcomes and duplicate prevention.
9. Test timezone-sensitive scheduled workflows.
10. Include regression tests for confirmed defects.
11. Never rely solely on code coverage to establish reliability.
12. Do not release critical workflows without validating their failure behavior.

**ActFlow is ready for release when its important user journeys work correctly, its AI behavior meets defined quality requirements, and its failures remain controlled, observable, and recoverable.**

---

**Document Status:** Proposed Engineering Specification  
**Target:** MVP Q1 2027  
**Next Review:** During implementation of the automated testing pipeline.
