# TASKS.md

# ActFlow — Development Task Breakdown

**Document Type:** Engineering Task Registry  
**Version:** 1.0  
**Status:** Proposed Development Backlog  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

This document converts the implementation roadmap into an organized, actionable development backlog.

It defines:

- Development epics.
- Implementation tasks.
- Task identifiers.
- Dependencies.
- Priorities.
- Expected outcomes.
- Completion requirements.
- Cross-phase relationships.

The purpose is to provide a single place to track the engineering work required to build ActFlow.

This document complements `IMPLEMENTATION_PLAN.md`.

**Important distinction:**

- `IMPLEMENTATION_PLAN.md` defines what should be built and in what sequence.
- `TASKS.md` defines the work items required to implement it.
- `ACCEPTANCE_CRITERIA.md` defines how completed work is evaluated.
- `DECISIONS.md` records important technical and product decisions.

This backlog is a planning baseline. Individual tasks may be split into smaller engineering tickets when implementation begins.

# 2. Task Management Conventions

## 2.1 Task ID Convention

Every task must have a stable identifier.

Format:

`ACT-{PHASE}-{EPIC}-{NUMBER}`

Examples:

- `ACT-00-01-001`
- `ACT-02-03-004`
- `ACT-09-02-002`

Identifiers should not change when task descriptions are updated.

## 2.2 Priority Levels

| Priority | Meaning |
|---|---|
| P0 — Critical | Required for secure and functional MVP operation |
| P1 — High | Essential for the primary product experience |
| P2 — Medium | Important but can follow core functionality |
| P3 — Low | Optional enhancement or deferred capability |

## 2.3 Task Status

| Status | Meaning |
|---|---|
| Not Started | Work has not begun |
| In Progress | Work is underway |
| Blocked | Work cannot proceed due to a dependency |
| In Review | Implementation is awaiting review |
| Testing | Implementation is undergoing validation |
| Completed | Definition of done has been satisfied |
| Deferred | Intentionally moved outside the current milestone |

## 2.4 Task Completion Rules

A task should be marked completed only when:

1. Its implementation is complete.
2. Relevant business rules are enforced.
3. Required tests pass.
4. Security requirements are satisfied.
5. Error handling is implemented.
6. Relevant documentation is updated.
7. Acceptance requirements are satisfied.

A task is not complete simply because its code has been written.

## 2.5 Dependency Convention

Dependencies identify tasks that must be completed or sufficiently established before another task can proceed.

Some tasks may begin in parallel after their interfaces and ownership boundaries have been agreed.

# 3. Phase 0 — Project Foundation

**Objective:** Establish the development environment and engineering infrastructure.

## Epic 00.1 — Repository and Project Structure

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-00-01-001 | Establish repository structure | P0 | None |
| ACT-00-01-002 | Configure backend project structure | P0 | 001 |
| ACT-00-01-003 | Configure frontend project structure | P0 | 001 |
| ACT-00-01-004 | Organize project documentation | P1 | 001 |
| ACT-00-01-005 | Establish environment configuration conventions | P0 | 002 |
| ACT-00-01-006 | Establish dependency management | P0 | 002, 003 |
| ACT-00-01-007 | Establish Git branching and pull request conventions | P1 | 001 |

## Epic 00.2 — Backend Foundation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-00-02-001 | Initialize FastAPI application | P0 | 002 |
| ACT-00-02-002 | Implement application configuration management | P0 | 005 |
| ACT-00-02-003 | Establish application startup and shutdown lifecycle | P0 | 001 |
| ACT-00-02-004 | Establish centralized exception handling | P0 | 001 |
| ACT-00-02-005 | Establish request validation conventions | P0 | 001 |
| ACT-00-02-006 | Establish structured logging | P1 | 001 |
| ACT-00-02-007 | Implement health-check endpoints | P0 | 001 |
| ACT-00-02-008 | Establish database connection management | P0 | 001 |

## Epic 00.3 — Frontend Foundation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-00-03-001 | Initialize React and TypeScript application | P0 | 003 |
| ACT-00-03-002 | Configure frontend routing | P0 | 001 |
| ACT-00-03-003 | Establish application layout | P1 | 001 |
| ACT-00-03-004 | Establish reusable component conventions | P1 | 001 |
| ACT-00-03-005 | Establish API communication layer | P0 | 001 |
| ACT-00-03-006 | Establish global loading and error states | P1 | 004, 005 |

## Epic 00.4 — Infrastructure and Quality Foundation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-00-04-001 | Configure PostgreSQL development environment | P0 | 008 |
| ACT-00-04-002 | Verify pgvector availability | P0 | 001 |
| ACT-00-04-003 | Configure Redis development environment | P1 | 001 |
| ACT-00-04-004 | Establish database migration tooling | P0 | 001, 008 |
| ACT-00-04-005 | Configure backend test infrastructure | P0 | 002 |
| ACT-00-04-006 | Configure frontend test infrastructure | P1 | 003 |
| ACT-00-04-007 | Configure formatting and static analysis | P1 | 002, 003 |
| ACT-00-04-008 | Configure type checking | P1 | 002, 003 |
| ACT-00-04-009 | Establish initial CI pipeline | P0 | 005, 006 |
| ACT-00-04-010 | Establish initial observability instrumentation | P1 | 006 |

**Phase exit:** Backend, frontend, database, and development quality infrastructure are operational.

# 4. Phase 1 — Identity and Workspace Foundation

**Objective:** Establish secure identity and workspace boundaries.

## Epic 01.1 — Authentication

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-01-01-001 | Finalize authentication provider decision | P0 | Phase 0 |
| ACT-01-01-002 | Integrate authentication provider | P0 | 001 |
| ACT-01-01-003 | Implement user identity resolution | P0 | 002 |
| ACT-01-01-004 | Implement authenticated request context | P0 | 003 |
| ACT-01-01-005 | Implement session or token validation | P0 | 002 |
| ACT-01-01-006 | Implement basic user profile retrieval | P1 | 003 |

## Epic 01.2 — Workspace Management

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-01-02-001 | Implement workspace persistence | P0 | Phase 0 |
| ACT-01-02-002 | Implement workspace ownership | P0 | 001 |
| ACT-01-02-003 | Implement user-workspace relationship | P0 | 001, 002 |
| ACT-01-02-004 | Implement workspace retrieval | P0 | 003 |
| ACT-01-02-005 | Implement workspace-scoped authorization | P0 | 003 |
| ACT-01-02-006 | Implement workspace access validation | P0 | 005 |

## Epic 01.3 — Security Foundation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-01-03-001 | Establish secrets management | P0 | Phase 0 |
| ACT-01-03-002 | Implement centralized authorization dependencies | P0 | 005 |
| ACT-01-03-003 | Establish sensitive-data redaction | P0 | 001 |
| ACT-01-03-004 | Test cross-workspace access restrictions | P0 | 006 |
| ACT-01-03-005 | Test authentication failure scenarios | P0 | 002, 005 |

**Phase exit:** Users can authenticate, access authorized workspaces, and cannot access unrelated workspace data.

# 5. Phase 2 — Core Domain Foundation

**Objective:** Implement the foundational business entities and their domain rules.

## Epic 02.1 — Core Domain Models

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-02-01-001 | Finalize domain model mapping against database specification | P0 | Phase 1 |
| ACT-02-01-002 | Implement core persistence models | P0 | 001 |
| ACT-02-01-003 | Implement database relationships and constraints | P0 | 002 |
| ACT-02-01-004 | Implement repository conventions | P0 | 002 |
| ACT-02-01-005 | Implement initial domain service structure | P0 | 001 |
| ACT-02-01-006 | Create and validate database migrations | P0 | 003 |

## Epic 02.2 — Task Management

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-02-02-001 | Implement task creation | P0 | Epic 02.1 |
| ACT-02-02-002 | Implement task retrieval | P0 | 001 |
| ACT-02-02-003 | Implement task updates | P0 | 001 |
| ACT-02-02-004 | Implement task status transitions | P0 | 001 |
| ACT-02-02-005 | Implement task priority and due-date management | P1 | 001 |
| ACT-02-02-006 | Implement task API endpoints | P0 | 001–005 |
| ACT-02-02-007 | Implement task management frontend | P1 | 006 |
| ACT-02-02-008 | Test task domain rules | P0 | 001–007 |

## Epic 02.3 — Commitment Management

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-02-03-001 | Implement commitment persistence | P0 | Epic 02.1 |
| ACT-02-03-002 | Implement commitment creation and retrieval | P0 | 001 |
| ACT-02-03-003 | Implement commitment updates | P0 | 001 |
| ACT-02-03-004 | Implement commitment status management | P0 | 001 |
| ACT-02-03-005 | Implement task-commitment relationships | P0 | Epic 02.2 |
| ACT-02-03-006 | Enforce independent task and commitment lifecycle | P0 | 004, 005 |
| ACT-02-03-007 | Implement commitment API and frontend | P1 | 002–006 |
| ACT-02-03-008 | Test commitment business rules | P0 | 001–007 |

## Epic 02.4 — Conversation Persistence

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-02-04-001 | Implement conversation persistence | P0 | Epic 02.1 |
| ACT-02-04-002 | Implement message persistence | P0 | 001 |
| ACT-02-04-003 | Implement conversation ownership | P0 | 001 |
| ACT-02-04-004 | Implement conversation retrieval | P0 | 001, 002 |
| ACT-02-04-005 | Implement conversation history APIs | P0 | 004 |
| ACT-02-04-006 | Implement message history frontend | P1 | 005 |

## Epic 02.5 — Business Context Foundation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-02-05-001 | Implement business profile persistence | P1 | Epic 02.1 |
| ACT-02-05-002 | Implement business profile management APIs | P1 | 001 |
| ACT-02-05-003 | Implement business profile frontend | P1 | 002 |
| ACT-02-05-004 | Validate workspace ownership of business context | P0 | 001 |

**Phase exit:** Core business records and domain operations work independently of AI workflows.

# 6. Phase 3 — Conversation Environments

**Objective:** Implement two separate conversational environments.

## Epic 03.1 — Daily Workspace Lifecycle

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-03-01-001 | Implement user timezone configuration and retrieval | P0 | Phase 1 |
| ACT-03-01-002 | Implement operational date resolution | P0 | 001 |
| ACT-03-01-003 | Implement Daily Workspace persistence | P0 | Phase 2 |
| ACT-03-01-004 | Implement daily workspace initialization service | P0 | 002, 003 |
| ACT-03-01-005 | Implement idempotent daily initialization | P0 | 004 |
| ACT-03-01-006 | Implement daily workspace retrieval API | P0 | 005 |
| ACT-03-01-007 | Implement Daily Workspace frontend | P1 | 006 |

## Epic 03.2 — Daily Conversations

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-03-02-001 | Implement daily conversation association | P0 | Epic 03.1 |
| ACT-03-02-002 | Implement user-created daily conversations | P0 | 001 |
| ACT-03-02-003 | Implement system-initialized conversation support | P1 | 001 |
| ACT-03-02-004 | Implement daily conversation retrieval | P0 | 001 |
| ACT-03-02-005 | Implement conversation context association | P0 | 001–004 |

## Epic 03.3 — General Assistant

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-03-03-001 | Implement General Assistant conversation type | P0 | Phase 2 |
| ACT-03-03-002 | Implement independent conversation creation | P0 | 001 |
| ACT-03-03-003 | Implement independent conversation history | P0 | 002 |
| ACT-03-03-004 | Implement General Assistant frontend | P1 | 003 |
| ACT-03-03-005 | Prevent automatic daily initialization | P0 | 001–004 |

## Epic 03.4 — Environment Isolation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-03-04-001 | Enforce conversation environment boundaries | P0 | Epic 03.2, 03.3 |
| ACT-03-04-002 | Enforce independent lifecycle rules | P0 | 001 |
| ACT-03-04-003 | Establish shared authorized context interface | P1 | 001 |
| ACT-03-04-004 | Test cross-environment isolation | P0 | 001–003 |

**Phase exit:** Daily Workspace and General Assistant are functional, independent, and capable of accessing authorized shared context.

# 7. Phase 4 — Memory System

**Objective:** Implement persistent and controllable memory.

## Epic 04.1 — Memory Persistence

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-04-01-001 | Map memory implementation to memory architecture | P0 | Phase 2 |
| ACT-04-01-002 | Implement memory persistence models | P0 | 001 |
| ACT-04-01-003 | Implement memory creation service | P0 | 002 |
| ACT-04-01-004 | Implement memory update service | P0 | 003 |
| ACT-04-01-005 | Implement memory deletion and exclusion behavior | P0 | 002 |
| ACT-04-01-006 | Implement memory provenance | P1 | 002 |
| ACT-04-01-007 | Implement memory supersession | P1 | 004, 006 |

## Epic 04.2 — Memory Retrieval

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-04-02-001 | Establish embedding generation interface | P0 | Epic 04.1 |
| ACT-04-02-002 | Implement vector persistence | P0 | 001 |
| ACT-04-02-003 | Implement semantic retrieval | P0 | 002 |
| ACT-04-02-004 | Implement metadata filtering | P0 | 003 |
| ACT-04-02-005 | Implement relevance-aware retrieval | P0 | 003, 004 |
| ACT-04-02-006 | Implement authorized memory retrieval | P0 | 004, Phase 1 |
| ACT-04-02-007 | Implement retrieval fallback behavior where supported | P2 | 003 |

## Epic 04.3 — Memory Context Assembly

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-04-03-001 | Implement Founder Profile retrieval | P1 | Epic 04.2 |
| ACT-04-03-002 | Implement Business Knowledge retrieval | P1 | Epic 04.2 |
| ACT-04-03-003 | Implement Recent Operations retrieval | P1 | Epic 04.2 |
| ACT-04-03-004 | Implement Ephemeral Context handling | P1 | Epic 04.2 |
| ACT-04-03-005 | Implement memory context assembly service | P0 | 001–004 |
| ACT-04-03-006 | Integrate memory access with Daily Workspace | P0 | Phase 3 |
| ACT-04-03-007 | Integrate memory access with General Assistant | P0 | Phase 3 |

## Epic 04.4 — Memory User Controls

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-04-04-001 | Implement memory inspection API | P1 | Epic 04.1 |
| ACT-04-04-002 | Implement memory correction API | P1 | Epic 04.1 |
| ACT-04-04-003 | Implement memory deletion API | P0 | Epic 04.1 |
| ACT-04-04-004 | Implement memory management interface | P1 | 001–003 |
| ACT-04-04-005 | Implement memory provenance display | P2 | Epic 04.1 |

## Epic 04.5 — Memory Evaluation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-04-05-001 | Prepare memory evaluation dataset | P1 | Epic 04.2 |
| ACT-04-05-002 | Evaluate retrieval relevance | P1 | 001 |
| ACT-04-05-003 | Test cross-session memory persistence | P0 | Epic 04.3 |
| ACT-04-05-004 | Test memory conflict resolution | P1 | Epic 04.1 |
| ACT-04-05-005 | Test memory authorization boundaries | P0 | Epic 04.2 |

**Phase exit:** Memory persists across sessions, retrieves relevant information, respects access boundaries, and supports user control.

# 8. Phase 5 — Daily Operational Intelligence

**Objective:** Build the Daily Cockpit and automated daily workflows.

## Epic 05.1 — Daily Cockpit

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-05-01-001 | Define Daily Cockpit data requirements | P0 | Phase 3 |
| ACT-05-01-002 | Implement daily overview aggregation | P0 | 001 |
| ACT-05-01-003 | Integrate task information | P0 | Phase 2 |
| ACT-05-01-004 | Integrate commitment information | P0 | Phase 2 |
| ACT-05-01-005 | Integrate daily conversation information | P1 | Phase 3 |
| ACT-05-01-006 | Implement Daily Cockpit API | P0 | 002–005 |
| ACT-05-01-007 | Implement Daily Cockpit frontend | P0 | 006 |

## Epic 05.2 — Background Job Foundation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-05-02-001 | Finalize background processing technology decision | P0 | Phase 0 |
| ACT-05-02-002 | Implement background job persistence | P0 | Phase 2 |
| ACT-05-02-003 | Implement worker execution foundation | P0 | 001, 002 |
| ACT-05-02-004 | Implement scheduler integration | P0 | 001 |
| ACT-05-02-005 | Implement job status tracking | P0 | 002, 003 |
| ACT-05-02-006 | Implement job idempotency | P0 | 002, 003 |
| ACT-05-02-007 | Implement bounded retry behavior | P0 | 003 |
| ACT-05-02-008 | Implement failed-job recovery process | P1 | 005, 007 |

## Epic 05.3 — Morning Briefing

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-05-03-001 | Implement Morning Briefing workflow definition | P0 | Epic 05.2 |
| ACT-05-03-002 | Retrieve daily tasks and commitments | P0 | Phase 2 |
| ACT-05-03-003 | Retrieve relevant memory | P0 | Phase 4 |
| ACT-05-03-004 | Establish email and calendar context interfaces | P1 | Phase 6, 7 |
| ACT-05-03-005 | Generate briefing output | P0 | 001–004 |
| ACT-05-03-006 | Persist briefing | P0 | 005 |
| ACT-05-03-007 | Schedule 8:00 AM execution | P0 | Epic 05.2 |
| ACT-05-03-008 | Integrate briefing into Daily Workspace | P0 | 006 |

## Epic 05.4 — EOD Review

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-05-04-001 | Define EOD Review workflow | P1 | Epic 05.2 |
| ACT-05-04-002 | Retrieve daily activity | P1 | Phase 2 |
| ACT-05-04-003 | Generate daily review | P1 | 001, 002 |
| ACT-05-04-004 | Persist review | P1 | 003 |
| ACT-05-04-005 | Schedule 5:30 PM execution | P1 | Epic 05.2 |

## Epic 05.5 — Weekly Retrospective

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-05-05-001 | Define weekly retrospective workflow | P2 | Epic 05.2 |
| ACT-05-05-002 | Retrieve weekly operational context | P2 | Phase 2 |
| ACT-05-05-003 | Generate retrospective | P2 | 001, 002 |
| ACT-05-05-004 | Persist retrospective | P2 | 003 |
| ACT-05-05-005 | Schedule Friday 5:00 PM execution | P2 | Epic 05.2 |

**Phase exit:** Daily Cockpit and scheduled operational workflows function with timezone-aware scheduling and duplicate prevention.

# 9. Phase 6 — Email Intelligence

**Objective:** Implement Gmail integration and email intelligence.

## Epic 06.1 — Gmail Integration

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-06-01-001 | Finalize Gmail OAuth and permission requirements | P0 | Phase 1 |
| ACT-06-01-002 | Implement Gmail OAuth connection | P0 | 001 |
| ACT-06-01-003 | Implement credential storage and refresh handling | P0 | 002 |
| ACT-06-01-004 | Implement Gmail connection health | P1 | 002 |
| ACT-06-01-005 | Implement email retrieval | P0 | 002, 003 |
| ACT-06-01-006 | Normalize email provider responses | P0 | 005 |
| ACT-06-01-007 | Implement integration failure handling | P0 | 005 |
| ACT-06-01-008 | Implement integration connection interface | P1 | 002–007 |

## Epic 06.2 — Email Intelligence

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-06-02-001 | Implement email context retrieval | P0 | Epic 06.1 |
| ACT-06-02-002 | Implement email classification | P0 | 001 |
| ACT-06-02-003 | Implement action-item extraction | P0 | 001 |
| ACT-06-02-004 | Implement follow-up identification | P1 | 001 |
| ACT-06-02-005 | Integrate business memory into email analysis | P1 | Phase 4 |
| ACT-06-02-006 | Implement email summary generation | P1 | 001, 005 |
| ACT-06-02-007 | Connect email actions with tasks and commitments | P1 | Phase 2 |
| ACT-06-02-008 | Implement email intelligence interface | P1 | 002–007 |

## Epic 06.3 — Email Drafting

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-06-03-001 | Define email draft data structure | P0 | Epic 06.1 |
| ACT-06-03-002 | Implement draft generation workflow | P0 | Epic 06.2 |
| ACT-06-03-003 | Implement draft validation | P0 | 002 |
| ACT-06-03-004 | Implement draft persistence where required | P1 | 001 |
| ACT-06-03-005 | Implement draft editing interface | P0 | 002 |
| ACT-06-03-006 | Enforce separation between drafting and sending | P0 | 001–005 |

**Phase exit:** ActFlow can retrieve and analyze email, identify actionable information, and create user-reviewable drafts.

# 10. Phase 7 — Calendar and Meeting Intelligence

**Objective:** Implement Google Calendar integration and meeting preparation.

## Epic 07.1 — Calendar Integration

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-07-01-001 | Finalize Google Calendar OAuth requirements | P0 | Phase 1 |
| ACT-07-01-002 | Implement calendar OAuth connection | P0 | 001 |
| ACT-07-01-003 | Implement credential storage and refresh | P0 | 002 |
| ACT-07-01-004 | Implement calendar event retrieval | P0 | 002, 003 |
| ACT-07-01-005 | Normalize calendar event data | P0 | 004 |
| ACT-07-01-006 | Implement timezone-aware event handling | P0 | 005 |
| ACT-07-01-007 | Implement integration health | P1 | 002 |
| ACT-07-01-008 | Implement calendar integration interface | P1 | 004–007 |

## Epic 07.2 — Meeting Context

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-07-02-001 | Implement meeting context retrieval | P0 | Epic 07.1 |
| ACT-07-02-002 | Retrieve related email context | P1 | Phase 6 |
| ACT-07-02-003 | Retrieve related tasks and commitments | P0 | Phase 2 |
| ACT-07-02-004 | Retrieve relevant memory | P0 | Phase 4 |
| ACT-07-02-005 | Assemble meeting context | P0 | 001–004 |
| ACT-07-02-006 | Validate meeting context authorization | P0 | 005 |

## Epic 07.3 — Meeting Preparation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-07-03-001 | Implement meeting preparation workflow | P0 | Epic 07.2 |
| ACT-07-03-002 | Generate meeting briefing | P0 | 001 |
| ACT-07-03-003 | Implement briefing persistence | P0 | 002 |
| ACT-07-03-004 | Implement 30-minute-before trigger | P0 | Phase 5 |
| ACT-07-03-005 | Integrate briefing into Daily Workspace | P0 | 003 |
| ACT-07-03-006 | Implement missing-context handling | P0 | 001–005 |

## Epic 07.4 — Meeting Follow-Up

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-07-04-001 | Implement meeting outcome capture | P1 | Epic 07.3 |
| ACT-07-04-002 | Identify potential commitments | P1 | 001 |
| ACT-07-04-003 | Identify potential action items | P1 | 001 |
| ACT-07-04-004 | Connect approved action items with tasks | P1 | 002, 003 |
| ACT-07-04-005 | Validate generated follow-up information | P0 | 002–004 |

**Phase exit:** Calendar information and meeting context are available, and preparation runs at the intended time.

# 11. Phase 8 — AI Orchestration

**Objective:** Integrate the AI architecture into complete product workflows.

## Epic 08.1 — LangGraph Foundation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-08-01-001 | Establish LangGraph workflow conventions | P0 | Phase 2 |
| ACT-08-01-002 | Define shared workflow state conventions | P0 | 001 |
| ACT-08-01-003 | Implement workflow execution service | P0 | 001, 002 |
| ACT-08-01-004 | Implement checkpointing | P1 | 003 |
| ACT-08-01-005 | Implement interruption and resume behavior | P1 | 004 |
| ACT-08-01-006 | Implement bounded execution controls | P0 | 003 |
| ACT-08-01-007 | Implement workflow error propagation | P0 | 003 |

## Epic 08.2 — Model Access and Routing

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-08-02-001 | Finalize model provider abstraction | P0 | Phase 0 |
| ACT-08-02-002 | Implement model access layer | P0 | 001 |
| ACT-08-02-003 | Implement task-specific model routing | P1 | 002 |
| ACT-08-02-004 | Implement provider failure handling | P0 | 002 |
| ACT-08-02-005 | Implement validated fallback behavior | P1 | 003, 004 |
| ACT-08-02-006 | Track model latency and usage | P1 | 002 |

## Epic 08.3 — Context Assembly

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-08-03-001 | Implement conversation context assembly | P0 | Phase 3 |
| ACT-08-03-002 | Integrate relevant memory | P0 | Phase 4 |
| ACT-08-03-003 | Integrate daily operational context | P0 | Phase 5 |
| ACT-08-03-004 | Integrate email context | P1 | Phase 6 |
| ACT-08-03-005 | Integrate meeting context | P1 | Phase 7 |
| ACT-08-03-006 | Implement context relevance and filtering | P0 | 001–005 |

## Epic 08.4 — Tool Registry and Execution

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-08-04-001 | Implement centralized tool registry | P0 | `TOOL_REGISTRY.md` |
| ACT-08-04-002 | Implement tool schema validation | P0 | 001 |
| ACT-08-04-003 | Implement tool permission validation | P0 | 001 |
| ACT-08-04-004 | Implement tool executor | P0 | 001–003 |
| ACT-08-04-005 | Implement structured tool results | P0 | 004 |
| ACT-08-04-006 | Implement tool error normalization | P0 | 004, 005 |
| ACT-08-04-007 | Connect tools to LangGraph workflows | P0 | Epic 08.1, 08.4 |

## Epic 08.5 — Agent Workflow Integration

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-08-05-001 | Integrate Daily Workspace assistant workflow | P0 | Epic 08.1, 08.3 |
| ACT-08-05-002 | Integrate General Assistant workflow | P0 | Epic 08.1, 08.3 |
| ACT-08-05-003 | Integrate Morning Briefing workflow | P0 | Phase 5 |
| ACT-08-05-004 | Integrate email intelligence workflow | P0 | Phase 6 |
| ACT-08-05-005 | Integrate meeting preparation workflow | P0 | Phase 7 |
| ACT-08-05-006 | Validate workflow isolation | P0 | 001, 002 |

## Epic 08.6 — Guardrails and Evaluation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-08-06-001 | Implement input and context validation | P0 | Phase 3 |
| ACT-08-06-002 | Implement untrusted content handling | P0 | 001 |
| ACT-08-06-003 | Implement output validation | P0 | Epic 08.1 |
| ACT-08-06-004 | Implement tool safety checks | P0 | Epic 08.4 |
| ACT-08-06-005 | Integrate Langfuse observability | P1 | Phase 0 |
| ACT-08-06-006 | Integrate DeepEval evaluation | P1 | Phase 0 |
| ACT-08-06-007 | Create AI regression datasets | P1 | 006 |
| ACT-08-06-008 | Evaluate critical agent workflows | P0 | 001–007 |

**Phase exit:** Important AI workflows operate through controlled orchestration, validated context, registered tools, and observable execution.

# 12. Phase 9 — Controlled Action Execution

**Objective:** Enable safe execution of consequential operations.

## Epic 09.1 — Action Proposal

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-09-01-001 | Define action proposal structure | P0 | Phase 8 |
| ACT-09-01-002 | Implement action proposal persistence | P0 | 001 |
| ACT-09-01-003 | Implement backend proposal validation | P0 | 001 |
| ACT-09-01-004 | Implement action proposal interface | P1 | 002 |

## Epic 09.2 — Approval Lifecycle

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-09-02-001 | Implement approval persistence | P0 | Epic 09.1 |
| ACT-09-02-002 | Implement approval creation | P0 | 001 |
| ACT-09-02-003 | Implement approval and rejection actions | P0 | 002 |
| ACT-09-02-004 | Bind approval to exact action parameters | P0 | 002 |
| ACT-09-02-005 | Implement approval invalidation | P0 | 004 |
| ACT-09-02-006 | Implement approval authorization checks | P0 | 002 |
| ACT-09-02-007 | Implement approval interface | P0 | 003 |

## Epic 09.3 — Email Execution

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-09-03-001 | Implement approved email execution service | P0 | Epic 09.2, Phase 6 |
| ACT-09-03-002 | Implement pre-execution validation | P0 | 001 |
| ACT-09-03-003 | Implement duplicate-send protection | P0 | 001 |
| ACT-09-03-004 | Implement provider execution result tracking | P0 | 001 |
| ACT-09-03-005 | Implement uncertain-outcome handling | P0 | 004 |
| ACT-09-03-006 | Implement email execution audit | P0 | 001–005 |

## Epic 09.4 — Calendar Execution

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-09-04-001 | Implement approved calendar execution service | P0 | Epic 09.2, Phase 7 |
| ACT-09-04-002 | Implement pre-execution validation | P0 | 001 |
| ACT-09-04-003 | Implement calendar duplicate protection | P0 | 001 |
| ACT-09-04-004 | Implement provider result tracking | P0 | 001 |
| ACT-09-04-005 | Implement uncertain-outcome handling | P0 | 004 |
| ACT-09-04-006 | Implement calendar execution audit | P0 | 001–005 |

## Epic 09.5 — Execution Reconciliation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-09-05-001 | Define external action outcome states | P0 | Epic 09.3, 09.4 |
| ACT-09-05-002 | Implement provider reconciliation capability | P0 | 001 |
| ACT-09-05-003 | Implement unresolved-action visibility | P1 | 001, 002 |
| ACT-09-05-004 | Test interrupted execution recovery | P0 | 001–003 |

**Phase exit:** External actions execute only after valid approval and backend authorization, with duplicate protection and explicit outcome tracking.

# 13. Phase 10 — Reliability and Production Readiness

**Objective:** Harden the complete application.

## Epic 10.1 — Observability

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-10-01-001 | Standardize structured application logs | P0 | Phase 8 |
| ACT-10-01-002 | Implement request correlation | P0 | 001 |
| ACT-10-01-003 | Instrument AI workflow traces | P0 | Phase 8 |
| ACT-10-01-004 | Instrument integration calls | P1 | Phases 6, 7 |
| ACT-10-01-005 | Implement error monitoring | P1 | Phase 0 |
| ACT-10-01-006 | Establish operational dashboards | P1 | 001–005 |
| ACT-10-01-007 | Define alerting rules | P1 | 006 |

## Epic 10.2 — Reliability and Recovery

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-10-02-001 | Test database failure recovery | P0 | Phase 2 |
| ACT-10-02-002 | Test Redis degradation | P1 | Phase 0 |
| ACT-10-02-003 | Test LLM provider outage behavior | P0 | Phase 8 |
| ACT-10-02-004 | Test external integration recovery | P0 | Phases 6, 7 |
| ACT-10-02-005 | Test background worker recovery | P0 | Phase 5 |
| ACT-10-02-006 | Validate external action reconciliation | P0 | Phase 9 |
| ACT-10-02-007 | Document operational recovery procedures | P1 | 001–006 |

## Epic 10.3 — Security Review

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-10-03-001 | Review authentication and authorization | P0 | Phase 1 |
| ACT-10-03-002 | Review workspace isolation | P0 | Phases 1–4 |
| ACT-10-03-003 | Review secrets and sensitive-data handling | P0 | Phase 0 |
| ACT-10-03-004 | Test prompt injection defenses | P0 | Phase 8 |
| ACT-10-03-005 | Test tool authorization boundaries | P0 | Phase 8 |
| ACT-10-03-006 | Test external action approval enforcement | P0 | Phase 9 |
| ACT-10-03-007 | Review security findings and remediation | P0 | 001–006 |

## Epic 10.4 — Performance

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-10-04-001 | Establish performance baselines | P1 | Phases 2–8 |
| ACT-10-04-002 | Measure API latency | P1 | 001 |
| ACT-10-04-003 | Measure database query performance | P1 | 001 |
| ACT-10-04-004 | Measure memory retrieval performance | P1 | Phase 4 |
| ACT-10-04-005 | Measure AI workflow latency | P1 | Phase 8 |
| ACT-10-04-006 | Test concurrent workloads | P1 | 001 |
| ACT-10-04-007 | Optimize demonstrated bottlenecks | P1 | 002–006 |

## Epic 10.5 — Deployment Readiness

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-10-05-001 | Finalize deployment configuration | P0 | Phase 0 |
| ACT-10-05-002 | Establish production environment separation | P0 | 001 |
| ACT-10-05-003 | Validate database migration process | P0 | Phase 2 |
| ACT-10-05-004 | Establish backup and recovery strategy | P0 | 003 |
| ACT-10-05-005 | Validate deployment pipeline | P0 | 001–004 |
| ACT-10-05-006 | Verify production health checks | P0 | 005 |

**Phase exit:** Security, reliability, monitoring, performance, and deployment requirements are satisfied.

# 14. Phase 11 — MVP Validation and Release

**Objective:** Verify the complete product against the MVP scope.

## Epic 11.1 — Product Validation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-11-01-001 | Review MVP scope coverage | P0 | Phase 10 |
| ACT-11-01-002 | Validate Daily Workspace user journey | P0 | Phases 3, 5 |
| ACT-11-01-003 | Validate General Assistant user journey | P0 | Phases 3, 8 |
| ACT-11-01-004 | Validate memory user journey | P0 | Phase 4 |
| ACT-11-01-005 | Validate task and commitment workflows | P0 | Phase 2 |
| ACT-11-01-006 | Validate email intelligence workflow | P0 | Phase 6 |
| ACT-11-01-007 | Validate meeting preparation workflow | P0 | Phase 7 |
| ACT-11-01-008 | Validate controlled action execution | P0 | Phase 9 |

## Epic 11.2 — Final Quality Validation

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-11-02-001 | Run critical automated test suites | P0 | Phase 10 |
| ACT-11-02-002 | Run AI evaluation suites | P0 | Phase 8 |
| ACT-11-02-003 | Run security regression tests | P0 | Epic 10.3 |
| ACT-11-02-004 | Run end-to-end tests | P0 | Epic 11.1 |
| ACT-11-02-005 | Resolve release-blocking defects | P0 | 001–004 |
| ACT-11-02-006 | Verify acceptance criteria | P0 | 005 |

## Epic 11.3 — Release

| Task ID | Task | Priority | Dependencies |
|---|---|---|---|
| ACT-11-03-001 | Prepare release configuration | P0 | Phase 10 |
| ACT-11-03-002 | Prepare release documentation | P1 | 001 |
| ACT-11-03-003 | Verify backup and recovery readiness | P0 | Phase 10 |
| ACT-11-03-004 | Complete release review | P0 | Epic 11.2 |
| ACT-11-03-005 | Deploy MVP release candidate | P0 | 001–004 |
| ACT-11-03-006 | Verify post-deployment health | P0 | 005 |

**Phase exit:** ActFlow satisfies its mandatory MVP requirements and is ready for release.

# 15. Cross-Phase Technical Tasks

Some tasks affect multiple product phases and should be tracked as shared engineering responsibilities.

| Task ID | Task | Priority | Related Documents |
|---|---|---|---|
| ACT-X-001 | Maintain architecture boundaries | P0 | ARCHITECTURE.md |
| ACT-X-002 | Maintain API contract consistency | P0 | API_SPECIFICATION.md |
| ACT-X-003 | Maintain database schema consistency | P0 | DATABASE_SCHEMA.md |
| ACT-X-004 | Maintain tool registry consistency | P0 | TOOL_REGISTRY.md |
| ACT-X-005 | Maintain agent permission boundaries | P0 | GUARDRAILS.md |
| ACT-X-006 | Maintain prompt versioning | P1 | PROMPT_SPECIFICATIONS.md |
| ACT-X-007 | Maintain model routing configuration | P1 | MODEL_ROUTING.md |
| ACT-X-008 | Maintain observability coverage | P1 | OBSERVABILITY.md |
| ACT-X-009 | Maintain AI evaluation datasets | P1 | EVALUATION.md |
| ACT-X-010 | Maintain coding standards | P0 | CODING_STANDARDS.md |
| ACT-X-011 | Maintain error-handling consistency | P0 | ERROR_HANDLING.md |
| ACT-X-012 | Maintain test coverage for critical business rules | P0 | TESTING.md |
| ACT-X-013 | Record significant technical decisions | P0 | DECISIONS.md |
| ACT-X-014 | Update project change history | P1 | CHANGELOG.md |

# 16. Critical Dependency Sequence

The following sequence represents the major dependency chain for MVP development.

1. Project foundation.
2. Authentication and workspace isolation.
3. Core domain and database foundation.
4. Conversation persistence.
5. Daily Workspace and General Assistant separation.
6. Persistent memory.
7. Daily operational intelligence.
8. Gmail and Google Calendar integrations.
9. AI orchestration and context assembly.
10. Tool registry integration.
11. Controlled external action execution.
12. Reliability and production readiness.
13. MVP validation and release.

The sequence does not prevent parallel implementation where dependencies have been satisfied.

# 17. Critical Path and Parallel Workstreams

## 17.1 Critical Path

The most important dependencies are:

- Identity before protected business data.
- Core domain before task and commitment workflows.
- Conversation persistence before complete conversational experiences.
- Memory persistence before memory-dependent AI behavior.
- Integration foundations before email and meeting intelligence.
- Tool authorization before consequential agent execution.
- Approval validation before external action execution.
- Reliability validation before production release.

## 17.2 Parallel Workstreams

Once the project foundation is stable, development may be divided into these workstreams:

| Workstream | Main Responsibilities |
|---|---|
| Backend and Domain | Domain services, APIs, persistence |
| Frontend | Daily Cockpit, conversations, business interfaces |
| AI Engineering | Memory, agents, prompts, workflows |
| Integrations | Gmail, Calendar, external providers |
| Platform and Reliability | Deployment, observability, testing, recovery |

Each workstream must use the same API contracts, domain definitions, and architectural decisions.

# 18. Task Tracking Requirements

Each task should be tracked with the following information:

| Field | Description |
|---|---|
| Task ID | Stable task identifier |
| Title | Short task name |
| Description | Scope and expected work |
| Phase | Related implementation phase |
| Epic | Parent work grouping |
| Priority | P0, P1, P2, or P3 |
| Status | Current execution state |
| Owner | Responsible developer |
| Dependencies | Required preceding tasks |
| Acceptance Reference | Related acceptance criteria |
| Test Reference | Relevant test coverage |
| Decision Reference | Relevant technical decisions |
| Notes | Blockers and implementation context |

The detailed task-management system may be GitHub Issues, another project tracker, or a structured repository-based workflow.

The chosen system should preserve task identifiers and traceability.

# 19. Task Sizing Guidelines

Large tasks should be split before implementation when they contain multiple independently verifiable outcomes.

A task should generally have:

- One clear objective.
- A defined scope.
- Identifiable dependencies.
- A verifiable completion condition.
- A clear owner.

Examples:

**Too broad:** Implement memory system.

**Better breakdown:**
- Implement memory persistence.
- Implement embedding generation.
- Implement vector retrieval.
- Implement relevance filtering.
- Implement memory correction.
- Implement memory evaluation.

Do not split tasks into arbitrary micro-tasks that create unnecessary project-management overhead.

# 20. Release-Blocking Task Categories

The following tasks must not be deferred if the corresponding functionality is included in the MVP.

## Security

- Authentication.
- Workspace authorization.
- Sensitive-data protection.
- Tool authorization.
- Approval enforcement.

## Data Integrity

- Database constraints.
- Transaction safety.
- Task and commitment lifecycle.
- Memory persistence.
- Conversation ownership.

## External Actions

- Explicit approval.
- Parameter binding.
- Idempotency.
- Uncertain-outcome handling.
- Execution audit.

## Reliability

- Error handling.
- Critical workflow recovery.
- Background job idempotency.
- Integration failure handling.
- Production health checks.

## Product Functionality

- Daily Workspace and General Assistant separation.
- Core conversation persistence.
- Memory functionality.
- Primary Daily Workspace capabilities.
- Core email and meeting workflows included in MVP scope.

# 21. Backlog Maintenance

The backlog should be updated whenever:

- A task is completed.
- A task is blocked.
- A dependency changes.
- A technical decision changes implementation.
- An MVP requirement changes.
- A defect creates new work.
- A feature is deferred.
- An acceptance requirement changes.

Completed tasks should retain their IDs and completion history.

Tasks should not be silently deleted when scope changes. They should be marked deferred, cancelled, or superseded with an explanation.

# 22. Open Planning Decisions

The following remain open:

1. Final assignment of task owners.
2. Exact development timeline.
3. Sprint duration and planning cadence.
4. Selected project tracking platform.
5. Detailed effort estimates.
6. Task-level acceptance references.
7. Final MVP scope adjustments.
8. Release milestone dates.
9. Parallel team allocation.
10. Definition of sprint completion.

These decisions should be recorded in `DECISIONS.md` or the project tracking system.

# 23. Definition of Backlog Complete

The initial development backlog is considered complete when:

1. All implementation phases have corresponding tasks.
2. Major features are broken into verifiable work items.
3. Critical dependencies are identified.
4. Priorities are assigned.
5. Critical security and reliability tasks are included.
6. Testing work is represented.
7. External action safety is covered.
8. Release preparation is included.
9. Cross-phase responsibilities are defined.
10. Open decisions are documented.

# 24. Final Task Management Principles

1. Every significant implementation task must have a stable identifier.
2. Tasks must follow the implementation roadmap.
3. Dependencies must be respected.
4. Critical business rules must have explicit implementation tasks.
5. Testing is part of feature development, not a final separate activity.
6. Security and authorization must be implemented before consequential operations.
7. Agents must not become the authority for business-state changes.
8. External actions must have dedicated approval and recovery tasks.
9. Completed tasks must satisfy their actual definition of done.
10. Scope changes must be documented.
11. Important technical decisions must be traceable.
12. Release readiness must be based on verified outcomes.

**The purpose of this backlog is to make ActFlow's development measurable, traceable, and executable without losing the product and architectural intent established in its earlier specifications.**

---

**Document Status:** Proposed Development Backlog  
**Target:** MVP Q1 2027  
**Next Review:** When the project enters implementation planning and task assignment.