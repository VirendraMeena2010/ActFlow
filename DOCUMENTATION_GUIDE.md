# ActFlow — Documentation Guide

**Document:** Documentation Guide  
**Version:** 1.0  
**Purpose:** Documentation Navigation, Ownership and Reading Guide  
**Project:** ActFlow  
**Target Release:** MVP — Q1 2027

---

# 1. Purpose of This Document

ActFlow contains multiple documentation files covering product requirements, architecture, AI engineering, technical standards, implementation planning, and project governance.

Each document serves a specific purpose.

This guide explains:

- Which documentation files exist.
- Why each document is necessary.
- What information each document contains.
- Which document should be consulted for a particular type of question.
- How documents relate to one another.
- Which documents are authoritative for different decisions.
- In what order developers and AI coding agents should read the documentation.
- How documentation should be maintained as the project evolves.

The objective is to prevent confusion, duplicated requirements, conflicting technical decisions, and implementation based on incomplete context.

**This document is a navigation and interpretation guide. It does not replace the individual documentation files.**

# 2. Documentation Structure

The ActFlow documentation is organized into six major categories and a project-root instruction file.

<escape>
ActFlow/
│
├── AGENTS.md
│
└── docs/
    │
    ├── DOCUMENTATION_GUIDE.md
    │
    ├── 01 · Product definition/
    │
    ├── 02 · Architecture/
    │
    ├── 03 · AI engineering/
    │
    ├── 04 · Engineering standards/
    │
    └── 05 · Development execution/
</escape>

Each category answers a different question:

| Category | Primary Question |
|---|---|
| Product Definition | What are we building, for whom, and why? |
| Architecture | How should the complete system be structured? |
| AI Engineering | How should the AI capabilities behave and operate? |
| Engineering Standards | How should the system be implemented and maintained? |
| Development Execution | What should be built, in what order, and how is completion verified? |
| Root Instructions | How should developers and AI coding agents work on this project? |

# 3. Root-Level Documentation

## `AGENTS.md`

**Location:** `ActFlow/AGENTS.md`

### Why this document exists

`AGENTS.md` establishes the working instructions for developers and AI coding agents contributing to ActFlow.

It prevents contributors from implementing features without understanding the product, architecture, security requirements, and engineering conventions.

### What it contains

- Project overview.
- Documentation hierarchy.
- Foundational product concepts.
- Daily Workspace and General Assistant separation.
- Memory architecture principles.
- Task and commitment distinctions.
- Architecture boundaries.
- Backend and frontend responsibilities.
- AI agent implementation rules.
- Database and API implementation rules.
- Security and authorization requirements.
- External action approval requirements.
- Testing and quality expectations.
- Documentation maintenance rules.
- Implementation workflow.
- Prohibited implementation practices.

### When to read it

Read this before starting any implementation task, particularly when using an AI coding agent.

It establishes how contributors must approach the rest of the documentation.

---

# 4. Product Definition Documentation

**Directory:** `docs/01 · Product definition/`

This category defines ActFlow's product identity, user needs, functional behavior, and MVP boundaries.

It answers:

- What problem does ActFlow solve?
- Who is the intended user?
- What should the product do?
- How should users interact with it?
- What belongs in the MVP?

## 4.1 `PRD.md`

**Purpose:** Product Requirements Document.

### Why it exists

The PRD establishes the overall product vision and requirements.

It acts as the primary reference for understanding what ActFlow is intended to become.

### What it contains

- Product overview.
- Problem statement.
- Target users.
- User pain points.
- Product vision.
- Goals and non-goals.
- Functional requirements.
- Non-functional requirements.
- Core capabilities.
- Product constraints.
- Success criteria.
- MVP direction.
- Future opportunities.

### When to consult it

Use this document when:

- Understanding the purpose of ActFlow.
- Evaluating whether a feature belongs in the product.
- Making product-level decisions.
- Reviewing whether implementation satisfies the intended requirements.

## 4.2 `USER_FLOWS.md`

**Purpose:** User Journey and Interaction Flow Specification.

### Why it exists

A product requirement explains what a feature should do. A user flow explains how the user experiences it.

This document defines the sequence of interactions between users and ActFlow.

### What it contains

- Onboarding journeys.
- Workspace selection.
- Daily Workspace initialization.
- General Assistant conversations.
- Daily operational conversations.
- Daily Cockpit interactions.
- Task management flows.
- Commitment management flows.
- Email intelligence journeys.
- Meeting preparation flows.
- Memory inspection and correction.
- Approval and execution journeys.
- Error and recovery journeys.

### When to consult it

Use this document when designing:

- Frontend screens.
- Navigation.
- User interactions.
- Multi-step workflows.
- State transitions visible to users.

## 4.3 `FEATURE_SPECIFICATIONS.md`

**Purpose:** Detailed Feature Behavior Specification.

### Why it exists

High-level product requirements are not sufficient for implementation.

This document translates product capabilities into detailed feature-level behavior.

### What it contains

- Feature descriptions.
- Feature objectives.
- Inputs and outputs.
- Business rules.
- Expected behavior.
- User interactions.
- Validation requirements.
- Feature dependencies.
- Edge cases.
- Error conditions.
- AI involvement.
- Acceptance references.

### When to consult it

Use it before implementing an individual feature.

It helps prevent developers from making assumptions about how a feature should behave.

## 4.4 `MVP_SCOPE.md`

**Purpose:** Minimum Viable Product Scope Definition.

### Why it exists

ActFlow has a broad product vision. Building everything simultaneously would increase complexity and delay validation.

This document separates essential MVP capabilities from later enhancements.

### What it contains

- MVP objectives.
- Included capabilities.
- Excluded capabilities.
- MVP priorities.
- Functional boundaries.
- Simplifications permitted in the MVP.
- Dependencies.
- Release expectations.
- Future-phase considerations.

### When to consult it

Use it when:

- Deciding whether a feature should be implemented now.
- Evaluating scope expansion.
- Prioritizing development.
- Avoiding unnecessary complexity.
- Reviewing release readiness.

---

# 5. Architecture Documentation

**Directory:** `docs/02 · Architecture/`

This category defines how ActFlow is structured technically.

It answers:

- What are the system components?
- How do they communicate?
- Where does business logic live?
- How is data organized?
- How do external systems connect?
- How should requests and workflows move through the system?

## 5.1 `ARCHITECTURE.md`

**Purpose:** High-Level System Architecture.

### Why it exists

This document provides the architectural foundation of ActFlow.

It establishes the major components, architectural principles, boundaries, and technology direction.

### What it contains

- Architectural overview.
- Modular monolith direction.
- Frontend and backend boundaries.
- Domain organization.
- AI orchestration integration.
- Database and infrastructure responsibilities.
- External integrations.
- Security boundaries.
- Scalability considerations.
- Architectural constraints.
- Future evolution.

### When to consult it

Use it when making decisions that affect the overall system structure.

It should be consulted before introducing new major components, services, or infrastructure.

## 5.2 `SYSTEM_DESIGN.md`

**Purpose:** Detailed System Design.

### Why it exists

High-level architecture identifies components, but implementation requires understanding how those components interact.

This document describes the internal system behavior and end-to-end execution paths.

### What it contains

- System component responsibilities.
- Request lifecycle.
- Backend processing.
- AI orchestration flow.
- LangGraph workflow interactions.
- Memory retrieval and persistence.
- Daily Workspace initialization.
- General Assistant lifecycle.
- Task and commitment operations.
- Email processing.
- Meeting preparation.
- Background workflows.
- Approval and execution lifecycle.
- Integration synchronization.
- Error and recovery paths.
- Observability flow.
- Component communication.

### When to consult it

Use it when implementing:

- Backend workflows.
- Cross-domain operations.
- AI orchestration.
- Background processing.
- External action execution.
- Complex request lifecycles.

This is one of the primary documents for understanding how ActFlow works internally.

## 5.3 `DATABASE_SCHEMA.md`

**Purpose:** Logical Database Design.

### Why it exists

The system needs a consistent and reliable representation of its business data.

This document defines the entities, relationships, ownership, constraints, and persistence strategy.

### What it contains

- Database design principles.
- Entity definitions.
- Logical table structures.
- Primary and foreign key relationships.
- Organization isolation.
- Workspace and conversation persistence.
- Task and commitment relationships.
- Memory records and embeddings.
- Email and calendar entities.
- AI workflow tracking.
- Approval and execution records.
- Background jobs.
- Audit events.
- Indexing strategy.
- Transaction management.
- Data lifecycle.
- Security requirements.
- Migration strategy.
- Unresolved database decisions.

### When to consult it

Use it before:

- Creating database models.
- Writing migrations.
- Designing relationships.
- Implementing persistence.
- Optimizing database queries.
- Changing data ownership or lifecycle behavior.

**Important:** This document describes the proposed logical schema. The physical database implementation must be reconciled with actual requirements and finalized decisions.

## 5.4 `API_SPECIFICATION.md`

**Purpose:** Backend API Contract.

### Why it exists

The frontend, backend, and external consumers need a consistent communication contract.

This document defines the API operations exposed by the backend.

### What it contains

- API conventions.
- Endpoint definitions.
- HTTP methods.
- Request structures.
- Response structures.
- Authentication requirements.
- Authorization requirements.
- Validation rules.
- Pagination.
- Error responses.
- Streaming requirements.
- API versioning.
- Idempotency considerations.

### When to consult it

Use it when:

- Creating FastAPI routes.
- Integrating frontend screens.
- Designing request and response models.
- Changing API behavior.
- Reviewing backend/frontend compatibility.

## 5.5 `INTEGRATION_DESIGN.md`

**Purpose:** External Integration Architecture.

### Why it exists

ActFlow depends on external services for important business operations.

This document defines how those services connect to the application.

### What it contains

- Integration architecture.
- Gmail integration.
- Google Calendar integration.
- OAuth considerations.
- Credential management.
- External API communication.
- Data synchronization.
- Webhook considerations.
- Rate limits.
- Retry strategies.
- Provider failures.
- Integration security.
- External action boundaries.

### When to consult it

Use it when implementing or modifying:

- Gmail connectivity.
- Calendar connectivity.
- OAuth authorization.
- External API clients.
- Synchronization workflows.
- Provider-specific behavior.

---

# 6. AI Engineering Documentation

**Directory:** `docs/03 · AI engineering/`

This category defines how AI capabilities are designed, orchestrated, evaluated, secured, and monitored.

It answers:

- What should each agent do?
- How should workflows execute?
- How does memory work?
- How are prompts managed?
- Which tools can agents use?
- How do we prevent unsafe actions?
- How do we evaluate AI quality?
- How do we observe failures and performance?

## 6.1 `AGENT_DESIGN.md`

**Purpose:** AI Agent Architecture and Responsibilities.

### Why it exists

ActFlow uses AI agents for specific business capabilities.

This document prevents agent responsibilities from becoming unclear or overlapping.

### What it contains

- Agent roles.
- Agent responsibilities.
- Agent boundaries.
- Input and output expectations.
- Context requirements.
- Tool access.
- Delegation rules.
- Human approval boundaries.
- Failure behavior.
- Agent interaction principles.

### When to consult it

Use it when creating a new agent, changing an existing agent's responsibilities, or modifying agent coordination.

## 6.2 `AGENT_WORKFLOWS.md`

**Purpose:** AI Workflow Execution Design.

### Why it exists

Individual agents do not describe the complete execution process.

This document defines how agents and workflow nodes cooperate to complete business tasks.

### What it contains

- Workflow definitions.
- Workflow triggers.
- Node responsibilities.
- State transitions.
- Context preparation.
- Retrieval steps.
- Tool invocation.
- Conditional routing.
- Human-in-the-loop stages.
- Retry and recovery behavior.
- Workflow completion.

### When to consult it

Use it when implementing LangGraph workflows or changing multi-step AI processes.

## 6.3 `MEMORY_ARCHITECTURE.md`

**Purpose:** Persistent AI Memory Design.

### Why it exists

ActFlow must retain relevant business context across independent conversations and operational sessions.

This document defines how memory is captured, stored, retrieved, updated, and controlled.

### What it contains

- Memory architecture.
- Founder Profile.
- Business Knowledge.
- Recent Operations.
- Ephemeral Context.
- Memory extraction.
- Memory validation.
- Memory persistence.
- Semantic retrieval.
- Relevance ranking.
- Memory correction.
- Supersession.
- Exclusion and deletion.
- Provenance.
- User control.
- Cross-environment access rules.

### When to consult it

Use it when implementing any memory-related functionality.

This includes memory extraction, retrieval, editing, deletion, versioning, and embedding generation.

## 6.4 `PROMPT_SPECIFICATIONS.md`

**Purpose:** Prompt Engineering and Prompt Management.

### Why it exists

AI behavior depends heavily on instructions and contextual inputs.

This document defines the prompt requirements for different agents and workflows.

### What it contains

- Prompt architecture.
- System instruction requirements.
- Agent-specific prompts.
- Context injection.
- Structured output requirements.
- Prompt variables.
- Prompt versioning.
- Prompt security.
- Prompt testing.
- Change management.

### When to consult it

Use it when writing, modifying, or evaluating prompts.

## 6.5 `GUARDRAILS.md`

**Purpose:** AI Safety and Execution Guardrails.

### Why it exists

ActFlow handles business communications, private information, and consequential external actions.

AI output must never be treated as automatically authorized or trusted.

### What it contains

- Input validation.
- Output validation.
- Prompt injection defenses.
- Untrusted external content handling.
- Tool authorization.
- Sensitive data protection.
- Approval requirements.
- External action controls.
- Agent permission boundaries.
- Execution verification.
- Audit requirements.
- Security failure handling.

### When to consult it

Use it before implementing any AI tool, integration, memory operation, approval flow, or external action.

It is a critical authority for AI-related security behavior.

## 6.6 `EVALUATION.md`

**Purpose:** AI Quality and Evaluation Strategy.

### Why it exists

AI features must be evaluated systematically rather than judged only through manual demonstrations.

This document defines how ActFlow measures AI quality.

### What it contains

- Evaluation objectives.
- Evaluation datasets.
- Test cases.
- Quality dimensions.
- Memory retrieval evaluation.
- Agent workflow evaluation.
- Structured output validation.
- Tool selection evaluation.
- Hallucination assessment.
- Regression evaluation.
- Human review.
- Evaluation reporting.
- Release quality gates.

### When to consult it

Use it when building evaluation datasets, testing prompts, validating AI workflows, or changing models.

## 6.7 `OBSERVABILITY.md`

**Purpose:** AI and Application Observability.

### Why it exists

ActFlow must make application and AI execution behavior inspectable.

This document defines how system behavior, failures, latency, and AI operations are monitored.

### What it contains

- Application logging.
- AI traces.
- Workflow tracing.
- Model call observability.
- Tool execution visibility.
- Latency measurement.
- Token and cost tracking.
- Error monitoring.
- Background job monitoring.
- Metrics.
- Correlation identifiers.
- Privacy-aware observability.

### When to consult it

Use it when implementing logs, metrics, traces, debugging, monitoring, and operational dashboards.

## 6.8 `MODEL_ROUTING.md`

**Purpose:** Model Selection and Routing Strategy.

### Why it exists

Different AI tasks may have different requirements for quality, latency, reliability, and cost.

This document defines how model selection should be managed.

### What it contains

- Model provider abstraction.
- Model selection.
- Task-based routing.
- Fallback behavior.
- Provider failure handling.
- Cost considerations.
- Latency considerations.
- Model configuration.
- Model version management.
- Routing evaluation.

### When to consult it

Use it when selecting models, integrating providers, changing routing policies, or implementing fallbacks.

## 6.9 `TOOL_REGISTRY.md`

**Purpose:** AI Tool Registry and Tool Governance.

### Why it exists

Agents require controlled access to application capabilities.

A centralized tool registry prevents arbitrary tool execution and inconsistent authorization.

### What it contains

- Registered tool definitions.
- Tool categories.
- Tool descriptions.
- Input and output schemas.
- Required permissions.
- Authorization requirements.
- Execution boundaries.
- Idempotency considerations.
- Error handling.
- Approval requirements.
- Tool versioning.
- Tool testing.

### When to consult it

Use it when adding, changing, or removing an AI-accessible tool.

---

# 7. Engineering Standards Documentation

**Directory:** `docs/04 · Engineering standards/`

This category defines the engineering conventions used to implement and maintain ActFlow.

It answers:

- Which technologies should be used?
- How should code be organized?
- How should errors be handled?
- How should the application be tested?
- What engineering practices must be followed?

## 7.1 `TECH_STACK.md`

**Purpose:** Technology Stack Definition.

### Why it exists

This document records the preferred and proposed technologies for ActFlow.

It prevents arbitrary technology selection during implementation.

### What it contains

- Backend technology.
- Frontend technology.
- Database.
- Vector storage.
- Caching.
- AI orchestration.
- LLM abstraction.
- Observability.
- Evaluation.
- Background processing.
- Scheduling.
- Deployment considerations.
- Technology alternatives.
- Open stack decisions.

### When to consult it

Use it before introducing a dependency, selecting infrastructure, or changing a technology.

Distinguish preferred technologies from decisions that remain open.

## 7.2 `CODING_STANDARDS.md`

**Purpose:** Coding and Implementation Standards.

### Why it exists

Consistent implementation practices make the codebase easier to understand, test, maintain, and extend.

### What it contains

- Project organization.
- Naming conventions.
- Backend conventions.
- Frontend conventions.
- API standards.
- Database standards.
- AI engineering standards.
- Domain boundaries.
- Security practices.
- Logging conventions.
- Dependency management.
- Code review expectations.
- Documentation expectations.

### When to consult it

Use it during everyday implementation and code review.

## 7.3 `ERROR_HANDLING.md`

**Purpose:** Application and Workflow Error Handling.

### Why it exists

ActFlow depends on databases, AI providers, integrations, and background workers.

Failures must be predictable, observable, and recoverable.

### What it contains

- Error classification.
- Application exceptions.
- API error responses.
- Database failure handling.
- LLM provider failures.
- Tool execution failures.
- Integration errors.
- Background job retries.
- Timeouts.
- Idempotency.
- Partial failure handling.
- Recovery and reconciliation.

### When to consult it

Use it whenever implementing operations that can fail or require retries.

## 7.4 `TESTING.md`

**Purpose:** Software Testing Strategy.

### Why it exists

The application must be validated at multiple levels before features are considered complete.

### What it contains

- Unit testing.
- Integration testing.
- API testing.
- Database testing.
- Frontend testing.
- AI workflow testing.
- Memory evaluation.
- Security testing.
- End-to-end testing.
- Test data management.
- Regression testing.
- CI quality gates.

### When to consult it

Use it when writing tests, planning verification, or deciding whether an implementation is ready for review.

---

# 8. Development Execution Documentation

**Directory:** `docs/05 · Development execution/`

This category turns product and architecture requirements into an organized development process.

It answers:

- What should be built?
- In what order?
- What does completion mean?
- Which decisions have been made?
- What changed between versions?
- How do we know the MVP is ready?

## 8.1 `IMPLEMENTATION_PLAN.md`

**Purpose:** Phased Implementation Roadmap.

### Why it exists

A large system must be implemented in manageable phases with clear dependencies.

### What it contains

- Implementation phases.
- Phase objectives.
- Development sequence.
- Technical dependencies.
- Milestones.
- Parallel workstreams.
- Integration checkpoints.
- Validation checkpoints.
- Release preparation.

### When to consult it

Use it when planning the overall implementation sequence and deciding which phase should begin next.

## 8.2 `TASKS.md`

**Purpose:** Development Task Breakdown.

### Why it exists

Implementation plans define phases, but developers need actionable work items.

This document translates the plan into trackable engineering tasks.

### What it contains

- Task identifiers.
- Task descriptions.
- Priorities.
- Status definitions.
- Dependencies.
- Implementation phases.
- Acceptance references.
- Completion rules.
- Technical backlog.
- Cross-domain tasks.

### When to consult it

Use it when selecting work, assigning tasks, tracking progress, or reviewing development completion.

## 8.3 `ACCEPTANCE_CRITERIA.md`

**Purpose:** Feature and MVP Acceptance Requirements.

### Why it exists

A feature is not complete simply because its basic functionality works.

This document defines the observable conditions that must be satisfied.

### What it contains

- Global acceptance principles.
- Feature-level criteria.
- Business rule verification.
- Workspace isolation.
- Conversation persistence.
- Memory correctness.
- Task and commitment behavior.
- Integration validation.
- AI workflow behavior.
- Approval and execution validation.
- Security requirements.
- Reliability requirements.
- End-to-end scenarios.
- Release gates.

### When to consult it

Use it when implementing, reviewing, testing, and accepting a feature.

## 8.4 `DECISIONS.md`

**Purpose:** Architecture Decision Records and Decision Register.

### Why it exists

Important architectural and product decisions must be traceable.

Without a central decision record, developers may unknowingly introduce conflicting approaches.

### What it contains

- Architectural decisions.
- Product decisions.
- Technology selections.
- Preferred approaches.
- Decision status.
- Alternatives.
- Reasons.
- Consequences.
- Open questions.
- Future decision requirements.

### When to consult it

Use it before changing architectural assumptions, selecting technologies, or resolving open implementation questions.

Do not treat a proposed decision as finalized merely because it appears in this document.

## 8.5 `CHANGELOG.md`

**Purpose:** Project Change History.

### Why it exists

ActFlow will evolve continuously.

This document records meaningful changes so contributors can understand how the project has progressed.

### What it contains

- Version history.
- Added features.
- Changed behavior.
- Fixed issues.
- Removed functionality.
- Security changes.
- Database changes.
- AI and model changes.
- Release notes.

### When to consult it

Use it when preparing releases, reviewing changes, or understanding the history of the project.

---

# 9. Documentation Authority and Conflict Resolution

Multiple documents may discuss the same feature from different perspectives.

For example, the task system appears in product requirements, architecture, database design, API specifications, and acceptance criteria.

These documents are not interchangeable.

Each has a distinct authority.

| Information Type | Primary Authority |
|---|---|
| Product vision and requirements | PRD.md |
| User interaction sequence | USER_FLOWS.md |
| Detailed feature behavior | FEATURE_SPECIFICATIONS.md |
| MVP inclusion and exclusion | MVP_SCOPE.md |
| Overall architecture | ARCHITECTURE.md |
| Internal component interactions | SYSTEM_DESIGN.md |
| Data structures and relationships | DATABASE_SCHEMA.md |
| API contracts | API_SPECIFICATION.md |
| External integrations | INTEGRATION_DESIGN.md |
| Agent responsibilities | AGENT_DESIGN.md |
| AI workflow execution | AGENT_WORKFLOWS.md |
| Persistent memory behavior | MEMORY_ARCHITECTURE.md |
| Prompt requirements | PROMPT_SPECIFICATIONS.md |
| AI and execution security | GUARDRAILS.md |
| AI quality measurement | EVALUATION.md |
| Monitoring and tracing | OBSERVABILITY.md |
| Model selection and routing | MODEL_ROUTING.md |
| AI tool permissions and contracts | TOOL_REGISTRY.md |
| Technology direction | TECH_STACK.md |
| Coding conventions | CODING_STANDARDS.md |
| Failure behavior | ERROR_HANDLING.md |
| Testing strategy | TESTING.md |
| Implementation sequence | IMPLEMENTATION_PLAN.md |
| Actionable development work | TASKS.md |
| Completion verification | ACCEPTANCE_CRITERIA.md |
| Recorded decisions | DECISIONS.md |
| Historical changes | CHANGELOG.md |
| Contributor and agent instructions | AGENTS.md |

## 9.1 Resolving Conflicts

When two documents appear inconsistent:

1. Identify the exact conflicting requirement.
2. Determine which domain owns the decision.
3. Check `DECISIONS.md` for an existing decision.
4. Check whether either document contains an outdated assumption.
5. Review the relevant product and security requirements.
6. Resolve the conflict explicitly.
7. Update all affected documents.
8. Record significant changes in `CHANGELOG.md`.

Do not silently choose whichever document is easiest to implement.

## 9.2 Proposed Versus Finalized Decisions

A document may describe:

- Confirmed product requirements.
- Preferred architecture.
- Proposed technology.
- Open implementation decisions.
- Future possibilities.

These categories must remain distinguishable.

An implementation must not treat an unresolved proposal as an approved final decision.

# 10. Recommended Documentation Reading Order

Different contributors need different reading sequences.

## 10.1 New Developer

Recommended order:

1. `AGENTS.md`
2. `DOCUMENTATION_GUIDE.md`
3. `PRD.md`
4. `MVP_SCOPE.md`
5. `USER_FLOWS.md`
6. `FEATURE_SPECIFICATIONS.md`
7. `ARCHITECTURE.md`
8. `SYSTEM_DESIGN.md`
9. `DATABASE_SCHEMA.md`
10. `API_SPECIFICATION.md`
11. `INTEGRATION_DESIGN.md`
12. `TECH_STACK.md`
13. `CODING_STANDARDS.md`
14. `TESTING.md`

The developer should then read the domain-specific documents relevant to the assigned task.

## 10.2 Backend Developer

Recommended reading:

- `ARCHITECTURE.md`
- `SYSTEM_DESIGN.md`
- `DATABASE_SCHEMA.md`
- `API_SPECIFICATION.md`
- `INTEGRATION_DESIGN.md`
- `CODING_STANDARDS.md`
- `ERROR_HANDLING.md`
- `TESTING.md`
- Relevant AI engineering documents.

## 10.3 Frontend Developer

Recommended reading:

- `PRD.md`
- `USER_FLOWS.md`
- `FEATURE_SPECIFICATIONS.md`
- `MVP_SCOPE.md`
- `API_SPECIFICATION.md`
- `ARCHITECTURE.md`
- `CODING_STANDARDS.md`
- `TESTING.md`

## 10.4 AI Engineer

Recommended reading:

- `PRD.md`
- `SYSTEM_DESIGN.md`
- `AGENT_DESIGN.md`
- `AGENT_WORKFLOWS.md`
- `MEMORY_ARCHITECTURE.md`
- `PROMPT_SPECIFICATIONS.md`
- `GUARDRAILS.md`
- `TOOL_REGISTRY.md`
- `MODEL_ROUTING.md`
- `EVALUATION.md`
- `OBSERVABILITY.md`
- `ERROR_HANDLING.md`

## 10.5 Database Engineer

Recommended reading:

- `ARCHITECTURE.md`
- `SYSTEM_DESIGN.md`
- `DATABASE_SCHEMA.md`
- `MEMORY_ARCHITECTURE.md`
- `API_SPECIFICATION.md`
- `CODING_STANDARDS.md`
- `TESTING.md`
- `DECISIONS.md`

## 10.6 AI Coding Agent

Before modifying code:

1. Read `AGENTS.md`.
2. Read the assigned task in `TASKS.md`.
3. Read the related product specification.
4. Read the relevant architecture and system design.
5. Read the applicable AI engineering documents.
6. Read the relevant database and API specifications.
7. Read the engineering standards.
8. Read the acceptance criteria.
9. Check `DECISIONS.md` for unresolved questions.

An AI coding agent should not read every document in full for every small task. It should read the relevant documents deeply and consult cross-domain documents when necessary.

# 11. Documentation Selection by Development Activity

Use this table when deciding which documents to consult.

| Development Activity | Documents to Read |
|---|---|
| Adding a new product feature | PRD, MVP_SCOPE, FEATURE_SPECIFICATIONS, USER_FLOWS |
| Designing a new screen | USER_FLOWS, FEATURE_SPECIFICATIONS, API_SPECIFICATION |
| Creating a backend module | ARCHITECTURE, SYSTEM_DESIGN, CODING_STANDARDS |
| Creating a database table | DATABASE_SCHEMA, SYSTEM_DESIGN, DECISIONS |
| Adding an API endpoint | API_SPECIFICATION, SYSTEM_DESIGN, CODING_STANDARDS |
| Building an AI agent | AGENT_DESIGN, AGENT_WORKFLOWS, GUARDRAILS |
| Building a LangGraph workflow | AGENT_WORKFLOWS, AGENT_DESIGN, ERROR_HANDLING |
| Modifying memory behavior | MEMORY_ARCHITECTURE, DATABASE_SCHEMA, GUARDRAILS |
| Adding an AI tool | TOOL_REGISTRY, GUARDRAILS, AGENT_DESIGN |
| Changing a prompt | PROMPT_SPECIFICATIONS, EVALUATION, GUARDRAILS |
| Changing an LLM provider | MODEL_ROUTING, TECH_STACK, OBSERVABILITY |
| Adding Gmail integration | INTEGRATION_DESIGN, SYSTEM_DESIGN, GUARDRAILS |
| Adding calendar integration | INTEGRATION_DESIGN, SYSTEM_DESIGN, GUARDRAILS |
| Implementing approval | GUARDRAILS, SYSTEM_DESIGN, DATABASE_SCHEMA |
| Implementing background jobs | SYSTEM_DESIGN, ERROR_HANDLING, TECH_STACK |
| Debugging failures | ERROR_HANDLING, OBSERVABILITY |
| Improving AI quality | EVALUATION, PROMPT_SPECIFICATIONS, MODEL_ROUTING |
| Writing tests | TESTING, ACCEPTANCE_CRITERIA |
| Planning development | IMPLEMENTATION_PLAN, TASKS, DECISIONS |
| Preparing a release | MVP_SCOPE, ACCEPTANCE_CRITERIA, TESTING, CHANGELOG |

# 12. Documentation Maintenance Rules

Documentation must evolve with the implementation.

## 12.1 When Product Behavior Changes

Update the relevant:

- `PRD.md`
- `USER_FLOWS.md`
- `FEATURE_SPECIFICATIONS.md`
- `MVP_SCOPE.md`

Update architecture and acceptance documents if the change affects them.

## 12.2 When Architecture Changes

Update the relevant:

- `ARCHITECTURE.md`
- `SYSTEM_DESIGN.md`
- `DATABASE_SCHEMA.md`
- `API_SPECIFICATION.md`
- `INTEGRATION_DESIGN.md`
- `DECISIONS.md`

## 12.3 When AI Behavior Changes

Update the relevant:

- `AGENT_DESIGN.md`
- `AGENT_WORKFLOWS.md`
- `MEMORY_ARCHITECTURE.md`
- `PROMPT_SPECIFICATIONS.md`
- `GUARDRAILS.md`
- `EVALUATION.md`
- `OBSERVABILITY.md`
- `MODEL_ROUTING.md`
- `TOOL_REGISTRY.md`

## 12.4 When Engineering Standards Change

Update the relevant:

- `TECH_STACK.md`
- `CODING_STANDARDS.md`
- `ERROR_HANDLING.md`
- `TESTING.md`

## 12.5 When Development Plans Change

Update the relevant:

- `IMPLEMENTATION_PLAN.md`
- `TASKS.md`
- `ACCEPTANCE_CRITERIA.md`
- `DECISIONS.md`
- `CHANGELOG.md`

## 12.6 Documentation Quality Requirements

Every document should:

- Have a clear purpose.
- Identify its scope.
- Use consistent terminology.
- Reference related documents.
- Distinguish requirements from proposals.
- Avoid undocumented assumptions.
- Reflect current approved decisions.
- Be updated when implementation changes its subject.
- Avoid duplicating another document's entire responsibility.

# 13. Documentation Governance

## 13.1 Source of Truth

The documentation set provides the intended product and engineering specification.

However, documentation must remain consistent with the actual implementation.

If implementation and documentation disagree:

1. Identify whether the implementation is incorrect or the documentation is outdated.
2. Check the relevant requirements and approved decisions.
3. Resolve the discrepancy.
4. Update the appropriate source documents.
5. Verify the resulting implementation.

Neither code nor documentation should be assumed correct without checking the relevant requirements.

## 13.2 Change Ownership

The contributor making a meaningful change is responsible for identifying affected documents.

Documentation updates should be included in the same development task whenever practical.

## 13.3 Avoiding Documentation Duplication

A document should reference another document when the latter owns the detailed explanation.

For example:

- `DATABASE_SCHEMA.md` defines persistent entities.
- `MEMORY_ARCHITECTURE.md` defines memory behavior.
- `SYSTEM_DESIGN.md` defines how memory components interact.

All three may discuss memory, but each has a different responsibility.

## 13.4 Open Decisions

Unresolved decisions must be recorded in `DECISIONS.md`.

A contributor should not introduce a permanent architectural choice simply because it is convenient for the current implementation.

# 14. Final Documentation Inventory

The following is the planned documentation inventory for ActFlow.

## Root

| Document | Primary Responsibility |
|---|---|
| `AGENTS.md` | Contributor and AI coding agent instructions |

## 01 · Product definition

| Document | Primary Responsibility |
|---|---|
| `PRD.md` | Product vision and requirements |
| `USER_FLOWS.md` | User journeys and interaction sequences |
| `FEATURE_SPECIFICATIONS.md` | Detailed feature behavior |
| `MVP_SCOPE.md` | MVP boundaries and priorities |

## 02 · Architecture

| Document | Primary Responsibility |
|---|---|
| `ARCHITECTURE.md` | High-level system architecture |
| `SYSTEM_DESIGN.md` | Internal components and execution flows |
| `DATABASE_SCHEMA.md` | Data entities, relationships, and persistence |
| `API_SPECIFICATION.md` | Backend API contracts |
| `INTEGRATION_DESIGN.md` | External service integration design |

## 03 · AI engineering

| Document | Primary Responsibility |
|---|---|
| `AGENT_DESIGN.md` | Agent responsibilities and boundaries |
| `AGENT_WORKFLOWS.md` | Multi-step AI workflow execution |
| `MEMORY_ARCHITECTURE.md` | Persistent memory lifecycle |
| `PROMPT_SPECIFICATIONS.md` | Prompt requirements and management |
| `GUARDRAILS.md` | AI security and execution controls |
| `EVALUATION.md` | AI quality and evaluation |
| `OBSERVABILITY.md` | Logging, traces, and monitoring |
| `MODEL_ROUTING.md` | Model selection and fallback strategy |
| `TOOL_REGISTRY.md` | Registered AI tools and permissions |

## 04 · Engineering standards

| Document | Primary Responsibility |
|---|---|
| `TECH_STACK.md` | Preferred and proposed technologies |
| `CODING_STANDARDS.md` | Code organization and engineering conventions |
| `ERROR_HANDLING.md` | Failure handling and recovery |
| `TESTING.md` | Software testing strategy |

## 05 · Development execution

| Document | Primary Responsibility |
|---|---|
| `IMPLEMENTATION_PLAN.md` | Phased development roadmap |
| `TASKS.md` | Actionable implementation backlog |
| `ACCEPTANCE_CRITERIA.md` | Completion and release verification |
| `DECISIONS.md` | Architectural and product decision records |
| `CHANGELOG.md` | Project change history |

## Documentation navigation

| Document | Primary Responsibility |
|---|---|
| `DOCUMENTATION_GUIDE.md` | Explains the purpose, content, authority, and reading order of every document |

**Total: 30 planned documentation files, including this guide.**

# 15. Final Principle

ActFlow documentation is not a collection of unrelated Markdown files.

It is a connected engineering knowledge system.

- Product documentation defines what must be built.
- Architecture documentation defines how the system is structured.
- AI engineering documentation defines how intelligent capabilities operate.
- Engineering standards define how implementation should be performed.
- Development execution documentation defines how work is planned, tracked, and verified.
- `AGENTS.md` defines how contributors should work within these rules.
- `DOCUMENTATION_GUIDE.md` explains how to navigate the entire system.

Every contributor should be able to identify the relevant source of truth before making a meaningful product or engineering change.

**The objective is not simply to document ActFlow. It is to make ActFlow understandable, implementable, maintainable, and evolvable by multiple developers and AI coding agents without losing architectural consistency.**

**End of Documentation Guide**