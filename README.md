# ActFlow

### AI-Powered Executive Assistant for Founders and Business Leaders

ActFlow is an AI-powered executive assistant designed to help founders, executives, and business leaders manage their daily operations through a unified, context-aware workspace.

It brings together business context, persistent memory, daily prioritization, email intelligence, calendar intelligence, meeting preparation, task management, and controlled action execution.

**Target MVP:** Q1 2027  
**Project Status:** In Development

---

# 1. Product Vision

Business leaders operate across disconnected tools:

- Email applications.
- Calendar applications.
- Task managers.
- Meeting notes.
- Documents.
- Business communication platforms.
- AI assistants.

Information becomes fragmented, priorities become difficult to manage, and important commitments can be overlooked.

ActFlow aims to provide a unified operating assistant that understands business context, helps organize daily work, and supports controlled execution.

The goal is to move beyond a conventional chatbot toward an assistant that understands ongoing business operations.

# 2. Core Capabilities

## 2.1 Daily Workspace

A date-bound operational workspace initialized automatically for the user's configured timezone.

It provides:

- Daily Cockpit.
- Daily priorities.
- Tasks and commitments.
- Important email context.
- Meeting information.
- System-initialized conversations.
- User-created conversations about that day's operations.
- Scheduled operational workflows.

### Scheduled Workflows

| Workflow | Schedule |
|---|---|
| Morning Briefing | 8:00 AM |
| Meeting Preparation | 30 minutes before a meeting |
| EOD Review | 5:30 PM |
| Weekly Retrospective | Friday, 5:00 PM |

All schedules must respect the user's configured timezone.

## 2.2 General Assistant

A separate conversational environment for general business discussions.

It supports:

- Business planning.
- Research.
- Strategic discussions.
- Problem-solving.
- General questions.
- Long-running topic-oriented conversations.

General Assistant is user-initiated and does not depend on Daily Workspace initialization.

## 2.3 Persistent Business Memory

ActFlow maintains authorized business context across conversations and sessions.

The memory architecture is organized around four conceptual categories:

1. Founder Profile.
2. Business Knowledge.
3. Recent Operations.
4. Ephemeral Context.

Users should be able to inspect, correct, and control supported memory records.

Memory is shared across authorized conversational environments, while conversation histories remain independent.

## 2.4 Task and Commitment Management

ActFlow distinguishes between:

- **Tasks:** Actionable units of work.
- **Commitments:** Obligations or expected outcomes.

A commitment may contain multiple associated tasks.

Completing one task does not automatically fulfill the commitment.

## 2.5 Email Intelligence

The email system is designed to support:

- Gmail integration.
- Email retrieval.
- Email classification.
- Action item extraction.
- Context-aware drafting.
- Controlled email execution.

Email categories:

- Awaiting Founder Action.
- Awaiting External Action.
- Informational.

Drafting and sending are separate operations.

## 2.6 Calendar and Meeting Intelligence

The calendar system is designed to support:

- Google Calendar integration.
- Calendar event retrieval.
- Meeting preparation.
- Related email retrieval.
- Task and commitment context.
- Meeting briefing generation.
- Follow-up action extraction.

## 2.7 Controlled Action Execution

ActFlow follows a backend-controlled action lifecycle:

1. AI proposes an action.
2. Backend validates the proposal.
3. User reviews the action.
4. User explicitly approves the exact parameters.
5. Backend validates authorization.
6. Backend executes the action.
7. Execution is verified or reconciled.
8. An audit record is maintained.

AI-generated output is never sufficient authorization for consequential external actions.

---

# 3. Product Architecture

ActFlow follows a modular-monolith approach for its MVP.

<escape>
Frontend
  |
  v
Backend API
  |
  +------------------+-------------------+
  |                  |                   |
  v                  v                   v
Daily Workspace   General Assistant   Core Business Domains
  |                  |                   |
  +------------------+-------------------+
                     |
                     v
              AI Orchestration
                 (LangGraph)
                     |
          +----------+----------+
          |          |          |
          v          v          v
        Memory      Tools    Model Routing
          |          |          |
          v          v          v
      PostgreSQL  Backend    LLM Providers
      + pgvector  Services
          |
          v
       Redis
  Cache and Coordination

External Integrations:
  Gmail | Google Calendar
</escape>

This is a conceptual architecture, not a final deployment diagram. Refer to the architecture documentation for detailed boundaries and decisions.

## 3.1 Preferred Technology Direction

| Layer | Preferred Technology |
|---|---|
| Frontend | React + TypeScript |
| Backend | Python + FastAPI |
| AI orchestration | LangGraph |
| Primary database | PostgreSQL |
| Vector retrieval | pgvector |
| Cache and coordination | Redis |
| Database access | SQLAlchemy |
| Validation | Pydantic |
| Database migrations | Alembic |
| LLM gateway | LiteLLM — under evaluation |
| LLM observability | Langfuse |
| AI evaluation | DeepEval |
| Distributed tracing | OpenTelemetry — under evaluation |

Some technology selections remain proposals. Consult `docs/04 · Engineering standards/TECH_STACK.md` and `docs/05 · Development execution/DECISIONS.md` before introducing dependencies.

# 4. Repository Structure

The repository is expected to follow a modular structure.

<escape>
ActFlow/
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── features/
│   │   ├── pages/
│   │   ├── hooks/
│   │   ├── services/
│   │   ├── types/
│   │   └── ...
│   └── ...
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── domains/
│   │   ├── ai/
│   │   ├── integrations/
│   │   ├── jobs/
│   │   ├── infrastructure/
│   │   └── ...
│   ├── tests/
│   └── ...
│
├── docs/
│   ├── 01 · Product definition/
│   ├── 02 · Architecture/
│   ├── 03 · AI engineering/
│   ├── 04 · Engineering standards/
│   └── 05 · Development execution/
│
├── AGENTS.md
├── README.md
└── ...
</escape>

This is the intended organizational direction. Actual directories and module names must be verified against the current repository before implementation.

## 4.1 Local development

ActFlow uses one Python virtual environment at the repository root and a separate Node.js
dependency tree for the frontend.

```powershell
# Backend dependencies and checks
uv sync --all-packages --all-groups
uv run --directory backend python -m app.main

# Frontend dependencies and development server
cd frontend
npm install
npm run dev
```

The backend health endpoint is available at `http://localhost:8000/api/v1/health`.
Local configuration templates are `backend/.env.example` and `frontend/.env.example`.

## 4.2 Current Implemented Slices

Existing authentication, organization/workspace/member management, LLM gateway and conversation foundations are preserved.

- `/memory`: reviewed persistence, private/workspace/organization sharing, provenance/version inspection, correction, supersession, exclusion/restoration and hard deletion. Shared lexical context supports conversations; private facts never enter shared replies. Semantic/vector retrieval and automatic capture remain unfinished.
- `/work`: manual tasks/commitments, independent lifecycle, responsibility/due/priority controls, explicit same-workspace links and archival. Own-message actions open review forms; uncertain statements do not become inferred obligations automatically.

These are not claims that Gmail, Calendar, external tools/approvals, durable jobs, semantic evaluations or production deployment are finished. Current evidence and remaining scope are in `docs/Development_execution/TASKS.md` and `ACCEPTANCE_CRITERIA.md`.

## 4.3 Safe Verification

```powershell
uv run --directory backend pytest tests -q
uv run --directory backend mypy app
npm --prefix frontend run test
npm --prefix frontend run lint
npm --prefix frontend run build
```

No-DB cases run without a database URL; integration requires explicit, verified local `ACTFLOW_TEST_DATABASE_URL`. Every case owns a separate schema and never resets public/shared data. A name containing `test` is insufficient evidence. See `docs/Engineering_standards/TESTING.md` and `frontend/e2e/README.md` for controlled verification; live model/OAuth/provider checks remain separate.

# 5. Documentation Guide

The `docs/` directory is the main reference for understanding and implementing ActFlow.

## 5.1 Product Definition

`docs/01 · Product definition/`

| Document | Purpose |
|---|---|
| PRD.md | Product requirements and vision |
| USER_FLOWS.md | User journeys and workflows |
| FEATURE_SPECIFICATIONS.md | Detailed feature behavior |
| MVP_SCOPE.md | MVP inclusion and exclusion |

## 5.2 Architecture

`docs/02 · Architecture/`

| Document | Purpose |
|---|---|
| ARCHITECTURE.md | Overall system architecture |
| SYSTEM_DESIGN.md | Component interactions and system behavior |
| DATABASE_SCHEMA.md | Data entities and relationships |
| API_SPECIFICATION.md | API contracts |
| INTEGRATION_DESIGN.md | External integrations |

## 5.3 AI Engineering

`docs/03 · AI engineering/`

| Document | Purpose |
|---|---|
| AGENT_DESIGN.md | Agent responsibilities |
| AGENT_WORKFLOWS.md | Workflow execution design |
| MEMORY_ARCHITECTURE.md | Persistent memory |
| PROMPT_SPECIFICATIONS.md | Prompt requirements |
| GUARDRAILS.md | AI safety and execution restrictions |
| EVALUATION.md | AI evaluation strategy |
| OBSERVABILITY.md | Tracing and monitoring |
| MODEL_ROUTING.md | Model selection and routing |
| TOOL_REGISTRY.md | Registered agent capabilities |

## 5.4 Engineering Standards

`docs/04 · Engineering standards/`

| Document | Purpose |
|---|---|
| TECH_STACK.md | Technology direction |
| CODING_STANDARDS.md | Coding conventions |
| ERROR_HANDLING.md | Error handling |
| TESTING.md | Testing strategy |

## 5.5 Development Execution

`docs/05 · Development execution/`

| Document | Purpose |
|---|---|
| IMPLEMENTATION_PLAN.md | Implementation phases |
| TASKS.md | Development task backlog |
| ACCEPTANCE_CRITERIA.md | Feature and release verification |
| DECISIONS.md | Architecture and product decisions |
| CHANGELOG.md | Project change history |

---

# 6. Development Setup

This section describes the expected setup process. Exact dependency versions, commands, environment variables, and scripts must be taken from the actual project configuration rather than assumed.

## 6.1 Prerequisites

Expected development requirements:

- Python environment compatible with the backend configuration.
- Node.js compatible with the frontend configuration.
- PostgreSQL.
- pgvector extension.
- Redis where required by selected workflows.
- Git.
- Access to an approved LLM provider.
- Gmail and Google Calendar developer credentials when working on integrations.

## 6.2 Clone the Repository

Obtain the repository and inspect its current structure.

Before installation, check:

- Backend dependency configuration.
- Frontend package configuration.
- Environment variable examples.
- Database migration setup.
- Existing development scripts.

## 6.3 Configure Environment Variables

Create local environment configuration using the project's environment template.

Expected configuration categories may include:

**Application**
- Application environment.
- Backend configuration.
- Frontend API base URL.
- Allowed origins.

**Database**
- PostgreSQL connection configuration.

**Cache**
- Redis connection configuration.

**AI**
- LLM provider credentials.
- Model configuration.
- Gateway configuration if selected.

**Observability**
- Langfuse configuration.
- Error monitoring configuration if selected.
- Tracing configuration if selected.

**Integrations**
- Google OAuth client configuration.
- Gmail permissions.
- Calendar permissions.

Never commit actual secrets or production credentials.

## 6.4 Database Setup

Before running the application:

- Create the development database.
- Ensure required PostgreSQL extensions are available.
- Configure the database connection.
- Apply the project's migrations.
- Verify database connectivity.

Do not manually alter the database schema outside the approved migration process.

## 6.5 Backend Setup

Follow the backend dependency and execution instructions defined by the actual repository configuration.

Verify:

- Dependencies install successfully.
- Environment configuration loads.
- Database connectivity works.
- Required application health checks pass.
- Tests can execute.

## 6.6 Frontend Setup

Follow the frontend package configuration.

Verify:

- Dependencies install.
- Environment configuration is valid.
- The frontend can connect to the backend.
- Core application routes load.
- Type checking and linting pass where configured.

## 6.7 Local Verification

Before beginning feature development, verify:

- Backend starts successfully.
- Frontend starts successfully.
- Database connectivity works.
- Required migrations are applied.
- Authentication configuration is available.
- Health checks work.
- Existing tests pass.

# 7. Development Workflow

All contributors and AI coding agents should follow the same development process.

1. Read `AGENTS.md`.
2. Understand the relevant product requirement.
3. Locate the corresponding task in `TASKS.md`.
4. Review its acceptance criteria.
5. Inspect related architecture decisions.
6. Examine existing implementation.
7. Plan the smallest correct change.
8. Implement the feature.
9. Add or update tests.
10. Verify the implementation.
11. Update affected documentation.
12. Record meaningful changes in `CHANGELOG.md`.

Do not implement undocumented behavior simply because it seems convenient.

# 8. Important Engineering Rules

## Architecture

- Prefer modular monolith architecture for MVP.
- Keep domain boundaries explicit.
- Avoid unnecessary microservices.
- Preserve clear ownership of business operations.

## Data

- PostgreSQL is the preferred authoritative storage.
- Redis is temporary infrastructure.
- Maintain transactional consistency.
- Use controlled migrations.

## AI

- Validate LLM outputs.
- Use registered tools.
- Enforce backend authorization.
- Preserve workflow observability.
- Evaluate critical AI behavior.

## Memory

- Separate memory from conversation history.
- Preserve user control.
- Respect authorization.
- Handle correction, supersession, and deletion explicitly.

## External Actions

- Agents propose.
- Backend validates.
- Users explicitly approve consequential actions.
- Backend executes.
- Outcomes are verified or reconciled.
- Audit records are maintained.

## Security

- Protect credentials.
- Validate ownership and permissions.
- Treat external content as untrusted.
- Never use model output as authorization.

# 9. MVP Development Priorities

The planned development sequence is:

1. Project foundation.
2. Authentication and workspace foundation.
3. Core business domain.
4. Daily Workspace and General Assistant.
5. Persistent memory.
6. Daily Cockpit and scheduled workflows.
7. Email intelligence.
8. Calendar and meeting intelligence.
9. AI orchestration and controlled actions.
10. Reliability, security, and observability.
11. MVP validation and release.

Refer to `IMPLEMENTATION_PLAN.md` and `TASKS.md` for the detailed sequence and dependencies.

# 10. Testing and Quality

All significant changes must be verified.

Expected testing levels include:

- Unit testing.
- Integration testing.
- API testing.
- Contract testing.
- End-to-end testing.
- Security testing.
- AI evaluation.
- Regression testing.

Critical workflows must be tested for both successful execution and failure scenarios.

Refer to:

- `TESTING.md`
- `ACCEPTANCE_CRITERIA.md`
- `GUARDRAILS.md`

# 11. Security and Privacy

ActFlow handles business context, communications, and potentially sensitive operational information.

Contributors must:

- Follow least-privilege principles.
- Enforce workspace isolation.
- Protect OAuth credentials.
- Avoid logging sensitive information.
- Validate all external inputs.
- Prevent prompt injection from overriding system rules.
- Require explicit approval for consequential external actions.
- Preserve appropriate audit records.

Security requirements are mandatory, not optional implementation enhancements.

# 12. Current Development Status

ActFlow is in the planning and development preparation stage.

The documentation establishes the intended product behavior, architectural direction, engineering standards, and implementation sequence.

The presence of a documented feature does not mean that the feature has already been implemented.

Actual implementation status must be tracked through `TASKS.md`, verified against `ACCEPTANCE_CRITERIA.md`, and recorded in `CHANGELOG.md` when meaningful changes are completed.

# 13. Contribution Guidelines

Before submitting a contribution:

- Follow `AGENTS.md`.
- Follow `CODING_STANDARDS.md`.
- Keep changes focused.
- Add appropriate tests.
- Preserve domain boundaries.
- Update relevant documentation.
- Identify breaking changes.
- Report known limitations.
- Never claim unverified test results.

Contributions that bypass authorization, data integrity, or controlled action execution requirements must not be accepted.

# 14. Project Documentation Maintenance

When product or technical behavior changes:

- Update the relevant specification.
- Review affected acceptance criteria.
- Record significant architectural decisions.
- Update implementation tasks.
- Add meaningful changelog entries.

Documentation should reflect the actual system rather than an outdated implementation plan.

# 15. License and Project Information

**Project:** ActFlow  
**Category:** AI Executive Assistant / AI Business Operations Workspace  
**Target Users:** Founders, Executives, and Business Leaders  
**Target MVP:** Q1 2027

Add the project's selected license, repository URL, contact information, and deployment links here when those details are finalized.

---

# 16. Final Note

ActFlow is being built around a central principle:

**AI should understand business context and help execute work, but the application must remain in control of data, permissions, and consequential actions.**

Every implementation decision should reinforce that principle.

For new contributors and AI coding agents, start with `AGENTS.md`, understand the relevant documentation, and follow the implementation sequence before changing the system.
