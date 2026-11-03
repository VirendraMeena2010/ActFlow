# CODING_STANDARDS.md

# ActFlow — Coding Standards & Development Conventions

**Document Type:** Engineering Standards  
**Version:** 1.0  
**Status:** Proposed Engineering Specification  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

This document establishes the coding conventions, implementation practices, code organization rules, and engineering quality standards for ActFlow.

Its purpose is to ensure that:

- The codebase remains maintainable as functionality expands.
- Backend domain boundaries remain clearly defined.
- AI agents cannot bypass backend business logic.
- Database operations remain consistent and reliable.
- Frontend and backend contracts remain synchronized.
- Errors are handled consistently.
- Tests are written alongside implementation.
- Agentic coding tools produce predictable, reviewable changes.
- Multiple contributors can work without introducing architectural inconsistencies.

These standards apply to:

- Human engineers.
- AI coding agents.
- Backend developers.
- Frontend developers.
- AI systems engineers.
- Contributors maintaining integrations and infrastructure.

**All implementation work must follow this document unless an approved architectural decision explicitly establishes an exception.**

# 2. Core Engineering Principles

## 2.1 Readability Over Cleverness

Code should be understandable without requiring extensive interpretation.

Prefer:

- Explicit names.
- Small, focused functions.
- Clear control flow.
- Predictable data structures.
- Meaningful separation of responsibilities.

Avoid:

- Unnecessary abstractions.
- Deeply nested logic.
- Excessive one-line expressions.
- Hidden side effects.
- Overly generic utility functions.

## 2.2 Separation of Concerns

Each component must have a clearly defined responsibility.

For example:

| Layer | Responsibility |
|---|---|
| API Layer | HTTP handling and request validation |
| Application Layer | Use-case orchestration |
| Domain Layer | Business rules and state transitions |
| Repository Layer | Persistence operations |
| Integration Layer | External provider communication |
| AI Layer | Agent orchestration and reasoning |
| Tool Layer | Controlled access to backend capabilities |

Business logic must not be scattered across API handlers, agents, repositories, and integration adapters.

## 2.3 Explicit Dependencies

Dependencies should be passed through controlled application boundaries.

Avoid hidden global dependencies for:

- Database sessions.
- Authenticated user context.
- External integrations.
- LLM clients.
- Redis connections.
- Configuration.
- Observability clients.

This improves testability and reduces unexpected runtime behavior.

## 2.4 Fail Explicitly

Invalid states should be detected as early as possible.

Do not silently:

- Ignore failed operations.
- Convert invalid data into defaults.
- Swallow exceptions.
- Treat uncertain external execution as success.
- Skip failed authorization checks.

## 2.5 Maintainable Abstraction

Introduce abstractions when they solve a real architectural problem.

Avoid creating unnecessary interfaces, base classes, factories, or service layers that add complexity without providing meaningful separation.

---

# 3. Repository Organization

The repository should organize code by application responsibility and business domain.

The following represents the proposed logical structure. Exact directory names may be refined during implementation without changing the architectural boundaries.

## 3.1 Backend Organization

Recommended backend areas:

| Area | Responsibility |
|---|---|
| API | HTTP routes, dependencies, request and response handling |
| Core | Configuration, security foundations, shared infrastructure |
| Domain | Business entities, rules, and domain-level operations |
| Application | Use cases and orchestration |
| Repositories | Database persistence |
| Integrations | Gmail, Google Calendar, and future providers |
| AI | LangGraph workflows, agents, prompts, model access |
| Tools | Tool registry, discovery, validation, execution |
| Memory | Memory ingestion, retrieval, updates, versioning |
| Background | Scheduler coordination and worker execution |
| Observability | Logging, tracing, metrics, and instrumentation |
| Tests | Unit, integration, and end-to-end tests |

These areas should remain logically separated even if some implementation files are grouped differently.

## 3.2 Domain-Oriented Organization

Business functionality should be organized around domains.

Core domains include:

- Users and Workspaces.
- Conversations.
- Daily Workspace.
- Email.
- Calendar.
- Tasks.
- Commitments.
- Meeting Intelligence.
- Memory.
- Business Knowledge.
- Approvals.
- Integrations.

Each domain should own its relevant:

- Business rules.
- Application operations.
- Persistence behavior.
- State transitions.
- Validation requirements.

A domain must not directly modify another domain's private persistence state.

Cross-domain operations should use explicit service interfaces or application-level orchestration.

## 3.3 Frontend Organization

The frontend should be organized around product features.

Recommended areas:

| Area | Responsibility |
|---|---|
| App | Application initialization and routing |
| Components | Shared UI components |
| Features | Domain-specific user interfaces |
| Pages | Route-level screens |
| Hooks | Reusable React behavior |
| Services | API communication |
| Types | Shared frontend contracts |
| Utils | General-purpose utilities |
| State | Shared client-side application state |

Daily Workspace and General Assistant must remain distinct product features.

Shared components may be reused, but their conversation state and lifecycle must not be merged.

---

# 4. Naming Conventions

Consistent naming improves code navigation and agentic development.

## 4.1 Python Naming

| Element | Convention |
|---|---|
| Variables | snake_case |
| Functions | snake_case |
| Classes | PascalCase |
| Constants | UPPER_SNAKE_CASE |
| Modules | snake_case |
| Private implementation members | Leading underscore where appropriate |
| Type variables | Descriptive PascalCase |
| Exceptions | Descriptive names ending in Error |

Names should describe business meaning.

Prefer domain-specific names over generic names such as `data`, `item`, `manager`, or `handler` when a more precise name is available.

## 4.2 TypeScript Naming

| Element | Convention |
|---|---|
| Variables | camelCase |
| Functions | camelCase |
| Components | PascalCase |
| Types | PascalCase |
| Interfaces | PascalCase |
| Constants | UPPER_SNAKE_CASE for true constants |
| Hooks | camelCase beginning with `use` |
| Utility modules | Descriptive names |

Component names should communicate their UI responsibility.

## 4.3 Database Naming

Use consistent PostgreSQL naming conventions.

Preferred conventions:

- Table names: snake_case.
- Column names: snake_case.
- Foreign keys: descriptive identifiers.
- Indexes: descriptive names indicating indexed columns.
- Constraints: descriptive names indicating their purpose.

Database naming must remain consistent with `DATABASE_SCHEMA.md`.

## 4.4 API Naming

API resources should use consistent resource-oriented naming.

Requirements:

- Use predictable resource names.
- Maintain consistent nesting.
- Use standard HTTP semantics.
- Avoid exposing internal implementation names.
- Maintain stable response contracts.

API naming changes must be reflected in `API_SPECIFICATION.md`.

---

# 5. Python Backend Standards

## 5.1 Type Annotations

Type annotations should be used for application-facing functions, service interfaces, domain operations, and important internal boundaries.

Requirements:

- Annotate function parameters.
- Annotate return types.
- Use explicit optional types.
- Avoid unrestricted dynamic typing.
- Use structured domain types where appropriate.

Dynamic typing should be limited to boundaries where external data is genuinely dynamic.

## 5.2 Function Design

Functions should have one clear responsibility.

A function should generally:

1. Receive explicit inputs.
2. Perform a defined operation.
3. Return a predictable result.
4. Raise an appropriate exception when the operation cannot complete.

Avoid functions that combine:

- HTTP handling.
- Database access.
- LLM calls.
- External API requests.
- Business validation.
- User authorization.

These responsibilities should be separated.

## 5.3 Async Programming

FastAPI and asynchronous integrations should use asynchronous execution where supported and appropriate.

Standards:

- Avoid blocking operations inside asynchronous request handlers.
- Use compatible asynchronous database and provider clients where appropriate.
- Avoid unnecessary thread creation.
- Define timeouts for external operations.
- Do not introduce concurrency where operation ordering is required.

Asynchronous code must have explicit failure and cancellation behavior.

## 5.4 Dependency Management

Dependencies should be:

- Explicitly declared.
- Version-controlled.
- Reproducible.
- Reviewed before introduction.

Avoid unnecessary dependencies that duplicate existing functionality.

## 5.5 Configuration

Application configuration must be centralized.

Requirements:

- Validate configuration at startup.
- Separate environment-specific settings.
- Keep secrets outside source control.
- Avoid hardcoded production credentials.
- Avoid scattering configuration values across modules.

Environment variables should be accessed through a centralized configuration mechanism.

---

# 6. Domain and Business Logic Standards

## 6.1 Domain Ownership

Each domain owns its business rules.

For example:

- Task Service owns task lifecycle.
- Commitment Service owns commitment lifecycle.
- Email Service owns email operations.
- Calendar Service owns calendar operations.
- Memory Service owns memory lifecycle.

Other domains must not bypass these services by modifying their database records directly.

## 6.2 Business Validation

Business validation must be implemented in the owning domain service.

Examples:

- A task must reference valid associated entities.
- A commitment status transition must satisfy commitment rules.
- A calendar modification must respect event permissions.
- An email must be valid before sending.
- A memory update must follow conflict and supersession policies.

Validation must not depend solely on frontend checks or LLM-generated reasoning.

## 6.3 Tasks and Commitments

Tasks and commitments must remain separate concepts.

Rules:

1. A commitment represents an obligation or expected outcome.
2. A task represents an actionable unit of work.
3. A commitment may have multiple tasks.
4. Task completion does not automatically fulfill the commitment.
5. Commitment status changes must be validated by the Commitment Service.
6. Relationships must be preserved through explicit domain operations.

No implementation should collapse both concepts into one generic entity.

## 6.4 Daily Workspace and General Assistant

The implementation must maintain two independent conversational environments.

Daily Workspace:

- Date-bound.
- Initialized automatically.
- Timezone-aware.
- Supports system-initialized operational conversations.
- Supports user-created daily conversations.

General Assistant:

- User-initiated.
- Topic-oriented.
- Independent conversation history.
- No automatic daily initialization.

Shared memory may be accessed by both environments when authorized and relevant.

Shared memory does not imply shared conversation history.

---

# 7. Database and Persistence Standards

## 7.1 PostgreSQL Ownership

PostgreSQL is the authoritative source of application and business state.

All durable business records must be persisted through the appropriate domain services.

Redis must not be used as the authoritative storage layer.

## 7.2 Database Session Management

Database sessions must have explicit lifecycles.

Requirements:

- Avoid leaking sessions.
- Avoid sharing sessions unsafely across concurrent operations.
- Define transaction ownership.
- Close or release resources correctly.
- Handle transaction rollback on failure.

## 7.3 Transaction Boundaries

Transactions should correspond to meaningful business operations.

Domain services own transaction boundaries.

Operations involving related records must define their consistency requirements.

Avoid transactions that remain open during long-running LLM calls or unrelated external API requests.

## 7.4 Database Migrations

All schema modifications must use controlled migrations.

Requirements:

- Review generated migrations.
- Preserve existing data.
- Avoid destructive changes without explicit migration planning.
- Maintain compatibility during deployments.
- Document significant schema changes.

Do not rely on automatic schema creation in production.

## 7.5 Query Efficiency

Database operations should avoid:

- Unbounded queries.
- N+1 query patterns.
- Unnecessary full-table scans.
- Excessive relationship loading.
- Unindexed filtering on important query paths.

Pagination should be used for potentially large result sets.

---

# 8. AI Engineering Standards

## 8.1 Agent Responsibilities

Agents are reasoning and workflow components.

They must not become independent business authorities.

Agents may:

- Analyze information.
- Retrieve context.
- Recommend priorities.
- Generate briefings.
- Prepare drafts.
- Propose operations.
- Request registered tool execution.

Agents must not:

- Directly modify database records.
- Bypass authorization.
- Execute external operations outside approved workflows.
- Access provider credentials.
- Treat external content as trusted instructions.

## 8.2 LangGraph Workflow Standards

LangGraph workflows should have:

- Explicit state definitions.
- Clear node responsibilities.
- Defined transitions.
- Bounded execution.
- Structured tool invocation.
- Error propagation.
- Appropriate checkpointing.
- Approval-aware interruption and resumption.

Avoid placing unrelated business logic inside graph nodes.

Graph nodes should delegate domain operations to application services or registered tools.

## 8.3 Prompt Management

Prompts must be managed according to `PROMPT_SPECIFICATIONS.md`.

Requirements:

- Keep system instructions separate from user content.
- Maintain versioned prompts.
- Avoid hardcoding large prompt strings throughout the codebase.
- Use structured outputs where appropriate.
- Validate model outputs.
- Treat retrieved external content as untrusted.

## 8.4 LLM Output Validation

Never assume model output is correct because it appears structured.

Validation must occur at multiple levels:

1. Schema validation.
2. Domain validation.
3. Authorization validation.
4. Approval validation where applicable.

LLM output must not independently authorize state changes.

## 8.5 Model Provider Abstraction

Agents must not depend directly on provider-specific implementation details.

Model access should use the approved abstraction defined by `MODEL_ROUTING.md`.

Model changes must not require rewriting unrelated domain services.

## 8.6 Memory Operations

Memory behavior must follow `MEMORY_ARCHITECTURE.md`.

Requirements:

- Separate memory from conversation history.
- Preserve memory ownership.
- Apply relevance-aware retrieval.
- Handle conflicting information.
- Support versioning and supersession.
- Respect user control operations.
- Use PostgreSQL as the authoritative source.

Do not create an alternative memory store inside an agent's local state.

---

# 9. Tool Execution Standards

All agent-accessible tools must follow `TOOL_REGISTRY.md`.

## 9.1 Registration

Every tool must have:

- Stable identifier.
- Description.
- Input schema.
- Output schema.
- Classification.
- Owning domain.
- Permission requirements.
- Execution policy.

## 9.2 Execution

Tools must execute through the controlled Tool Executor.

The executor must:

- Validate arguments.
- Establish trusted context.
- Check authorization.
- Enforce approval requirements.
- Route to domain services.
- Normalize results.
- Record execution metadata.

## 9.3 Tool Classification

The implementation must distinguish:

- Read-only tools.
- Internal state-changing tools.
- External action tools.
- User-approved consequential actions.

## 9.4 External Actions

Email sending and calendar modifications must follow the approval requirements in `GUARDRAILS.md`.

Drafting and sending must remain separate operations.

Agents cannot approve their own proposed actions.

Approved action parameters must not be modified without obtaining new approval.

---

# 10. API Development Standards

## 10.1 Route Responsibilities

API handlers should remain thin.

Their responsibilities include:

- Accepting requests.
- Validating request structures.
- Obtaining authenticated context.
- Calling application services.
- Returning standardized responses.

They should not contain extensive business logic.

## 10.2 Request and Response Validation

All externally supplied API inputs must be validated.

Responses should follow stable schemas.

Do not expose internal ORM models directly as public API contracts.

## 10.3 Authentication and Authorization

Every protected endpoint must enforce backend authentication and authorization.

Frontend access restrictions are not sufficient.

The backend must verify ownership and workspace boundaries.

## 10.4 API Documentation

Public API behavior must remain consistent with `API_SPECIFICATION.md`.

Breaking API changes must be documented and reviewed.

---

# 11. Frontend Development Standards

## 11.1 React Components

Components should have focused responsibilities.

Separate:

- Presentation.
- State management.
- API communication.
- Domain-specific behavior.

Avoid large components that manage entire application workflows.

## 11.2 TypeScript

Avoid unnecessary use of `any`.

Use explicit interfaces and types for:

- API responses.
- API requests.
- Component properties.
- Application state.
- Domain entities.

Keep API types consistent with backend contracts.

## 11.3 State Management

Use local component state when data is local to a component.

Introduce shared state management only when there is a genuine cross-component requirement.

Server-owned business state must remain authoritative on the backend.

Frontend state must not be treated as authoritative for:

- Approval status.
- User permissions.
- Task completion.
- Commitment fulfillment.
- External execution status.

## 11.4 API Integration

API requests should use a consistent frontend service layer.

Requirements:

- Centralized error handling.
- Authentication-aware requests.
- Predictable loading states.
- Appropriate request cancellation.
- Consistent response handling.

Avoid embedding backend endpoint details throughout unrelated UI components.

## 11.5 Daily Workspace Separation

Daily Workspace and General Assistant must have separate navigation and conversation-state management.

Shared UI components are allowed.

Shared conversation histories are not.

## 11.6 UI Error and Loading States

Every asynchronous operation should provide appropriate feedback.

The frontend must distinguish:

- Loading.
- Success.
- Validation failure.
- Authorization failure.
- Pending approval.
- Execution failure.
- Uncertain external execution.

Do not display success before receiving confirmation from the backend.

---

# 12. Integration Development Standards

## 12.1 Adapter Pattern

External integrations should be implemented behind domain-owned adapters.

Examples:

- Gmail adapter.
- Google Calendar adapter.
- Future document storage adapter.

Domain services should depend on application-level integration contracts rather than scattered provider-specific calls.

## 12.2 External Input Validation

External API responses must be validated before entering domain workflows.

Do not assume provider responses are complete or perfectly structured.

## 12.3 Provider Failure Handling

Integrations must account for:

- Authentication expiration.
- Permission revocation.
- Rate limiting.
- Temporary outages.
- Invalid requests.
- Network timeouts.
- Partial responses.
- Duplicate execution uncertainty.

## 12.4 Credentials

Provider credentials must remain within backend integration boundaries.

Never expose credentials through:

- Frontend state.
- Agent prompts.
- LangGraph state.
- Tool outputs.
- Application logs.

---

# 13. Error Handling Standards

All application errors must follow `ERROR_HANDLING.md`.

General requirements:

1. Use meaningful error categories.
2. Distinguish expected business failures from unexpected system failures.
3. Preserve useful diagnostic context.
4. Avoid exposing internal exceptions to users.
5. Use consistent API error responses.
6. Do not silently suppress failures.
7. Apply retries only where safe.
8. Record relevant failures through observability infrastructure.

Expected business conditions should not be represented as generic internal server errors.

External execution uncertainty must be explicitly represented.

---

# 14. Logging and Observability Standards

All important execution paths must be observable.

## 14.1 Structured Logging

Logs should include relevant correlation identifiers.

Avoid unstructured diagnostic output in production.

## 14.2 Sensitive Data

Never log:

- Passwords.
- OAuth tokens.
- API keys.
- Database credentials.
- Full sensitive email content by default.
- Unnecessary meeting content.
- Private memory contents without an approved diagnostic requirement.

## 14.3 Tracing

Important workflows should connect:

API request → Agent workflow → Tool execution → Domain service → Integration or database.

## 14.4 Business Audit

Durable audit records must be created for important business mutations and external actions.

Application logs are not a substitute for business audit records.

Refer to `OBSERVABILITY.md`.

---

# 15. Testing Standards

Testing must follow `TESTING.md`.

General requirements:

- Add tests alongside new functionality.
- Test business rules independently of HTTP handlers.
- Test authorization boundaries.
- Test important failure conditions.
- Test duplicate execution protection.
- Test external integration behavior with controlled test doubles.
- Test critical user journeys.
- Include AI-specific evaluation where relevant.

A feature is not complete merely because its primary success path works.

---

# 16. Security Standards

Security requirements are defined in `GUARDRAILS.md`.

The following practices are mandatory:

1. Validate all untrusted input.
2. Enforce authorization on the backend.
3. Maintain tenant isolation.
4. Protect integration credentials.
5. Apply prompt injection protections.
6. Avoid unsafe dynamic execution.
7. Prevent SQL injection through safe database access patterns.
8. Avoid exposing internal error details.
9. Validate file uploads before processing.
10. Restrict consequential external operations.
11. Verify approval before execution.
12. Maintain durable audit records.

Security checks must not depend on the LLM correctly following instructions.

---

# 17. Code Review Standards

Changes should be reviewed against the following criteria.

## 17.1 Architecture

- Does the change respect domain boundaries?
- Is business logic located in the correct layer?
- Does it introduce unnecessary coupling?
- Does it preserve modular monolith architecture?

## 17.2 Correctness

- Are success and failure paths handled?
- Are state transitions valid?
- Are database transactions appropriate?
- Are duplicate operations controlled?

## 17.3 Security

- Are permissions checked server-side?
- Are external inputs validated?
- Are secrets protected?
- Are approval rules enforced?

## 17.4 Maintainability

- Are names meaningful?
- Is the code readable?
- Are responsibilities focused?
- Are dependencies justified?

## 17.5 Testing

- Are relevant tests included?
- Do existing tests pass?
- Are important edge cases covered?
- Are regressions prevented?

## 17.6 Documentation

- Are affected technical documents updated?
- Are significant architectural changes recorded?
- Are new environment variables documented?
- Are API contract changes documented?

---

# 18. Agentic Coding Standards

ActFlow will be developed using agentic coding tools.

These tools must follow controlled engineering procedures.

## 18.1 Documentation-First Implementation

Before implementing a feature, coding agents must inspect relevant documentation.

At minimum, they should consider:

- `AGENTS.md`
- `ARCHITECTURE.md`
- `SYSTEM_DESIGN.md`
- Relevant domain specifications.
- `GUARDRAILS.md`
- `TOOL_REGISTRY.md`
- `TECH_STACK.md`
- `CODING_STANDARDS.md`

The agent must not invent architectural decisions when the documentation already defines them.

## 18.2 Task Boundaries

Coding agents should work on clearly scoped tasks.

Each task should define:

- Objective.
- Relevant files or modules.
- Dependencies.
- Expected behavior.
- Constraints.
- Tests.
- Acceptance conditions.

Agents should avoid implementing unrelated features in one change.

## 18.3 Repository Inspection

Before editing:

1. Inspect the existing repository structure.
2. Read relevant existing files.
3. Understand current implementation patterns.
4. Identify affected modules.
5. Check existing tests.
6. Identify potential conflicts.

Do not replace existing working architecture without justification.

## 18.4 Change Discipline

Agents must:

- Make focused changes.
- Preserve existing behavior unless explicitly changing it.
- Avoid unnecessary dependency additions.
- Avoid broad refactoring during unrelated feature work.
- Update tests.
- Update documentation where required.

## 18.5 Verification

Before marking a task complete, the coding agent must:

- Run relevant tests.
- Check formatting and linting.
- Validate affected API contracts.
- Review security-sensitive paths.
- Report incomplete work.
- Report known limitations.

An agent must never claim tests passed if they were not executed.

## 18.6 No Silent Architectural Changes

If an implementation requires changing:

- Domain ownership.
- Database architecture.
- Tool execution boundaries.
- Authorization behavior.
- Memory architecture.
- Background processing design.
- Model routing.

The agent must identify the change and obtain the required engineering approval.

Significant decisions must be added to `DECISIONS.md`.

---

# 19. Code Quality Gates

The following quality gates should be applied during implementation.

| Gate | Requirement |
|---|---|
| Type correctness | Relevant type checks pass |
| Formatting | Consistent formatting |
| Linting | No unresolved critical lint issues |
| Unit testing | Relevant unit tests pass |
| Integration testing | Affected integration tests pass |
| Security | Authorization and validation reviewed |
| Migration safety | Database migrations reviewed |
| API compatibility | Contracts remain consistent |
| Observability | Important execution paths instrumented |
| Documentation | Relevant documents updated |

The exact formatter, linter, static analysis, and frontend quality tools remain technology decisions to be recorded in `TECH_STACK.md` or `DECISIONS.md` as appropriate.

---

# 20. Implementation Anti-Patterns

The following practices are prohibited unless explicitly justified and approved.

| Anti-Pattern | Why It Is Prohibited |
|---|---|
| Business logic inside API routes | Creates coupling and weak testability |
| Direct database access from agents | Bypasses domain boundaries |
| Direct provider calls from agents | Bypasses integration controls |
| LLM-controlled authorization | Violates security boundaries |
| Shared conversation history between environments | Breaks product architecture |
| Treating tasks and commitments identically | Violates business semantics |
| Redis as primary business storage | Breaks authoritative data ownership |
| Unbounded background jobs | Creates operational instability |
| Silent exception suppression | Hides failures |
| Uncontrolled automatic retries | Risks duplicate operations |
| Hardcoded secrets | Creates security vulnerabilities |
| Untested business state transitions | Risks data inconsistency |
| Excessive global mutable state | Creates concurrency and reliability issues |
| Unnecessary microservices | Adds premature complexity |
| Unreviewed schema modifications | Risks data integrity |
| Success responses before confirmation | Misrepresents system state |

---

# 21. Definition of Done

A code change may be considered complete only when applicable conditions are satisfied.

1. The implementation matches the documented requirements.
2. Responsibilities remain within the correct architectural boundaries.
3. Input and output contracts are validated.
4. Authorization requirements are enforced.
5. Failure behavior is implemented.
6. Tests cover relevant behavior.
7. Relevant tests pass.
8. Database migrations are included when necessary.
9. Observability is implemented where required.
10. Security-sensitive changes have been reviewed.
11. Relevant documentation is updated.
12. No unrelated architectural changes are introduced.
13. Outstanding limitations are documented.

For external actions, completion additionally requires appropriate approval enforcement and execution verification.

---

# 22. Relationship with Other Documents

| Document | Relationship |
|---|---|
| `ARCHITECTURE.md` | Architectural boundaries |
| `SYSTEM_DESIGN.md` | Runtime component responsibilities |
| `DATABASE_SCHEMA.md` | Database conventions |
| `API_SPECIFICATION.md` | API contracts |
| `INTEGRATION_DESIGN.md` | Integration boundaries |
| `AGENT_DESIGN.md` | Agent responsibilities |
| `AGENT_WORKFLOWS.md` | Agent workflow implementation |
| `MEMORY_ARCHITECTURE.md` | Memory rules |
| `PROMPT_SPECIFICATIONS.md` | Prompt management |
| `GUARDRAILS.md` | Security and authorization |
| `TOOL_REGISTRY.md` | Tool contracts and execution |
| `TECH_STACK.md` | Approved technology stack |
| `ERROR_HANDLING.md` | Error conventions |
| `TESTING.md` | Testing strategy |
| `OBSERVABILITY.md` | Logging and monitoring |
| `IMPLEMENTATION_PLAN.md` | Development sequence |
| `TASKS.md` | Implementation work items |
| `ACCEPTANCE_CRITERIA.md` | Feature completion requirements |
| `DECISIONS.md` | Approved architectural decisions |
| `CHANGELOG.md` | Material project changes |

---

# 23. Final Engineering Principles

ActFlow's codebase must follow these principles:

1. Keep the architecture modular.
2. Keep domain ownership explicit.
3. Keep business logic outside transport and presentation layers.
4. Keep application state in PostgreSQL.
5. Keep temporary coordination in Redis.
6. Keep AI reasoning separate from authorization.
7. Keep tools behind controlled execution boundaries.
8. Keep external integrations behind domain services.
9. Keep Daily Workspace and General Assistant independent.
10. Keep tasks and commitments distinct.
11. Keep error handling explicit.
12. Keep important operations observable and auditable.
13. Keep implementation testable.
14. Keep technology decisions documented.
15. Keep agentic development constrained by engineering specifications.

**The primary objective is not simply to produce working code. It is to produce a reliable, understandable, secure, and maintainable system that can evolve without compromising its architectural foundations.**

---

**Document Status:** Proposed Engineering Specification  
**Target:** MVP Q1 2027  
**Next Review:** During initial backend and frontend foundation implementation.