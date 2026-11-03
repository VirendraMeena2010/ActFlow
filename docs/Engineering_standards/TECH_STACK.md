# TECH_STACK.md

# ActFlow — Technology Stack & Engineering Infrastructure

**Document Type:** Engineering Standards & Technology Specification  
**Version:** 1.0  
**Status:** Proposed Engineering Specification  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

This document defines the technology stack, infrastructure components, libraries, frameworks, and engineering tools proposed for building ActFlow.

ActFlow is an AI-powered executive assistant built around a modular monolith architecture.

Its technology stack must support:

- Context-aware AI conversations.
- Persistent business memory.
- Daily operational workflows.
- Email and calendar intelligence.
- Task and commitment management.
- Background processing.
- Controlled external action execution.
- AI evaluation and observability.
- Secure multi-user and multi-workspace operation.

The objective is to establish a consistent, maintainable, and implementation-ready technology foundation without introducing unnecessary infrastructure complexity.

This document distinguishes between:

1. Preferred technologies.
2. Proposed implementation choices.
3. Required architectural capabilities.
4. Open technical decisions.
5. Deferred technologies.

A technology appearing in this document is not automatically a finalized dependency.

Final selections must be recorded in `DECISIONS.md`.

# 2. Technology Selection Principles

All technology decisions should follow these principles.

## 2.1 MVP Simplicity

Prefer technologies that allow ActFlow to launch as a modular monolith.

Avoid premature adoption of:

- Microservices.
- Kubernetes.
- Complex event streaming infrastructure.
- Distributed service meshes.
- Multiple databases without clear justification.

## 2.2 Reliability

Prioritize technologies with:

- Stable production usage.
- Clear documentation.
- Active maintenance.
- Strong ecosystem support.
- Predictable failure behavior.
- Testing capabilities.

## 2.3 AI Provider Independence

AI capabilities must not be tightly coupled to one model provider.

The architecture should support:

- Multiple LLM providers.
- Task-specific model selection.
- Provider fallback.
- Structured output validation.
- Model configuration independent of agent logic.

## 2.4 Data Ownership

PostgreSQL is the authoritative source for application and business data.

Redis is used for temporary caching and coordination.

pgvector supports semantic retrieval but does not replace PostgreSQL as the authoritative memory store.

## 2.5 Observability by Design

Every important execution path must be observable.

This includes:

- API requests.
- Agent workflows.
- LLM calls.
- Tool executions.
- Database operations.
- Background jobs.
- External integrations.

## 2.6 Replaceability

Prefer modular interfaces around technologies that may change.

Examples:

- Model provider abstraction.
- Background worker abstraction.
- Email provider adapter.
- Calendar provider adapter.
- Observability instrumentation.

# 3. High-Level Technology Stack

## 3.1 Core Stack

| Layer | Preferred Technology | Status |
|---|---|---|
| Backend language | Python | Preferred |
| Backend framework | FastAPI | Preferred |
| AI orchestration | LangGraph | Preferred |
| Primary database | PostgreSQL | Preferred |
| Vector search | pgvector | Preferred |
| ORM | SQLAlchemy | Proposed |
| Schema validation | Pydantic | Proposed |
| Database migrations | Alembic | Proposed |
| Cache and coordination | Redis | Preferred |
| Frontend framework | React | Preferred |
| Frontend language | TypeScript | Preferred |
| Frontend build tool | Vite | Proposed |
| Styling | Tailwind CSS | Proposed |
| API communication | REST | Preferred |
| AI observability | Langfuse | Preferred |
| AI evaluation | DeepEval | Preferred |
| Distributed tracing | OpenTelemetry | Proposed |
| Error tracking | Sentry | Proposed |
| Metrics | Prometheus-compatible tooling | Proposed |
| Structured logging | Python structured logging | Required capability |
| Background processing | Celery or ARQ | Open decision |

## 3.2 Architectural Deployment Model

The MVP should use a modular monolith.

The preferred deployment model consists of:

1. Frontend application.
2. FastAPI backend.
3. Background worker process.
4. Scheduler process or managed scheduling mechanism.
5. PostgreSQL database.
6. Redis instance.
7. External AI and business integrations.

These are logical runtime responsibilities, not necessarily separate microservices.

The backend and worker may share application modules while operating as separate processes.

# 4. Backend Technology Stack

## 4.1 Python

**Status:** Preferred

Python is the primary backend and AI engineering language.

Reasons:

- Strong AI and LLM ecosystem.
- Mature asynchronous programming support.
- Excellent integration with LangGraph.
- Mature data validation libraries.
- Strong database ecosystem.
- Suitable for API development and background processing.

Python should be used for:

- API development.
- Agent orchestration.
- Tool execution.
- Memory operations.
- Background processing.
- Integration adapters.
- Evaluation pipelines.
- Backend business logic.

The project should standardize on one Python runtime version across development, testing, and deployment.

The exact version must be selected based on compatibility with the finalized dependencies.

## 4.2 FastAPI

**Status:** Preferred

FastAPI will provide ActFlow's backend HTTP interface.

Responsibilities:

- REST API endpoints.
- Request validation.
- Authentication integration.
- Authorization coordination.
- Dependency injection.
- API documentation.
- Streaming responses where required.
- Health and readiness endpoints.

FastAPI should remain the application transport layer.

Business logic must not be implemented directly inside route handlers.

Route handlers should delegate to application services and domain services.

## 4.3 Pydantic

**Status:** Proposed

Pydantic is the preferred validation framework.

Expected uses:

- API request models.
- API response models.
- Tool input contracts.
- Tool output contracts.
- LLM structured outputs.
- Configuration validation.
- Integration payload validation.

Pydantic validation must occur at relevant trust boundaries.

LLM-generated structured output must still undergo domain-level validation.

A schema-valid response is not necessarily a valid business operation.

## 4.4 SQLAlchemy

**Status:** Proposed

SQLAlchemy is the preferred ORM and database interaction layer.

Responsibilities:

- Database models.
- Query construction.
- Relationship management.
- Transaction coordination.
- Session management.
- Persistence operations.

Domain services should own transaction boundaries.

Repositories may encapsulate persistence operations where they improve separation of concerns.

Avoid unnecessary repository abstractions that merely duplicate simple ORM operations.

## 4.5 Alembic

**Status:** Proposed

Alembic is the preferred database migration tool.

Responsibilities:

- Schema versioning.
- Migration creation.
- Migration execution.
- Schema evolution.
- Rollback support where safe.

All production database schema changes must be migration-controlled.

Automatic schema creation during production application startup is prohibited.

# 5. AI Engineering Stack

## 5.1 LangGraph

**Status:** Preferred

LangGraph will orchestrate ActFlow's agent workflows.

Expected responsibilities:

- Workflow state management.
- Agent coordination.
- Conditional execution.
- Tool invocation.
- Workflow interruptions.
- Approval-aware workflow continuation.
- Error propagation.
- Workflow checkpointing where required.

LangGraph must not own:

- Application authorization.
- Authoritative business state.
- External provider credentials.
- Durable approval records.
- Domain business rules.

These responsibilities remain within backend services.

## 5.2 Model Gateway — LiteLLM

**Status:** Proposed

LiteLLM is a candidate model gateway and provider abstraction layer.

Potential capabilities:

- Unified model interface.
- Provider abstraction.
- Model routing.
- Provider configuration.
- Fallback management.
- Usage tracking.
- Cost tracking.
- Rate limiting, depending on deployment configuration.
- Gateway-level observability capabilities.

LiteLLM should be evaluated against ActFlow's requirements before adoption.

Important architectural separation:

- LangGraph orchestrates workflows.
- LiteLLM may provide model access and routing.
- Langfuse provides AI observability.
- DeepEval provides AI evaluation.
- Redis provides shared temporary caching and coordination where required.

These components have different responsibilities.

Do not assume that adopting LiteLLM automatically provides the complete observability, evaluation, memory, or caching architecture.

## 5.3 Langfuse

**Status:** Preferred

Langfuse will support AI observability.

Expected capabilities:

- LLM traces.
- Agent execution visibility.
- Prompt version tracking.
- Tool invocation visibility.
- Latency analysis.
- Token and usage tracking.
- Cost analysis.
- AI execution debugging.

Langfuse should integrate with the broader tracing architecture.

It must not replace application logs, security audit records, or backend metrics.

## 5.4 DeepEval

**Status:** Preferred

DeepEval will support evaluation of AI-generated outputs and workflows.

Potential use cases:

- Answer relevancy.
- Faithfulness.
- Contextual relevance.
- Retrieval quality.
- Hallucination detection.
- Structured output validation.
- Agent workflow evaluation.
- Regression testing.

DeepEval should be integrated into the testing and evaluation pipeline.

It should not be required for every production inference request.

Production evaluation requirements must be determined separately.

## 5.5 Model Provider Abstraction

ActFlow must support replaceable model providers.

The model access layer should support:

- Model configuration.
- Provider-specific configuration.
- Task-specific routing.
- Structured output requirements.
- Timeouts.
- Retry policies.
- Fallback behavior.
- Usage tracking.

Refer to `MODEL_ROUTING.md` for the model routing architecture.

# 6. Database and Storage Stack

## 6.1 PostgreSQL

**Status:** Preferred

PostgreSQL is ActFlow's primary database and authoritative source of application state.

It will store:

- Users.
- Workspaces.
- Conversations.
- Daily Workspace records.
- Tasks.
- Commitments.
- Email metadata.
- Calendar metadata.
- Memory records.
- Approval records.
- Tool execution records where appropriate.
- Audit records.
- Workflow-related durable application state.

All critical business state must be persisted in PostgreSQL.

## 6.2 pgvector

**Status:** Preferred

pgvector will provide vector similarity search within PostgreSQL.

Expected uses:

- Semantic memory retrieval.
- Business knowledge retrieval.
- Context similarity search.
- Embedding-based retrieval.

The vector index must remain associated with its authoritative records.

Memory architecture must also preserve:

- Ownership.
- Memory type.
- Versioning.
- Relevance.
- Supersession.
- Deletion behavior.

The exact embedding model and vector dimensions remain open decisions.

## 6.3 Redis

**Status:** Preferred

Redis will support temporary state and coordination.

Expected uses:

- Caching.
- Rate-limit coordination.
- Distributed locks where necessary.
- Temporary execution metadata.
- Worker coordination.
- Short-lived workflow support.
- Temporary deduplication mechanisms where appropriate.

Redis must not become the authoritative source for:

- Tasks.
- Commitments.
- Memories.
- Approval records.
- Business state.
- Durable audit history.

Critical records must remain recoverable from PostgreSQL.

## 6.4 Object Storage

**Status:** Proposed / Requirements Pending

Object storage may be required for:

- Uploaded documents.
- Email attachments.
- Meeting-related files.
- Generated reports.
- Exported documents.

The MVP storage provider has not been finalized.

The application should use a storage abstraction rather than tightly coupling business logic to one vendor.

Storage authorization, file validation, retention, and access control must be defined before supporting sensitive document uploads.

# 7. Frontend Technology Stack

## 7.1 React

**Status:** Preferred

React will power the ActFlow web interface.

Expected application areas:

- Daily Workspace.
- General Assistant.
- Daily Cockpit.
- Task management.
- Commitment management.
- Email intelligence.
- Calendar interface.
- Meeting briefings.
- Memory management.
- Approval interface.
- Settings and integrations.

The frontend must preserve the distinction between Daily Workspace and General Assistant.

## 7.2 TypeScript

**Status:** Preferred

TypeScript should be used across the frontend.

Responsibilities:

- Component contracts.
- API response types.
- Form validation.
- Application state.
- UI interaction logic.
- Shared frontend interfaces.

Avoid unnecessary use of untyped data structures.

## 7.3 Vite

**Status:** Proposed

Vite is the preferred frontend build tool.

It provides:

- Development server.
- Production bundling.
- TypeScript integration.
- Development-time feedback.

## 7.4 Tailwind CSS

**Status:** Proposed

Tailwind CSS is the preferred styling framework.

It should support:

- Consistent spacing.
- Responsive layouts.
- Reusable design patterns.
- Theme configuration.
- UI consistency.

## 7.5 Frontend Architecture

The frontend should organize functionality around product domains.

Suggested logical areas:

- Authentication.
- Daily Workspace.
- General Assistant.
- Tasks.
- Commitments.
- Email.
- Calendar.
- Meetings.
- Memory.
- Approvals.
- Settings.

Shared components should remain separate from domain-specific components.

Frontend authorization controls are for presentation and usability only.

The backend must enforce all actual permissions.

# 8. API and Communication Stack

## 8.1 REST API

**Status:** Preferred

REST will be the primary frontend-to-backend communication mechanism.

Responsibilities:

- Authentication.
- Workspace retrieval.
- Conversation management.
- Daily Workspace retrieval.
- Task operations.
- Commitment operations.
- Email operations.
- Calendar operations.
- Memory management.
- Approval operations.
- Integration settings.

API contracts must be defined in `API_SPECIFICATION.md`.

## 8.2 Streaming

**Status:** Proposed

Streaming may be used for AI conversations and long-running operations.

The final transport mechanism remains open.

Candidates include:

- Server-Sent Events.
- WebSockets.

Selection should consider:

- One-way versus bidirectional communication.
- Reconnection behavior.
- Authentication.
- Workflow event delivery.
- Infrastructure support.
- Implementation complexity.

Streaming must not replace durable conversation persistence.

## 8.3 API Validation

Every API endpoint must enforce:

- Request validation.
- Authentication.
- Authorization.
- Workspace isolation.
- Domain-level validation.
- Standardized error responses.

The API layer must not trust frontend-provided authorization claims.

# 9. Background Processing Stack

## 9.1 Architecture

ActFlow requires background processing for:

- Morning Briefing.
- Meeting Preparation.
- EOD Review.
- Weekly Retrospective.
- Email synchronization.
- Calendar synchronization.
- Memory processing.
- Long-running AI workflows.
- Retryable integration operations.

Scheduler and worker responsibilities must remain separate.

### Scheduler

The scheduler determines when an operation becomes due.

It is responsible for:

- Schedule evaluation.
- User timezone interpretation.
- Due-job generation.
- Duplicate scheduling prevention.
- Scheduling metadata.

### Worker

Workers execute the actual processing.

They are responsible for:

- Job execution.
- Dependency retrieval.
- AI workflow invocation.
- Integration operations.
- Retry handling.
- Execution status updates.
- Failure reporting.

## 9.2 Celery vs ARQ

**Status:** Open Decision

| Consideration | Celery | ARQ |
|---|---|---|
| Language ecosystem | Python | Python |
| Redis support | Yes | Yes |
| Task processing | Mature | Async-oriented |
| Operational maturity | More established | Simpler architecture |
| Async integration | Requires appropriate design | Native async orientation |
| Ecosystem | Larger | Smaller |
| Complexity | Higher | Lower |

Selection criteria:

- LangGraph integration.
- Async workload support.
- Retry behavior.
- Scheduling requirements.
- Job persistence requirements.
- Operational complexity.
- Monitoring.
- Failure recovery.
- Team familiarity.

The scheduler and worker architecture must remain independent of the final framework choice.

The final decision must be documented in `DECISIONS.md`.

## 9.3 Timezone Handling

All user-facing scheduled workflows must respect configured user timezones.

Product-level schedules:

| Workflow | Schedule |
|---|---|
| Morning Briefing | 8:00 AM |
| Meeting Preparation | 30 minutes before meeting |
| EOD Review | 5:30 PM |
| Weekly Retrospective | Friday, 5:00 PM |

The scheduling system must account for:

- Timezone changes.
- Daylight-saving transitions.
- Missed executions.
- Duplicate job generation.
- Scheduler restarts.
- Worker failures.

Daily Workspace initialization must be idempotent.

# 10. Observability and Monitoring Stack

## 10.1 OpenTelemetry

**Status:** Proposed

OpenTelemetry is the preferred instrumentation standard.

It should support traces and metrics across:

- FastAPI requests.
- LangGraph workflows.
- Tool execution.
- Database operations.
- Background jobs.
- External integrations.

## 10.2 Sentry

**Status:** Proposed

Sentry may be used for:

- Application exception tracking.
- Frontend error monitoring.
- Backend error monitoring.
- Error grouping.
- Release tracking.

## 10.3 Prometheus-Compatible Metrics

**Status:** Proposed

A Prometheus-compatible metrics solution should support:

- API latency.
- Request throughput.
- Error rates.
- Worker health.
- Job processing latency.
- Database performance.
- Integration failures.
- Resource utilization.

## 10.4 Structured Logging

**Status:** Required Capability

Logs should use a consistent structured format.

Important fields:

- Timestamp.
- Severity.
- Service or process.
- Environment.
- Request ID.
- Trace ID.
- Workflow ID.
- User or workspace reference where appropriate.
- Error code.

Sensitive content must not be logged unnecessarily.

## 10.5 Observability Separation

| Technology | Primary Responsibility |
|---|---|
| Langfuse | AI observability |
| OpenTelemetry | Instrumentation and tracing |
| Sentry | Error tracking |
| Prometheus-compatible tooling | Metrics |
| Structured logging | Application diagnostics |
| PostgreSQL audit records | Durable business auditability |

These components complement each other.

None should be treated as a complete replacement for the others.

# 11. Authentication and Security Stack

**Status:** Requirements Confirmed; Specific Providers Pending

The system must support:

- Secure user authentication.
- Workspace authorization.
- Role and permission management.
- OAuth-based external integrations.
- Secure token storage.
- Backend-side authorization.
- Tenant isolation.
- Approval verification.

Google OAuth is required for Google integration capabilities.

The exact authentication provider and identity management implementation remain open.

Security requirements must follow `GUARDRAILS.md`.

Secrets must be managed through environment-specific secret management.

Production credentials must never be committed to source control.

# 12. Testing and Quality Assurance Stack

## 12.1 Backend Testing

**Status:** Proposed

Pytest is the preferred backend testing framework.

Expected coverage:

- Unit tests.
- Domain service tests.
- API tests.
- Database integration tests.
- Tool execution tests.
- Authorization tests.
- Background job tests.
- External integration tests.

## 12.2 Frontend Testing

**Status:** Proposed

Candidate technologies:

- Vitest.
- React Testing Library.
- Playwright.

Expected coverage:

- Component behavior.
- User interaction.
- Form validation.
- API integration.
- Daily Workspace navigation.
- General Assistant behavior.
- Approval workflows.
- End-to-end critical user journeys.

## 12.3 AI Evaluation

DeepEval will support AI-specific evaluation.

Evaluation must cover:

- Retrieval quality.
- Answer correctness.
- Context relevance.
- Structured output validity.
- Tool selection.
- Workflow completion.
- Guardrail compliance.

Refer to `EVALUATION.md` for the evaluation architecture.

# 13. Development Environment and Tooling

## 13.1 Version Control

Git is the required version control system.

GitHub is the preferred repository hosting platform.

The repository must contain:

- Application source.
- Documentation.
- Tests.
- Migration files.
- Configuration templates.
- Development instructions.

Secrets and generated sensitive data must be excluded.

## 13.2 Dependency Management

The backend should use a consistent Python dependency management workflow.

The exact package manager remains an implementation decision.

Frontend dependencies should use a consistent package manager and lockfile.

Dependency versions must be reproducible across environments.

## 13.3 Environment Configuration

Maintain separate configurations for:

- Local development.
- Automated testing.
- Staging.
- Production.

Configuration must be validated at startup.

Required secrets must cause an explicit configuration failure when missing.

## 13.4 Containerization

Docker is the preferred development and deployment containerization technology.

It may be used for:

- Backend packaging.
- Worker packaging.
- Local PostgreSQL.
- Local Redis.
- Development environment consistency.

Docker Compose is a candidate for local multi-component development.

Kubernetes is not required for the MVP.

# 14. Deployment Architecture

## 14.1 MVP Deployment

The MVP should support independently deployable runtime processes while maintaining a modular monolith codebase.

Logical deployment components:

1. Frontend hosting.
2. FastAPI application.
3. Background worker.
4. Scheduler.
5. Managed PostgreSQL.
6. Managed Redis.
7. External AI providers.
8. Google integrations.
9. Observability services.

## 14.2 Environment Separation

Development, staging, and production must be logically separated.

At minimum:

- Separate database configurations.
- Separate credentials.
- Separate integration credentials.
- Separate environment variables.
- Environment-specific observability configuration.

Production data must not be copied into development without appropriate protection and sanitization.

## 14.3 Deployment Requirements

Deployment processes should support:

- Health checks.
- Readiness checks.
- Controlled migrations.
- Graceful worker shutdown.
- Background job recovery.
- Application rollback strategy.
- Configuration validation.
- Deployment observability.

# 15. Proposed Technology Dependency Map

| Component | Depends On | Responsibility |
|---|---|---|
| FastAPI | Python, Pydantic | HTTP application |
| LangGraph | Python, model access layer | AI workflow orchestration |
| LiteLLM | Model providers | Model abstraction and routing |
| SQLAlchemy | PostgreSQL driver | Database access |
| Alembic | SQLAlchemy | Database migrations |
| pgvector | PostgreSQL | Vector similarity search |
| Redis | Redis client | Caching and coordination |
| Langfuse | AI instrumentation | AI observability |
| DeepEval | Evaluation models and datasets | AI evaluation |
| OpenTelemetry | Instrumentation libraries | Distributed tracing |
| Sentry | SDK integration | Error tracking |
| Celery or ARQ | Redis or another supported backend | Background execution |
| React | TypeScript | Frontend application |
| Vite | Frontend dependencies | Build tooling |
| Tailwind CSS | Frontend build pipeline | Styling |

The dependency map is conceptual and does not represent a finalized package lockfile.

# 16. Technologies Explicitly Deferred

The following are not required for the MVP unless a documented need emerges.

| Technology | Reason for Deferral |
|---|---|
| Kubernetes | Premature infrastructure complexity |
| Microservices | Modular monolith is sufficient initially |
| Kafka | No established requirement for distributed event streaming |
| Dedicated vector database | pgvector is preferred initially |
| Dedicated graph database | No confirmed requirement |
| Multiple primary databases | PostgreSQL provides the required foundation |
| Complex service mesh | Unnecessary for current deployment architecture |
| Multi-agent distributed infrastructure | Not required for initial workflows |

Future adoption must be justified through a technical decision.

# 17. Open Technology Decisions

The following decisions remain unresolved.

| ID | Decision | Candidates / Direction |
|---|---|---|
| TS-001 | Python runtime version | Select based on dependency compatibility |
| TS-002 | Python package manager | uv or Poetry |
| TS-003 | PostgreSQL hosting | Managed PostgreSQL provider |
| TS-004 | Redis hosting | Managed Redis provider |
| TS-005 | Background job framework | Celery or ARQ |
| TS-006 | Scheduler implementation | Framework scheduler or managed scheduling |
| TS-007 | Authentication provider | Evaluate suitable identity providers |
| TS-008 | Streaming transport | SSE or WebSockets |
| TS-009 | Embedding model | Provider/model selection pending |
| TS-010 | Vector dimensions | Determined by embedding model |
| TS-011 | LiteLLM adoption | Evaluate gateway requirements |
| TS-012 | OpenTelemetry backend | Select compatible tracing infrastructure |
| TS-013 | Metrics backend | Prometheus-compatible solution |
| TS-014 | Object storage | Select based on file requirements |
| TS-015 | Deployment provider | Evaluate cost, reliability, and operational requirements |
| TS-016 | Frontend state management | Select based on actual complexity |
| TS-017 | Frontend API client | Standardize during implementation |
| TS-018 | UI component library | Evaluate during frontend foundation |
| TS-019 | Database connection pooling | Determine deployment requirements |
| TS-020 | Production secret management | Select deployment-compatible solution |

These decisions should be resolved incrementally.

Do not block the entire implementation because a non-critical technology choice remains open.

# 18. Technology Selection and Change Management

Technology changes must follow a controlled process.

Before introducing a new dependency, engineers should evaluate:

1. Which problem does it solve?
2. Is the capability already available in the existing stack?
3. Does it introduce architectural complexity?
4. Does it affect security?
5. Does it introduce new operational requirements?
6. Does it duplicate existing functionality?
7. Is it compatible with current dependencies?
8. Is it justified for the MVP?

Technology changes affecting architectural boundaries must be documented in `DECISIONS.md`.

Dependency changes should also be reflected in the project changelog when materially relevant.

# 19. Implementation Standards

The following requirements apply to all implementation work.

1. Use Python and FastAPI for backend development.
2. Use React and TypeScript for frontend development.
3. Maintain the modular monolith architecture.
4. Use PostgreSQL as the authoritative application database.
5. Use pgvector for the initial vector retrieval architecture.
6. Use Redis only for temporary state and coordination.
7. Use LangGraph for agent workflow orchestration.
8. Keep model-provider access behind a replaceable abstraction.
9. Keep external integrations behind domain-owned adapters.
10. Validate all external and LLM-generated inputs.
11. Maintain structured logging.
12. Instrument important application and AI execution paths.
13. Use migration-controlled database schema changes.
14. Maintain separate development, testing, staging, and production configurations.
15. Avoid unnecessary infrastructure dependencies.
16. Record significant technology decisions.
17. Never introduce a new framework solely because it is popular.
18. Keep frontend and backend authorization responsibilities separate.
19. Ensure background jobs are recoverable and observable.
20. Preserve all product-level workflow and security requirements.

# 20. Relationship with Other Documentation

| Document | Relationship |
|---|---|
| `ARCHITECTURE.md` | Overall architectural boundaries |
| `SYSTEM_DESIGN.md` | Runtime component design |
| `DATABASE_SCHEMA.md` | Database structure |
| `API_SPECIFICATION.md` | Backend API contracts |
| `INTEGRATION_DESIGN.md` | External provider integration |
| `AGENT_DESIGN.md` | Agent responsibilities |
| `AGENT_WORKFLOWS.md` | Workflow orchestration |
| `MEMORY_ARCHITECTURE.md` | Persistent memory implementation |
| `TOOL_REGISTRY.md` | Tool registration and execution |
| `GUARDRAILS.md` | Security and authorization |
| `EVALUATION.md` | AI quality evaluation |
| `OBSERVABILITY.md` | Monitoring and tracing |
| `MODEL_ROUTING.md` | Model provider abstraction and routing |
| `CODING_STANDARDS.md` | Code organization and conventions |
| `ERROR_HANDLING.md` | Error handling conventions |
| `TESTING.md` | Testing strategy |
| `IMPLEMENTATION_PLAN.md` | Development sequencing |
| `DECISIONS.md` | Final technology decisions |

# 21. Final Architectural Summary

ActFlow will use a Python-based modular monolith with FastAPI, LangGraph, PostgreSQL, pgvector, and Redis as its preferred architectural foundation.

React and TypeScript will provide the frontend.

Langfuse and DeepEval will support AI observability and evaluation.

LiteLLM, OpenTelemetry, Sentry, Prometheus-compatible metrics, and Celery or ARQ remain proposed or candidate technologies pending implementation decisions.

The architecture prioritizes:

- Simplicity over premature complexity.
- Reliable business state over temporary infrastructure state.
- Backend authorization over LLM decisions.
- Modular ownership over tightly coupled implementations.
- Replaceable providers over vendor lock-in.
- Observability over opaque AI execution.
- Controlled external actions over unrestricted automation.

**Final technology selections must be recorded in `DECISIONS.md` before being treated as finalized architectural commitments.**

---

**Document Status:** Proposed Engineering Specification  
**Target Release:** MVP Q1 2027  
**Next Review:** During backend and infrastructure foundation implementation.