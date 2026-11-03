# ERROR_HANDLING.md

# ActFlow — Error Handling & Failure Management

**Document Type:** Engineering Standards  
**Version:** 1.0  
**Status:** Proposed Engineering Specification  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

This document defines how ActFlow detects, classifies, handles, reports, recovers from, and records errors across the application.

ActFlow combines traditional backend services, AI agents, external integrations, persistent memory, background workers, and consequential business operations.

Failures can occur at multiple levels:

- API requests.
- Authentication and authorization.
- Database operations.
- AI model requests.
- Agent workflows.
- Tool execution.
- Memory retrieval and updates.
- Email and calendar integrations.
- Background jobs.
- External action execution.
- Frontend interactions.

The system must handle these failures predictably without corrupting business state, silently losing work, or misleading users.

The objectives are:

1. Maintain application reliability.
2. Preserve data integrity.
3. Prevent unauthorized operations.
4. Make failures understandable.
5. Support safe recovery and retries.
6. Avoid duplicate external actions.
7. Maintain observability and auditability.
8. Provide clear user-facing feedback.

# 2. Core Error Handling Principles

## 2.1 Fail Explicitly

Failures must be represented explicitly.

The application must not silently convert failed operations into successful results.

Examples:

- A failed email retrieval must not be represented as an empty inbox.
- A failed calendar request must not be interpreted as no scheduled meetings.
- A failed memory retrieval must not be represented as proof that no memory exists.
- An unsuccessful email send must not be reported as successfully sent.

## 2.2 Preserve Data Integrity

Errors must not leave application state in an invalid condition.

All state-changing operations must define:

- Validation requirements.
- Transaction boundaries.
- Failure behavior.
- Recovery behavior.
- Audit requirements.

## 2.3 Distinguish Failure from Uncertainty

An operation may fail, succeed, or have an unknown outcome.

This distinction is particularly important for external operations.

For example, if an email provider times out after receiving a send request, ActFlow may not know whether the email was delivered.

The application must represent this as an uncertain execution outcome rather than automatically treating it as failure or success.

## 2.4 Errors Must Not Bypass Security

Error recovery must never bypass:

- Authentication.
- Authorization.
- Workspace isolation.
- Approval requirements.
- Domain validation.
- Tool execution policies.

## 2.5 Keep User Messages Safe

Users should receive meaningful explanations without internal technical details.

Internal logs may contain diagnostic information, but user-facing errors must not expose:

- Stack traces.
- Database queries.
- Provider credentials.
- Internal tokens.
- Sensitive system configuration.
- Private data belonging to another user.

## 2.6 Retry Only When Safe

Not every failure should trigger a retry.

Retries must consider:

- Whether the operation is idempotent.
- Whether the external provider may already have processed the request.
- Whether the failure is temporary.
- Whether the retry limit has been reached.
- Whether the operation remains authorized.

---

# 3. Error Classification

ActFlow should maintain a consistent application-wide error classification system.

## 3.1 Error Categories

| Category | Description | Example |
|---|---|---|
| Validation Error | Input or business data is invalid | Invalid task parameters |
| Authentication Error | User identity cannot be established | Expired authentication |
| Authorization Error | User lacks required permission | Access to another workspace |
| Not Found Error | Requested resource does not exist or is inaccessible | Missing conversation |
| Conflict Error | Requested operation conflicts with current state | Invalid status transition |
| Rate Limit Error | Request or provider quota exceeded | LLM provider throttling |
| External Integration Error | External provider operation failed | Gmail API unavailable |
| AI Model Error | Model request or response failed | Model timeout |
| Agent Workflow Error | Agent execution could not complete | Workflow node failure |
| Tool Execution Error | Registered tool execution failed | Tool validation failure |
| Database Error | Persistence operation failed | Database connection loss |
| Background Job Error | Scheduled or asynchronous processing failed | Morning briefing job failure |
| Internal System Error | Unexpected application failure | Unhandled exception |

These categories should be represented consistently across backend services and observability systems.

## 3.2 Error Severity

Errors should also have an operational severity.

| Severity | Meaning | Example |
|---|---|---|
| Low | Expected and recoverable condition | Optional context unavailable |
| Medium | Feature partially unavailable | One integration temporarily unavailable |
| High | Important operation failed | Task update could not be persisted |
| Critical | Security, integrity, or major operational risk | Unauthorized external action attempt |

Severity should reflect actual impact, not merely the exception type.

## 3.3 Error Ownership

Every error should have a responsible component.

| Error Source | Primary Owner |
|---|---|
| HTTP request validation | API Layer |
| Authentication | Security Layer |
| Business validation | Owning Domain Service |
| Database persistence | Repository / Persistence Layer |
| LLM request | Model Access Layer |
| Agent workflow | AI Workflow Layer |
| Tool execution | Tool Executor |
| Gmail integration | Email Integration Layer |
| Calendar integration | Calendar Integration Layer |
| Background job | Worker Layer |
| Frontend interaction | Frontend Application Layer |

Errors should be handled as close as practical to their source while preserving the appropriate application-level context.

---

# 4. Standard Error Structure

ActFlow should use a consistent internal error representation.

A normalized application error should support the following conceptual fields:

| Field | Purpose |
|---|---|
| Error Code | Stable machine-readable identifier |
| Category | Error classification |
| Message | Safe descriptive message |
| HTTP Status | Applicable HTTP response status |
| Retryable | Whether retry may be appropriate |
| Severity | Operational importance |
| Correlation ID | Request or workflow correlation |
| Details | Safe structured diagnostic context |
| Timestamp | Time of occurrence |
| Component | Originating application component |

Additional fields may be included when needed.

## 4.1 Error Codes

Error codes should be stable and descriptive.

Examples:

| Error Code | Meaning |
|---|---|
| `AUTHENTICATION_REQUIRED` | Authentication is missing or invalid |
| `PERMISSION_DENIED` | Required permission is unavailable |
| `RESOURCE_NOT_FOUND` | Requested resource was not found |
| `VALIDATION_FAILED` | Input validation failed |
| `STATE_CONFLICT` | Operation conflicts with current state |
| `DATABASE_UNAVAILABLE` | Database cannot be reached |
| `LLM_PROVIDER_UNAVAILABLE` | Model provider is unavailable |
| `LLM_RESPONSE_INVALID` | Model response failed validation |
| `AGENT_WORKFLOW_FAILED` | Agent workflow could not complete |
| `TOOL_EXECUTION_FAILED` | Registered tool execution failed |
| `INTEGRATION_UNAVAILABLE` | External integration is unavailable |
| `APPROVAL_REQUIRED` | Explicit approval is required |
| `APPROVAL_INVALIDATED` | Approval no longer matches the proposed action |
| `EXTERNAL_ACTION_UNCERTAIN` | External execution outcome cannot be confirmed |
| `RATE_LIMIT_EXCEEDED` | Request quota has been exceeded |

Error codes must not be reused for unrelated conditions.

---

# 5. Backend Error Handling

## 5.1 API Layer

The API layer must translate application errors into appropriate HTTP responses.

Responsibilities:

- Validate incoming requests.
- Identify authentication failures.
- Delegate business operations.
- Convert known application exceptions into standardized responses.
- Prevent internal exceptions from leaking to clients.

API handlers should not independently implement complex recovery logic for domain operations.

## 5.2 Application Layer

The application layer coordinates use cases.

It should:

- Propagate known domain errors.
- Handle orchestration failures.
- Apply appropriate compensation where designed.
- Preserve correlation context.
- Avoid suppressing failures.

## 5.3 Domain Layer

Domain services should raise meaningful business errors.

Examples:

- Invalid task transition.
- Commitment cannot be fulfilled.
- Email operation is not permitted.
- Approval does not match the requested operation.
- Requested resource belongs to another workspace.

Domain errors should remain independent of HTTP-specific response formatting.

## 5.4 Repository Layer

Repository operations must distinguish between:

- Missing records.
- Constraint violations.
- Transaction failures.
- Database connectivity problems.
- Unexpected persistence errors.

Low-level database exceptions should be translated into appropriate application-level errors where necessary.

Raw database exceptions should not be exposed to users.

---

# 6. HTTP Status Code Standards

ActFlow should use standard HTTP status codes consistently.

| Status | Usage |
|---|---|
| 200 | Successful request |
| 201 | Resource created |
| 202 | Accepted for asynchronous processing |
| 204 | Successful operation with no response body |
| 400 | Invalid request |
| 401 | Authentication required or invalid |
| 403 | Authenticated user lacks permission |
| 404 | Resource not found or intentionally inaccessible |
| 409 | Resource or state conflict |
| 413 | Request payload too large |
| 422 | Request structure or validation failure |
| 429 | Rate limit exceeded |
| 500 | Unexpected internal error |
| 502 | Invalid or failed upstream response |
| 503 | Service temporarily unavailable |
| 504 | Upstream timeout |

The final status code must reflect the actual failure semantics.

A provider timeout does not automatically mean every operation should return the same status. The application should distinguish upstream failures from uncertain external execution outcomes.

---

# 7. Database Error Handling

## 7.1 Connection Failures

If PostgreSQL becomes unavailable:

- Stop operations that require persistence.
- Return an appropriate temporary-unavailability response.
- Record diagnostic information.
- Avoid repeatedly overwhelming the database.
- Restore normal processing after connectivity is recovered.

The application must not report successful durable mutations when persistence has failed.

## 7.2 Transaction Failures

If a transaction fails:

- Roll back the transaction.
- Release database resources.
- Record relevant diagnostic context.
- Return a normalized application error.

Partially committed business operations must be prevented through appropriate transaction design.

## 7.3 Constraint Violations

Database constraints must be respected.

Examples include:

- Duplicate unique identifiers.
- Invalid foreign-key relationships.
- Missing required values.
- Invalid data relationships.

Expected constraint violations should be converted into understandable application errors.

## 7.4 Database Recovery

Automatic recovery should be limited to safe operations.

A transaction that may have partially completed must not be blindly repeated.

The system should verify persisted state before attempting recovery.

---

# 8. AI and LLM Error Handling

AI services introduce failures that are different from traditional application errors.

## 8.1 Model Provider Failures

Possible failure conditions:

- Provider unavailable.
- Request timeout.
- Authentication failure.
- Rate limit exceeded.
- Invalid request.
- Context length exceeded.
- Model unavailable.
- Invalid response.
- Empty response.

These should be classified separately from ordinary business errors.

## 8.2 Retry Policy

Retry may be appropriate for temporary provider failures.

It should not be applied automatically to:

- Invalid model requests.
- Invalid credentials.
- Unsupported model identifiers.
- Invalid response schemas.
- Permanent quota or permission failures.

Retries must be bounded and observable.

## 8.3 Model Fallback

If a primary model fails, a fallback model may be considered according to `MODEL_ROUTING.md`.

Fallback must preserve:

- Required capability.
- Output schema compatibility.
- Security requirements.
- Quality requirements.
- Context availability.

A fallback model must not silently weaken a critical operation's safety requirements.

## 8.4 Invalid Model Output

If model output fails schema validation:

1. Reject the invalid output.
2. Record the validation failure.
3. Apply a bounded correction or regeneration strategy if appropriate.
4. Validate the new output.
5. Stop if validation continues to fail.

Invalid model output must never be treated as a valid business operation.

## 8.5 Model Unavailability

If the model provider is unavailable, ActFlow should degrade gracefully where possible.

For example:

- Previously stored tasks may remain accessible.
- Existing calendar information may remain available if already retrieved and still valid.
- Users may continue manual operations that do not require the unavailable model.

The application must clearly identify AI-dependent features that cannot currently execute.

---

# 9. Agent Workflow Error Handling

## 9.1 Workflow-Level Failure

Every LangGraph workflow must define how failures affect its execution.

Possible outcomes:

- Successful completion.
- Partial completion.
- Recoverable failure.
- Permanent failure.
- Interrupted execution.
- Awaiting user approval.
- Unknown external execution outcome.

These outcomes must not be collapsed into a generic success or failure state.

## 9.2 Node-Level Failure

Each important workflow node should have a defined responsibility and failure behavior.

If a node fails:

- Capture the failure context.
- Determine whether the node can safely retry.
- Preserve valid workflow state.
- Avoid executing dependent nodes with invalid data.
- Return a meaningful outcome.

## 9.3 Partial Workflow Completion

A workflow may complete some steps while another step fails.

For example, a Morning Briefing may successfully retrieve tasks but fail to retrieve email information.

ActFlow should distinguish:

- Complete briefing.
- Partial briefing.
- Failed briefing.

The user must be informed when important context is unavailable.

## 9.4 Workflow Checkpointing

Long-running workflows should use appropriate checkpointing.

The system should preserve enough information to support controlled resumption.

Resumption must revalidate:

- Current user authorization.
- Current resource state.
- Approval validity.
- External integration availability.
- Relevant workflow dependencies.

Previously captured authorization must not be assumed permanently valid.

## 9.5 Infinite Loops and Repeated Failures

Agent workflows must have bounded execution.

Controls should include:

- Maximum execution steps.
- Tool invocation limits.
- Time limits.
- Retry limits.
- Recursion prevention.
- Token or cost budgets where appropriate.

Exact thresholds should be configured and recorded as implementation decisions.

---

# 10. Tool Execution Error Handling

Tool execution must follow `TOOL_REGISTRY.md`.

## 10.1 Tool Failure Categories

Examples:

- Tool not registered.
- Tool unavailable to the agent.
- Invalid arguments.
- Authorization failure.
- Approval required.
- Approval invalidated.
- Domain service failure.
- External integration failure.
- Execution timeout.
- Result validation failure.

## 10.2 Tool Result Handling

Tool outputs should use consistent structured result representations.

The agent must be able to distinguish:

- Successful result.
- Empty result.
- Validation failure.
- Permission failure.
- Temporary unavailability.
- Permanent failure.
- Uncertain execution.

An empty result must never be used to hide an execution failure.

## 10.3 Tool Retry

Retries must follow the tool's execution classification.

Read-only operations may often be retried when safe.

State-changing operations require idempotency or explicit state verification before retry.

## 10.4 Unauthorized Tool Calls

Unauthorized tool calls must be rejected by the backend.

The system should record the relevant security event without exposing sensitive implementation details to the agent.

---

# 11. External Integration Error Handling

ActFlow integrates with external providers such as Gmail and Google Calendar.

These providers operate outside ActFlow's direct control.

## 11.1 Integration Failure Categories

| Failure | Example |
|---|---|
| Authentication | OAuth token expired |
| Authorization | Required permission revoked |
| Rate Limit | Provider request quota exceeded |
| Timeout | Provider response not received |
| Network | Connection failure |
| Validation | Provider rejects request |
| Resource Conflict | Event changed externally |
| Provider Outage | External service unavailable |
| Partial Response | Some requested information unavailable |

## 11.2 Integration Degradation

When an integration fails:

- Preserve unrelated application functionality.
- Identify the affected feature.
- Avoid presenting stale information as current.
- Record integration health.
- Provide a clear recovery path where appropriate.

## 11.3 OAuth and Permission Failures

When credentials expire or permissions are revoked:

1. Stop affected provider operations.
2. Mark the integration as requiring attention.
3. Notify the user appropriately.
4. Provide a reconnection path.
5. Resume normal operation only after authorization is restored.

Do not repeatedly retry invalid credentials.

## 11.4 External Data Conflicts

External data may change after ActFlow retrieves it.

Before consequential updates, verify that the relevant resource remains compatible with the proposed action.

For example, a calendar event may have been modified by the user outside ActFlow.

ActFlow must not blindly overwrite newer external state.

---

# 12. Consequential External Action Failures

This section is especially important because ActFlow can send emails and modify calendar events.

## 12.1 Separate Proposal and Execution

The system must distinguish:

1. Action proposal.
2. User approval.
3. Backend validation.
4. External execution.
5. Execution verification.
6. Final status reporting.

Failure at any stage must be represented explicitly.

## 12.2 Approval Errors

Possible conditions:

- Approval missing.
- Approval expired, if expiration is implemented.
- Approval revoked.
- Approval belongs to another user.
- Approved parameters differ from execution parameters.
- Resource state changed after approval.
- User no longer has required permission.

If approval is invalid, execution must stop.

## 12.3 Execution Timeout

A timeout during an external action does not prove that the action failed.

For example, an email send request may reach the provider even if ActFlow does not receive the response.

In this situation:

- Mark the operation as uncertain.
- Preserve the action identifier and execution metadata.
- Do not blindly repeat the operation.
- Check provider state where supported.
- Resolve the outcome before permitting another execution.

## 12.4 Duplicate Prevention

Consequential actions must use appropriate idempotency and duplicate-detection mechanisms.

The same approved action must not execute repeatedly because of:

- Worker retries.
- API retries.
- Network interruptions.
- Workflow resumption.
- Duplicate user submissions.

## 12.5 Execution Verification

ActFlow must verify external execution where the provider supports meaningful confirmation.

The system must distinguish:

- Requested.
- Accepted by provider.
- Confirmed executed.
- Failed.
- Unknown outcome.

Do not claim delivery or completion beyond what the provider actually confirms.

## 12.6 Audit Requirements

Important external action failures must be recorded in the durable audit system.

The record should include:

- Actor.
- Action type.
- Target resource.
- Approval reference.
- Execution attempt.
- Outcome.
- Timestamp.
- Correlation identifier.
- Relevant error category.

Sensitive content should not be copied unnecessarily into audit records.

---

# 13. Background Job Error Handling

ActFlow uses scheduled and asynchronous workflows.

Examples:

- Morning Briefing at 8:00 AM.
- Meeting Preparation 30 minutes before a meeting.
- EOD Review at 5:30 PM.
- Weekly Retrospective on Friday at 5:00 PM.

All scheduled times must respect the user's configured timezone.

## 13.1 Scheduler and Worker Separation

The scheduler determines when work is due.

Workers execute the actual business processing.

A scheduling failure must not be confused with a workflow execution failure.

## 13.2 Job States

Background jobs should support explicit states.

| State | Meaning |
|---|---|
| Pending | Waiting to be executed |
| Scheduled | Execution time has been determined |
| Running | Worker is processing the job |
| Completed | Job completed successfully |
| Partially Completed | Some operations completed |
| Retry Pending | Eligible for a safe retry |
| Failed | Job failed |
| Cancelled | Job was cancelled |
| Outcome Unknown | External operation outcome cannot be confirmed |

Exact state transitions should be defined during implementation.

## 13.3 Retry Strategy

Retries should be bounded and use controlled backoff.

The retry policy must account for:

- Job type.
- Error category.
- Idempotency.
- Execution history.
- User-visible impact.

## 13.4 Duplicate Job Prevention

Scheduled jobs must be idempotent.

For example, a user's Morning Briefing should not be duplicated simply because the scheduler or worker processes the same scheduled event more than once.

Job identity should include the relevant user, workflow, scheduled occurrence, and other necessary uniqueness dimensions.

## 13.5 Missed Jobs

The system should define how missed scheduled jobs are handled.

Possible policies include:

- Execute after recovery if still useful.
- Skip when the scheduled context is no longer relevant.
- Notify the user.
- Mark the job as missed.

The correct behavior depends on the workflow.

A missed meeting preparation job should not automatically behave like a missed weekly retrospective.

---

# 14. Memory Error Handling

Memory operations must follow `MEMORY_ARCHITECTURE.md`.

## 14.1 Retrieval Failure

If memory retrieval fails:

- Distinguish failure from no matching memories.
- Continue only if the workflow can safely operate without that context.
- Indicate when relevant context was unavailable.
- Record the failure.

## 14.2 Memory Persistence Failure

If memory persistence fails:

- Do not report the memory as saved.
- Preserve the original user request where appropriate.
- Return a clear failure.
- Avoid silently losing the update.

## 14.3 Conflicting Memory

When conflicting information is detected:

- Preserve relevant provenance.
- Apply documented conflict-resolution rules.
- Avoid silently overwriting established information.
- Support supersession or correction as defined by the memory architecture.

## 14.4 Vector Retrieval Failure

If pgvector retrieval fails, the application may use a documented alternative retrieval path when available.

The fallback must not falsely imply semantic retrieval succeeded.

## 14.5 Cache Failure

Redis failure must not corrupt authoritative memory records.

The application may bypass cache where safe and retrieve directly from PostgreSQL.

---

# 15. Frontend Error Handling

The frontend must communicate failures consistently.

## 15.1 User-Facing States

Important asynchronous interactions should distinguish:

- Loading.
- Success.
- Partial success.
- Validation failure.
- Permission failure.
- Temporary unavailability.
- Pending approval.
- Execution uncertainty.
- Permanent failure.

## 15.2 Error Messages

Messages should be:

- Understandable.
- Specific enough to guide recovery.
- Non-technical where possible.
- Free of sensitive implementation details.

Avoid generic messages such as "Something went wrong" when a more useful explanation is available.

## 15.3 Form Errors

Validation errors should be shown near the relevant input where possible.

Preserve valid user-entered data after recoverable failures.

## 15.4 Retry Interaction

The frontend should offer retry only when the backend indicates that retry is safe or when the operation is known to be safe.

Consequential operations must not expose an unrestricted retry action when their execution outcome is uncertain.

## 15.5 Optimistic Updates

Optimistic UI updates must be used carefully.

For important business state:

- Track the pending mutation.
- Confirm the backend result.
- Reconcile the UI with authoritative state.
- Revert or refresh when the mutation fails.

Do not show an external action as completed before confirmation.

---

# 16. Retry and Recovery Policy

## 16.1 Retry Eligibility

| Operation | Retry Consideration |
|---|---|
| Read-only database query | Usually safe after transient failure |
| Email retrieval | Usually safe with bounded retries |
| Calendar retrieval | Usually safe with bounded retries |
| LLM request | Depends on failure type and cost |
| Memory retrieval | Usually safe if read-only |
| Memory update | Requires duplicate protection |
| Task update | Requires idempotency or state verification |
| Commitment update | Requires domain validation |
| Email send | Requires execution-outcome verification |
| Calendar modification | Requires idempotency and state verification |

## 16.2 Exponential Backoff

Transient failures may use exponential backoff.

Retry delays should be bounded.

Jitter may be used to avoid synchronized retry spikes.

## 16.3 Maximum Attempts

Every automatic retry policy must define:

- Maximum attempts.
- Retryable error categories.
- Delay strategy.
- Total time budget.
- Final failure behavior.

Exact values should be established during implementation and recorded in configuration or technical decisions.

## 16.4 Circuit Breaker

A circuit breaker may be introduced for unstable external dependencies.

Its purpose is to prevent repeated requests to a provider that is consistently failing.

The circuit-breaker behavior should be observable and recover automatically according to configured policy.

Whether a dedicated circuit-breaker library is necessary remains an implementation decision.

---

# 17. Error Logging and Observability

All important failures should be observable through the system's observability architecture.

Refer to `OBSERVABILITY.md`.

## 17.1 Required Context

Where applicable, capture:

- Error code.
- Error category.
- Severity.
- Timestamp.
- Correlation ID.
- User or workspace reference.
- Workflow identifier.
- Tool identifier.
- Integration identifier.
- Job identifier.
- Retry attempt.
- Execution status.

## 17.2 Sensitive Information

Logs must not contain:

- API keys.
- OAuth credentials.
- Passwords.
- Full authorization headers.
- Unnecessary personal information.
- Unnecessary private email or meeting content.
- Unredacted sensitive model context.

## 17.3 Error Monitoring

Important error trends should be monitored.

Examples:

- Increasing LLM timeout rates.
- Gmail authentication failures.
- Repeated calendar integration failures.
- Database connection instability.
- Failed scheduled jobs.
- Unresolved external action outcomes.
- Tool execution failures.

## 17.4 Alerting

Alerts should be based on operational impact.

Repeated critical failures should trigger appropriate investigation.

Not every validation error requires an operational alert.

---

# 18. Error Handling in Evaluation and Testing

Error handling must be tested explicitly.

Relevant scenarios include:

- Invalid API input.
- Missing authentication.
- Unauthorized workspace access.
- Invalid business state transition.
- Database unavailability.
- Transaction rollback.
- LLM timeout.
- Invalid structured model output.
- Agent node failure.
- Tool argument validation failure.
- Tool authorization failure.
- Expired OAuth credentials.
- Provider rate limiting.
- Background worker crash.
- Duplicate job delivery.
- External action timeout.
- Approval invalidation.
- Unknown external execution outcome.
- Memory persistence failure.

AI evaluation should also examine whether agents:

- Misrepresent unavailable information.
- Invent successful tool execution.
- Treat empty results as successful retrieval after an error.
- Continue with invalid workflow state.
- Attempt unauthorized actions.

The detailed testing methodology belongs in `TESTING.md`.

---

# 19. Graceful Degradation

ActFlow should preserve useful functionality when optional components are unavailable.

Examples:

| Unavailable Component | Potential Degraded Behavior |
|---|---|
| LLM provider | Allow non-AI application operations |
| Redis | Bypass cache where safe |
| Gmail | Continue calendar and task operations |
| Google Calendar | Continue email and task operations |
| Semantic memory retrieval | Use supported fallback retrieval if available |
| Observability backend | Preserve application operation where safe while recording local diagnostics |
| Background workers | Keep user-facing read operations available where possible |

Graceful degradation must not compromise data integrity or security.

Critical dependencies may still require the affected feature to become unavailable.

---

# 20. Operational Recovery

Recovery procedures should be defined for major system failures.

Examples:

## 20.1 Database Recovery

- Restore database connectivity.
- Verify database health.
- Check pending or failed transactions.
- Resume affected processing safely.
- Verify data consistency.

## 20.2 Integration Recovery

- Restore provider authorization.
- Verify provider connectivity.
- Resume eligible operations.
- Reconcile operations with uncertain outcomes.

## 20.3 Worker Recovery

- Restart failed workers.
- Inspect failed jobs.
- Verify idempotency.
- Resume eligible jobs.
- Prevent duplicate external actions.

## 20.4 AI Provider Recovery

- Verify provider availability.
- Restore model routing.
- Re-enable affected workflows.
- Monitor failure rates after recovery.

Recovery must be based on verified system state, not assumptions.

---

# 21. Implementation Requirements

The following capabilities are required during implementation.

| Requirement | Priority |
|---|---|
| Centralized error classification | Required |
| Stable error codes | Required |
| Standardized API error responses | Required |
| Domain-specific business errors | Required |
| Correlation identifiers | Required |
| Safe exception logging | Required |
| Database transaction rollback | Required |
| Bounded retry policies | Required |
| Idempotency for consequential actions | Required |
| Explicit external execution states | Required |
| Approval failure handling | Required |
| Background job failure tracking | Required |
| AI output validation failures | Required |
| Frontend error states | Required |
| Integration health visibility | Required |
| Recovery and reconciliation procedures | Required |

---

# 22. Open Engineering Decisions

The following details require implementation-level decisions and must not be treated as finalized.

1. Exact application exception hierarchy.
2. Exact API error response schema.
3. Error-code naming and ownership convention.
4. Retry limits for each operation category.
5. Exponential backoff parameters.
6. Circuit-breaker implementation.
7. Dead-letter queue strategy.
8. Background job failure retention and recovery policy.
9. External action reconciliation strategy by provider.
10. Approval expiration policy.
11. Alerting thresholds and notification channels.
12. Error monitoring dashboard design.
13. Fallback model behavior for individual workflows.
14. Redis-unavailable behavior for each feature.
15. Operational recovery runbooks.

Approved decisions should be recorded in `DECISIONS.md`.

---

# 23. Definition of Done

Error handling for a feature is complete when:

1. Expected errors are identified and classified.
2. Unexpected failures are safely handled.
3. Business state remains consistent.
4. User-facing messages are understandable.
5. Internal diagnostics are available.
6. Sensitive information is protected.
7. Retry behavior is bounded and justified.
8. Duplicate execution is prevented where necessary.
9. Partial completion is represented accurately.
10. Uncertain external outcomes are explicitly tracked.
11. Recovery behavior is defined.
12. Relevant failure scenarios are tested.

---

# 24. Final Reliability Principles

ActFlow must follow these rules:

1. A failed operation must never be reported as successful.
2. An empty result must be distinguishable from a failed retrieval.
3. An uncertain external action must never be blindly repeated.
4. Invalid AI output must never directly modify business state.
5. Failed transactions must not leave partial business updates.
6. Authorization failures must never be bypassed during recovery.
7. Retries must be bounded and operation-aware.
8. Background jobs must be idempotent where required.
9. Memory failures must not be hidden.
10. Partial workflow completion must be represented honestly.
11. External action outcomes must be verified where possible.
12. Every important failure must be observable.

**ActFlow should not attempt to hide failures. It should detect them, represent them accurately, protect business state, and recover safely.**

---

**Document Status:** Proposed Engineering Specification  
**Target:** MVP Q1 2027  
**Next Review:** During backend foundation and integration implementation.