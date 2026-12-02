# OBSERVABILITY
## ActFlow — AI Observability, Distributed Tracing, Monitoring & Reliability Specification

**Document Type:** AI Engineering Specification  
**Product:** ActFlow  
**Status:** Draft v1.0  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

Observability defines how ActFlow understands the internal behavior of its application, AI agents, workflows, background jobs, integrations, and infrastructure.

ActFlow is not simply a chatbot. It is an AI-powered executive assistant that coordinates business context, conversations, emails, meetings, tasks, commitments, and controlled external actions.

A user-facing failure may originate from several different layers:

- Frontend request handling.
- Backend API processing.
- Authentication or authorization.
- Agent orchestration.
- LLM provider latency or failure.
- Memory retrieval.
- Database operations.
- Gmail or Google Calendar integrations.
- Background job execution.
- External action verification.

Without end-to-end observability, diagnosing these failures becomes difficult.

The observability system must make it possible to answer:

1. What happened during a user request?
2. Which agent and workflow components executed?
3. Which LLM calls were made?
4. Which memories and business context were retrieved?
5. Which tools and integrations were invoked?
6. Where did latency originate?
7. Why did a workflow fail?
8. Did an external action actually execute?
9. How much did an AI workflow cost?
10. Is the system becoming less reliable over time?

The objective is to make ActFlow's behavior measurable, traceable, debuggable, and auditable.

# 2. Observability Principles

## 2.1 End-to-End Visibility

Every important user operation should be traceable across the frontend, backend, AI orchestration, database, integrations, and background workers.

A single operation should not appear as unrelated events across different monitoring systems.

## 2.2 Structured Observability

Logs, traces, and metrics should follow consistent naming conventions and carry relevant identifiers.

Unstructured text logs alone are insufficient for reliable production debugging.

## 2.3 Separation of Logs, Metrics, and Traces

Each observability signal serves a different purpose.

| Signal | Primary purpose | Example |
|---|---|---|
| Logs | Explain individual events | Gmail synchronization failed |
| Metrics | Measure system behavior | API error rate |
| Traces | Explain execution paths | User request → agent → LLM → database |
| Evaluations | Measure AI output quality | Email classification accuracy |
| Audit events | Record important business actions | Founder approved an email |

These signals should be correlated wherever possible, but they must remain conceptually distinct.

## 2.4 Privacy-Aware Observability

ActFlow handles sensitive business information.

Observability must not become an uncontrolled copy of the user's email, calendar, conversations, or business data.

Sensitive content should be excluded, redacted, or access-restricted according to an explicit data policy.

## 2.5 Observability Across Asynchronous Operations

A request may initiate work that finishes later.

For example:

1. The system detects a newly scheduled meeting.
2. A background job is scheduled.
3. Meeting context is retrieved.
4. The Meeting Intelligence Agent prepares a briefing.
5. The briefing becomes available in Daily Workspace.

The system must preserve traceability across this asynchronous lifecycle.

# 3. Observability Architecture

## 3.1 High-Level Architecture

The proposed architecture contains five layers.

**Layer 1 — Instrumented application**

- FastAPI endpoints.
- Domain services.
- LangGraph agents.
- Workflow execution.
- Database access.
- Redis operations.
- Gmail integration.
- Google Calendar integration.
- Background workers.

**Layer 2 — Telemetry collection**

Collects:

- Application logs.
- Distributed traces.
- Application metrics.
- LLM execution metadata.
- Background job events.
- Integration events.

**Layer 3 — Observability processing**

Responsible for:

- Trace correlation.
- Log aggregation.
- Metric aggregation.
- Sensitive data filtering.
- Error grouping.
- LLM execution analysis.

**Layer 4 — Observability storage and platforms**

Proposed tools:

- Langfuse for LLM observability.
- OpenTelemetry for vendor-neutral instrumentation and distributed tracing.
- Prometheus-compatible metrics collection.
- Sentry for application error tracking.
- A centralized structured logging destination.

These are proposed choices, not all finalized implementation decisions.

**Layer 5 — Monitoring and analysis**

Provides:

- Operational dashboards.
- AI workflow dashboards.
- Error reports.
- Performance monitoring.
- Cost analysis.
- Alerting.
- Evaluation reports.

## 3.2 Architectural Flow

A typical user request follows this observability path:

1. Frontend initiates a request.
2. Backend generates or propagates a correlation identifier.
3. API instrumentation starts a trace.
4. Domain service records execution spans.
5. LangGraph records agent and workflow execution.
6. LLM instrumentation records model-call metadata.
7. Database and integration operations produce their own spans and metrics.
8. Logs and traces are correlated.
9. Evaluation results are associated with the relevant AI execution where applicable.
10. Monitoring systems aggregate the telemetry.

# 4. Distributed Tracing

## 4.1 Purpose

Distributed tracing explains how a request travels through multiple components.

It is particularly important because ActFlow combines synchronous API operations with asynchronous AI workflows.

A trace represents one logical operation.

A span represents an individual operation within that trace.

## 4.2 Example: General Assistant Request

A General Assistant request may contain the following spans:

| Span | Responsibility |
|---|---|
| HTTP request | Receive user message |
| Authentication | Verify user identity |
| Authorization | Verify workspace access |
| Conversation service | Load conversation |
| Memory retrieval | Retrieve relevant business context |
| Agent orchestration | Start General Assistant workflow |
| LLM call | Generate model response |
| Output validation | Validate response |
| Persistence | Store conversation response |
| HTTP response | Return result |

The trace should reveal:

- Total request duration.
- Duration of every major operation.
- Failed operations.
- Retry attempts.
- LLM provider and model metadata.
- Database latency.
- Memory retrieval latency.

## 4.3 Example: Meeting Preparation

Meeting preparation involves asynchronous processing.

The logical execution may contain:

- Calendar event detection.
- Preparation job creation.
- Job scheduling.
- Worker execution.
- Meeting context retrieval.
- Related email retrieval.
- Relevant commitment retrieval.
- Memory retrieval.
- Meeting Intelligence Agent execution.
- Briefing generation.
- Briefing persistence.
- Daily Workspace notification.

The system should preserve a correlation between the originating calendar event and the preparation job.

## 4.4 Trace Propagation

Trace context should propagate across:

- API requests.
- Internal service calls.
- Agent execution.
- Background jobs.
- Integration calls.
- External service boundaries where supported.

For asynchronous operations, the originating trace context should be linked to the worker execution.

A background worker should not create an unrelated trace with no connection to the originating operation.

## 4.5 Trace Attributes

Useful attributes include:

| Attribute | Description |
|---|---|
| trace_id | Unique trace identifier |
| span_id | Unique span identifier |
| user_id | Internal user identifier |
| workspace_id | Workspace identifier |
| conversation_id | Related conversation |
| workflow_id | Workflow identifier |
| agent_name | Executing agent |
| job_id | Background job identifier |
| integration | Gmail or Google Calendar |
| operation | Operation name |
| environment | Development, staging, production |
| status | Success, failure, or cancelled |

Do not attach sensitive business content merely to make traces easier to inspect.

# 5. AI and Agent Observability

## 5.1 Why AI Observability Is Different

Traditional backend monitoring can reveal whether an API request succeeded.

It cannot independently establish whether an AI-generated answer was useful, grounded, or correct.

ActFlow therefore needs visibility into both technical execution and AI behavior.

## 5.2 LLM Call Tracking

Each model invocation should record relevant metadata:

- Provider.
- Model identifier.
- Request timestamp.
- Response timestamp.
- Latency.
- Input token count, when available.
- Output token count, when available.
- Estimated or reported cost, when available.
- Retry count.
- Timeout status.
- Provider error.
- Structured output validation result.

Sensitive prompts and model responses should not automatically be retained in unrestricted observability storage.

## 5.3 LangGraph Workflow Tracking

Every important LangGraph execution should expose:

- Workflow name.
- Workflow execution identifier.
- Current node.
- Previous node.
- Next node, where applicable.
- Node execution status.
- Node duration.
- Retry information.
- State transition information.
- Tool invocation information.
- Workflow completion status.

For example, an Email Intelligence workflow might expose:

1. Load email.
2. Retrieve sender context.
3. Analyze message.
4. Identify founder action requirements.
5. Classify email.
6. Validate structured output.
7. Persist classification.

This makes it possible to identify the exact stage responsible for an incorrect or failed result.

## 5.4 Agent-Level Observability

Each agent should have its own operational metrics.

| Agent | Important measurements |
|---|---|
| Daily Assistant | Response latency, completion rate |
| General Assistant | Response latency, groundedness |
| Email Intelligence | Classification accuracy, latency |
| Meeting Intelligence | Briefing completeness, latency |
| Task Management | Extraction accuracy, validation failures |
| Commitment Management | Commitment accuracy, relationship consistency |
| Memory Management | Retrieval relevance, update failures |
| Action Planning | Proposal validity, authorization failures |

These metrics should be interpreted alongside the evaluation system defined in `EVALUATION.md`.

## 5.5 Tool Invocation Tracking

Every tool invocation should record:

- Tool name.
- Calling agent.
- Workflow identifier.
- Input validation status.
- Execution duration.
- Execution result status.
- Retry count.
- Error category.
- Whether the operation was read-only or mutating.

For consequential operations, observability should distinguish:

- Proposed action.
- Approval requested.
- Approval granted.
- Execution initiated.
- Execution confirmed.
- Execution failed.

An agent's successful tool invocation must not be treated as proof that an external business action was completed.

# 6. Structured Logging

## 6.1 Logging Strategy

ActFlow should use structured logs rather than relying on arbitrary text messages.

Each log event should have a consistent schema.

Recommended fields:

| Field | Purpose |
|---|---|
| timestamp | Event time |
| level | DEBUG, INFO, WARNING, ERROR, CRITICAL |
| service | Producing service |
| environment | Runtime environment |
| event_name | Stable event identifier |
| message | Human-readable explanation |
| trace_id | Associated trace |
| span_id | Associated span |
| request_id | Request identifier |
| workspace_id | Workspace identifier |
| operation | Business or technical operation |
| duration_ms | Execution duration where relevant |
| error_type | Error classification |
| error_code | Stable application error code |

Fields should be included only when applicable.

## 6.2 Log Levels

**DEBUG**

Detailed diagnostic information for development and troubleshooting.

**INFO**

Normal application events, such as:

- User request received.
- Workflow started.
- Workflow completed.
- Gmail synchronization completed.
- Meeting briefing generated.

**WARNING**

Recoverable or unusual conditions:

- LLM retry initiated.
- Integration rate limit encountered.
- Memory retrieval returned no relevant results.
- Background job delayed.

**ERROR**

An operation failed:

- Database operation failed.
- LLM provider returned an error.
- Gmail synchronization failed.
- Workflow execution failed.

**CRITICAL**

A serious system-level failure requiring immediate investigation.

## 6.3 Business Events Versus Technical Logs

These should not be treated as interchangeable.

Example:

- Technical log: Calendar update request returned a provider error.
- Business event: Calendar modification was not completed.
- Audit event: Founder approved the proposed calendar modification.

The three records serve different purposes and have different retention and access requirements.

## 6.4 Sensitive Data Redaction

The following should not be written into ordinary application logs:

- OAuth access tokens.
- OAuth refresh tokens.
- API keys.
- Passwords.
- Session secrets.
- Full email bodies by default.
- Private meeting descriptions by default.
- Unrestricted conversation contents.
- Sensitive personal information.

Redaction should happen before data reaches centralized logging or third-party observability platforms.

# 7. Metrics and Monitoring

## 7.1 API Metrics

Track:

- Request count.
- Request rate.
- Error rate.
- Response latency.
- HTTP status distribution.
- Endpoint-specific performance.
- Authentication failures.
- Authorization failures.

Recommended latency measurements:

- p50.
- p90.
- p95.
- p99.

Average latency alone can hide poor performance for a subset of users.

## 7.2 AI Metrics

Track:

- LLM request count.
- Successful model-call rate.
- Model error rate.
- Timeout rate.
- Token consumption.
- Estimated model cost.
- LLM latency.
- Output validation failure rate.
- Workflow completion rate.
- Agent retry rate.

## 7.3 Memory Metrics

Track:

- Memory retrieval count.
- Retrieval latency.
- Empty retrieval rate.
- Retrieval result count.
- Memory creation success rate.
- Memory update success rate.
- Conflict detection count.
- Memory supersession count.
- Memory deletion success rate.

Retrieval relevance should be measured through the evaluation framework, not inferred from retrieval latency or result count.

## 7.4 Background Job Metrics

Track:

- Jobs created.
- Jobs queued.
- Jobs started.
- Jobs completed.
- Jobs failed.
- Jobs retried.
- Queue waiting time.
- Execution duration.
- Job age.
- Dead-letter or permanently failed jobs, if supported.

Particularly important jobs include:

- Morning Briefing.
- Meeting Preparation.
- EOD Review.
- Weekly Retrospective.
- Gmail synchronization.
- Calendar synchronization.

## 7.5 Integration Metrics

Gmail and Google Calendar should expose:

- Synchronization success rate.
- Synchronization latency.
- Provider error count.
- Rate-limit events.
- Authentication failures.
- Token refresh failures.
- Webhook processing failures.
- Retry count.
- Last successful synchronization timestamp.

The system should distinguish an integration outage from an internal ActFlow failure.

## 7.6 Database and Redis Metrics

**PostgreSQL**

- Query latency.
- Connection pool utilization.
- Connection failures.
- Transaction failures.
- Slow queries.
- Database availability.

**Redis**

- Connection availability.
- Command latency.
- Memory utilization.
- Cache hit rate.
- Cache miss rate.
- Queue-related metrics, if Redis is used for job processing.

PostgreSQL remains the authoritative source of application and business state. Redis metrics must not imply that cached data is the authoritative record.

# 8. Correlation and Identity

Observability requires consistent identifiers across system components.

## 8.1 Core Identifiers

| Identifier | Purpose |
|---|---|
| user_id | Identifies the internal user |
| workspace_id | Identifies the workspace |
| conversation_id | Identifies a conversation |
| message_id | Identifies a message |
| trace_id | Identifies a distributed operation |
| request_id | Identifies an API request |
| workflow_id | Identifies a workflow execution |
| job_id | Identifies a background job |
| integration_event_id | Identifies an integration event |
| approval_id | Identifies an approval |
| action_id | Identifies a proposed or executed action |

These identifiers should be generated and propagated by the relevant application components.

## 8.2 Daily and General Assistant Separation

Daily Workspace and General Assistant have separate conversation lifecycles.

Observability should preserve this distinction.

Useful fields include:

- conversation_mode: daily or general.
- workspace_date, where applicable.
- conversation_id.
- workflow_id.

This allows investigation of Daily Workspace initialization, daily workflows, and General Assistant requests without mixing their conversation histories.

# 9. Background Job Observability

## 9.1 Job Lifecycle

Each background job should expose its lifecycle:

1. Created.
2. Scheduled or queued.
3. Picked up by worker.
4. Processing.
5. Completed, failed, cancelled, or retried.

## 9.2 Scheduled Workflow Monitoring

The system should monitor the expected execution of scheduled workflows.

| Workflow | Product schedule | Monitoring requirement |
|---|---|---|
| Morning Briefing | 8:00 AM | Verify expected daily execution |
| Meeting Preparation | 30 minutes before meeting | Verify preparation job creation and completion |
| EOD Review | 5:30 PM | Verify expected daily execution |
| Weekly Retrospective | Friday, 5:00 PM | Verify expected weekly execution |

Times are interpreted using the user's configured timezone.

Monitoring must distinguish:

- Job was never created.
- Job was created but not queued.
- Job remained queued.
- Worker did not start.
- Worker started but failed.
- Worker completed but output persistence failed.

## 9.3 Duplicate Execution

Scheduled workflows should be idempotent.

Observability should record duplicate execution attempts and identify whether an execution was safely skipped, deduplicated, or incorrectly repeated.

# 10. External Action Observability

This is a particularly important area because ActFlow can propose actions involving external services.

Examples:

- Sending an email.
- Creating a calendar event.
- Updating a calendar event.
- Changing meeting details.

Each action should have a traceable lifecycle:

1. Action proposed.
2. Parameters validated.
3. Approval requested, if required.
4. User approval recorded.
5. Backend authorization performed.
6. Execution initiated.
7. External provider response received.
8. Result verified.
9. Final status persisted.
10. Audit event recorded.

The observability system must never equate an approval with successful execution.

It must also distinguish a provider timeout from a confirmed failure. A timeout may leave the external operation's final state uncertain and require reconciliation.

Audit records should be durable and separate from ordinary diagnostic logs.

# 11. Error Tracking

## 11.1 Error Categories

Errors should be classified consistently.

| Category | Example |
|---|---|
| Authentication | Invalid session |
| Authorization | Workspace access denied |
| Validation | Invalid structured output |
| Database | Transaction failure |
| LLM Provider | Model request failed |
| AI Workflow | Agent execution failed |
| Memory | Retrieval or persistence failure |
| Integration | Gmail API unavailable |
| Background Job | Worker execution failed |
| External Action | Calendar update could not be verified |
| Infrastructure | Redis unavailable |

## 11.2 Error Context

Every reportable error should contain:

- Error category.
- Stable error code, where applicable.
- Relevant trace identifier.
- Operation name.
- Component name.
- Timestamp.
- Retry information.
- Sanitized diagnostic context.

## 11.3 Error Grouping

Repeated occurrences of the same underlying error should be grouped.

This makes it easier to identify recurring issues instead of treating every occurrence as a completely new incident.

## 11.4 Recovery Visibility

Where recovery is attempted, observability should record:

- Original failure.
- Recovery strategy.
- Retry attempt.
- Recovery result.
- Final operation status.

A retry should not hide the original failure.

# 12. Dashboards

ActFlow should maintain separate dashboards for different operational questions.

## 12.1 System Health Dashboard

Purpose: Understand overall application health.

Suggested panels:

- API availability.
- Request rate.
- Error rate.
- API latency percentiles.
- Database health.
- Redis health.
- Background queue health.
- Integration health.

## 12.2 AI Operations Dashboard

Purpose: Understand AI execution behavior.

Suggested panels:

- LLM request volume.
- Model latency.
- Provider failure rate.
- Token consumption.
- Estimated cost.
- Agent execution duration.
- Workflow completion rate.
- Output validation failures.
- Retry frequency.

## 12.3 Workflow Dashboard

Purpose: Understand important product workflows.

Suggested workflows:

- Morning Briefing.
- Meeting Preparation.
- Email Intelligence.
- Email Drafting.
- Task Management.
- Commitment Management.
- EOD Review.
- Weekly Retrospective.

For each workflow, display:

- Total executions.
- Successful executions.
- Failed executions.
- Average and percentile duration.
- Most common failure stages.
- Retry frequency.

## 12.4 Integration Dashboard

Purpose: Monitor external dependencies.

Suggested panels:

- Gmail synchronization status.
- Calendar synchronization status.
- Provider error rate.
- Authentication health.
- Webhook processing.
- Last successful synchronization.

## 12.5 Evaluation Dashboard

Purpose: Track AI quality.

Suggested panels:

- Evaluation score trends.
- Classification accuracy.
- Groundedness.
- Retrieval quality.
- Structured output validity.
- Safety test results.
- Regression failures.

Evaluation dashboards should link to relevant workflow and trace identifiers where available.

# 13. Alerting Strategy

Alerts should be actionable rather than simply reporting every unusual event.

## 13.1 Critical Alerts

Examples:

- API service unavailable.
- Database unavailable.
- Widespread authentication failure.
- Consequential external action executed without valid authorization.
- Critical security control failure.
- Persistent worker outage affecting essential workflows.

## 13.2 High-Priority Alerts

Examples:

- LLM provider failure rate increases significantly.
- Background queue backlog grows beyond the established threshold.
- Gmail synchronization repeatedly fails.
- Calendar synchronization repeatedly fails.
- Scheduled briefing workflows repeatedly fail.
- Application error rate exceeds its operational threshold.

## 13.3 Informational Alerts

Examples:

- Individual job retry.
- Temporary provider rate limit.
- Cache miss increase.
- Noncritical workflow delay.

## 13.4 Alert Design

Each alert should communicate:

- What happened?
- Which component is affected?
- When did it begin?
- How many users or workflows may be affected?
- What is the severity?
- Which trace or error group can be inspected?
- Is automatic recovery occurring?

Thresholds should be established from actual baseline measurements rather than arbitrary assumptions.

# 14. Performance Objectives and SLOs

ActFlow has initial product performance targets.

These are design targets, not measured production results.

| Operation | Initial target |
|---|---|
| Daily Cockpit loading | Under 800 ms |
| Chat time-to-first-token | Under 1.2 seconds |

These targets require measurement under representative conditions.

## 14.1 Additional SLO Candidates

The following objectives should be established after baseline measurements:

- API availability.
- API p95 latency.
- API error rate.
- AI workflow completion rate.
- Background job completion delay.
- Gmail synchronization freshness.
- Calendar synchronization freshness.
- External action verification success rate.

## 14.2 SLI, SLO, and SLA Distinction

- **SLI:** The measured indicator, such as API availability.
- **SLO:** The target for that indicator.
- **SLA:** A formal commitment to customers.

ActFlow should not describe internal performance targets as contractual SLAs.

# 15. Security and Privacy Requirements

Observability data may expose sensitive business information if poorly designed.

The following controls are required.

## 15.1 Data Minimization

Collect only information necessary for debugging, monitoring, and evaluation.

## 15.2 Access Control

Observability dashboards and trace inspection should be restricted to authorized personnel.

Workspace-specific business data must not become visible across unrelated users or tenants.

## 15.3 Secret Protection

Credentials and authentication tokens must never be included in logs or traces.

## 15.4 Retention

Retention periods should be defined separately for:

- Application logs.
- Distributed traces.
- LLM traces.
- Error reports.
- Metrics.
- Audit events.
- Evaluation datasets.

These categories have different purposes and sensitivity levels.

## 15.5 Third-Party Observability

Before sending telemetry to external platforms, ActFlow must establish:

- What data is transmitted.
- Whether prompt and response content is retained.
- Where data is processed and stored.
- Who can access the data.
- Retention and deletion behavior.
- Whether sensitive fields can be excluded or redacted.

The integration configuration must follow the product's privacy and security requirements.

# 16. Observability and Evaluation Integration

Observability and evaluation are complementary.

Observability explains what happened during execution.

Evaluation determines whether the result was good.

Example:

An Email Intelligence Agent classifies an email incorrectly.

Observability can reveal:

- Which model was used.
- Which prompt version executed.
- What context was retrieved.
- Which workflow node produced the classification.
- Whether output validation succeeded.
- How long execution took.

Evaluation can reveal:

- Whether the classification matched the expected category.
- Whether the output was grounded in the email.
- Whether the result followed the required schema.
- Whether the failure represents a regression.

Both systems should support investigation using common identifiers.

The detailed quality metrics, datasets, and evaluation process are defined in `EVALUATION.md`.

# 17. Proposed Technology Stack

The following stack is a proposal, not a declaration that every component has already been selected.

| Concern | Proposed technology | Responsibility |
|---|---|---|
| LLM observability | Langfuse | LLM calls, traces, cost, AI workflow analysis |
| Distributed tracing | OpenTelemetry | Cross-service instrumentation |
| Metrics | Prometheus-compatible tooling | Application and infrastructure metrics |
| Error tracking | Sentry | Application exceptions and error grouping |
| Structured logging | Python structured logging | Consistent application events |
| Visualization | Grafana-compatible dashboards | Metrics and operational dashboards |

The final selection should consider:

- Integration effort.
- Hosting and operating cost.
- Data privacy.
- Compatibility with FastAPI and LangGraph.
- Retention controls.
- Ease of local development.
- Production scalability.

Avoid collecting the same telemetry redundantly in multiple platforms without a clear operational reason.

# 18. MVP Implementation Scope

## P0 — Required for MVP

- Structured backend logging.
- Request and correlation identifiers.
- API error tracking.
- Basic API latency and error metrics.
- LangGraph workflow execution visibility.
- LLM call metadata tracking.
- Background job lifecycle logging.
- Gmail and Calendar integration error visibility.
- External action lifecycle and audit correlation.
- Secret and sensitive-data redaction.
- Basic system health dashboard.

## P1 — Important Improvements

- End-to-end distributed tracing.
- Agent-level performance dashboards.
- Memory retrieval metrics.
- Background queue monitoring.
- Integration freshness dashboards.
- LLM cost dashboards.
- Evaluation-to-trace correlation.
- Alerting for critical workflow failures.

## P2 — Advanced Observability

- Advanced anomaly detection.
- Cost optimization insights.
- Workflow bottleneck analysis.
- Automated incident correlation.
- Long-term reliability trend analysis.
- Advanced per-workspace operational analytics.

# 19. Acceptance Criteria

Observability implementation is considered MVP-ready when:

1. Every important API request can be correlated with its backend logs.
2. API failures expose useful diagnostic information without leaking secrets.
3. AI workflow executions can be identified and inspected.
4. LLM calls expose relevant latency and usage metadata.
5. Background jobs expose their lifecycle and final status.
6. Gmail and Calendar failures can be distinguished from internal failures.
7. External actions can be traced from proposal through verification.
8. Sensitive content is not indiscriminately stored in observability systems.
9. Basic application health and error metrics are available.
10. Critical failures can be detected and investigated.
11. Observability identifiers can be linked to evaluation results where applicable.

# 20. Open Technical Decisions

The following decisions require confirmation during implementation:

| Decision | Current status |
|---|---|
| Langfuse deployment model | Open |
| OpenTelemetry instrumentation scope | Open |
| Metrics storage and visualization | Open |
| Centralized logging platform | Open |
| Error tracking platform | Sentry proposed |
| Trace retention period | Open |
| Log retention period | Open |
| LLM prompt/response capture policy | Explicit opt-in via `LANGFUSE_CAPTURE_CONTENT`; disabled by default. Workspaces must not enable capture without an appropriate data-handling decision. |
| Sensitive-data redaction implementation | Open; captured content must be reviewed and redacted by callers before enabling in sensitive workspaces. |
| Alerting and notification channels | Open |
| Production SLO thresholds | Baseline required |
| Observability infrastructure cost budget | Open |

# 21. Relationship With Other Documents

| Document | Relationship |
|---|---|
| `ARCHITECTURE.md` | Defines the overall system architecture |
| `SYSTEM_DESIGN.md` | Defines component-level system behavior |
| `AGENT_DESIGN.md` | Defines agent responsibilities |
| `AGENT_WORKFLOWS.md` | Defines agent execution workflows |
| `MEMORY_ARCHITECTURE.md` | Defines memory storage and retrieval |
| `PROMPT_SPECIFICATIONS.md` | Defines prompt structure and versioning |
| `GUARDRAILS.md` | Defines authorization and safety controls |
| `EVALUATION.md` | Defines AI quality measurement |
| `OBSERVABILITY.md` | Defines system execution visibility and operational monitoring |

# 22. Final Engineering Principle

ActFlow must be observable at both the software-system level and the AI-behavior level.

A successful HTTP response does not necessarily mean that an AI workflow produced a correct result.

A successful LLM response does not necessarily mean that the requested business operation was completed.

A successful approval does not necessarily mean that an external action was executed.

Therefore, observability must connect technical execution, AI behavior, workflow outcomes, and verified business operations while preserving privacy and security.

**The goal is not simply to know whether ActFlow is running. The goal is to understand what it did, why it did it, how reliably it did it, and whether the intended business outcome actually occurred.**