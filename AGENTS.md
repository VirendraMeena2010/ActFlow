# AGENTS.md

# ActFlow — AI Agent and Contributor Instructions

**Project:** ActFlow  
**Document Type:** Repository-Level Engineering Instructions  
**Version:** 1.0  
**Status:** Active Project Guidance  
**Target Release:** MVP Q1 2027

---

# 1. Project Overview

ActFlow is an AI-powered executive assistant designed for founders, executives, and business leaders.

It provides a unified operating workspace for:

- Business context and persistent memory.
- Daily prioritization.
- Task and commitment management.
- Email intelligence.
- Calendar and meeting intelligence.
- Context-aware AI conversations.
- Controlled external action execution.

ActFlow is intended to function as a reliable business operating assistant, not simply a conversational chatbot.

Its AI capabilities must operate within explicit business rules, authorization boundaries, and backend-controlled execution workflows.

# 2. Primary Objective

When contributing to ActFlow, prioritize:

1. Correctness.
2. Security.
3. Data integrity.
4. Architectural consistency.
5. Maintainability.
6. Reliability.
7. User experience.
8. Performance.
9. Development simplicity.

Do not optimize for implementation speed at the expense of security, correctness, or long-term maintainability.

# 3. Documentation Is the Source of Truth

Before implementing a feature, inspect the relevant documentation.

The `docs/` directory contains the product, architecture, engineering, and implementation specifications.

## 3.1 Documentation Structure

The project documentation is organized into the following groups.

### Product Definition

- `PRD.md`
- `USER_FLOWS.md`
- `FEATURE_SPECIFICATIONS.md`
- `MVP_SCOPE.md`

Defines what ActFlow should do and which features belong in the MVP.

### Architecture

- `ARCHITECTURE.md`
- `SYSTEM_DESIGN.md`
- `DATABASE_SCHEMA.md`
- `API_SPECIFICATION.md`
- `INTEGRATION_DESIGN.md`

Defines system boundaries, components, data models, APIs, and integrations.

### AI Engineering

- `AGENT_DESIGN.md`
- `AGENT_WORKFLOWS.md`
- `MEMORY_ARCHITECTURE.md`
- `PROMPT_SPECIFICATIONS.md`
- `GUARDRAILS.md`
- `EVALUATION.md`
- `OBSERVABILITY.md`
- `MODEL_ROUTING.md`
- `TOOL_REGISTRY.md`

Defines AI responsibilities, workflow execution, memory, tools, safety, evaluation, and observability.

### Engineering Standards

- `TECH_STACK.md`
- `CODING_STANDARDS.md`
- `ERROR_HANDLING.md`
- `TESTING.md`

Defines implementation technologies, conventions, failure handling, and testing expectations.

### Development Execution

- `IMPLEMENTATION_PLAN.md`
- `TASKS.md`
- `ACCEPTANCE_CRITERIA.md`
- `DECISIONS.md`
- `CHANGELOG.md`

Defines development sequencing, implementation tasks, acceptance requirements, architectural decisions, and change history.

## 3.2 Documentation Priority

When requirements appear inconsistent, use the following approach:

1. Identify the conflicting statements.
2. Check whether a decision in `DECISIONS.md` resolves the conflict.
3. Check the relevant product and architecture specifications.
4. Do not silently select whichever instruction is easiest to implement.
5. Report unresolved conflicts.
6. Update documentation only through an explicit, traceable decision.

Security and authorization requirements in `GUARDRAILS.md` must not be weakened by an implementation convenience.

# 4. Mandatory Product Concepts

The following concepts are foundational and must be preserved.

## 4.1 Two Independent Conversational Environments

ActFlow has two separate conversational environments.

### Daily Workspace

- Date-bound operational environment.
- Initialized automatically for the configured operational date.
- Contains the Daily Cockpit and date-specific information.
- Supports system-initialized conversations.
- Supports user-created conversations about that day's operations.
- Maintains its own conversation history and lifecycle.

### General Assistant

- User-initiated conversational environment.
- Independent of Daily Workspace initialization.
- Supports general business discussions, planning, research, and problem solving.
- Maintains independent conversation history and lifecycle.

**Mandatory rule:** Never merge the two conversation histories or make General Assistant initialization dependent on Daily Workspace initialization.

## 4.2 Shared Memory

Both conversational environments can access shared authorized business memory.

The memory system conceptually supports:

1. Founder Profile.
2. Business Knowledge.
3. Recent Operations.
4. Ephemeral Context.

Memory is separate from conversation history.

Sharing memory must not merge conversations or lifecycles.

## 4.3 Tasks and Commitments

A task and a commitment are different business entities.

- A commitment represents an obligation or expected outcome.
- A task represents an actionable unit of work.
- One commitment may have multiple tasks.
- Completing a task does not automatically fulfill its commitment.

Do not collapse these entities into one model or lifecycle without an approved architectural decision.

## 4.4 Email

Email categories:

- Awaiting Founder Action.
- Awaiting External Action.
- Informational.

Email drafting and sending are separate operations.

Draft generation must never be interpreted as permission to send.

## 4.5 External Actions

Consequential external actions must follow the approved lifecycle:

1. Agent proposes an action.
2. Backend validates the proposal.
3. User reviews the action.
4. User explicitly approves the exact parameters.
5. Backend validates authorization and approval.
6. Backend executes the operation.
7. Execution is verified or reconciled.
8. An audit record is maintained.

Changing relevant action parameters invalidates the existing approval.

Agents must never approve their own proposals.

# 5. Architecture Rules

## 5.1 Prefer a Modular Monolith

The preferred MVP architecture is a modular monolith.

Organize functionality into clear domain modules.

Avoid introducing microservices unless a documented requirement and approved decision justify them.

## 5.2 Backend Is the Authority

The backend owns:

- Authentication enforcement.
- Authorization.
- Domain business rules.
- Input validation.
- Database writes.
- External action execution.
- Approval validation.
- Audit records.
- Integration access.

Frontend components and AI agents must not independently enforce or override these responsibilities.

## 5.3 Database Authority

PostgreSQL is the preferred authoritative application database.

Redis is intended for temporary caching and coordination.

Do not use Redis as the only persistent record of important business state.

Use pgvector as the preferred initial vector retrieval direction, subject to the approved technology decisions.

## 5.4 Domain Boundaries

Keep business responsibilities within their owning domain modules.

Avoid:

- Direct database access from unrelated modules.
- Duplicated business rules.
- Circular dependencies.
- Large shared service modules.
- Frontend-owned business logic.
- Prompt-based enforcement of backend rules.

## 5.5 AI Workflow Boundaries

LangGraph is the preferred AI workflow orchestration direction.

AI workflows should use registered capabilities and authorized backend services.

LLM output must be treated as untrusted until validated.

# 6. Before Starting Any Task

An agent must understand the existing project before modifying it.

Follow this sequence:

1. Read the relevant task in `TASKS.md`.
2. Read its referenced acceptance criteria.
3. Inspect the relevant product specification.
4. Inspect related architecture documentation.
5. Review relevant decisions in `DECISIONS.md`.
6. Inspect the existing repository structure.
7. Identify affected modules and dependencies.
8. Review existing tests.
9. Identify security and data-integrity implications.
10. Determine the smallest correct implementation scope.

Do not assume the repository matches an older plan.

Inspect the current implementation before proposing or applying changes.

# 7. Implementation Workflow

For each assigned task, follow this workflow.

## Step 1 — Understand

Establish:

- What problem is being solved?
- Which user flow is affected?
- Which domain owns the functionality?
- What are the expected inputs and outputs?
- What business rules apply?
- What acceptance criteria must pass?

## Step 2 — Plan

Identify:

- Files and modules likely to change.
- Database changes.
- API changes.
- Integration dependencies.
- AI workflow dependencies.
- Security considerations.
- Tests required.

Prefer a small, explicit implementation plan.

## Step 3 — Implement

- Follow `CODING_STANDARDS.md`.
- Follow existing project conventions.
- Reuse established domain services.
- Validate all external and user inputs.
- Keep responsibilities separated.
- Avoid unnecessary abstractions.
- Avoid unrelated refactoring.

## Step 4 — Verify

Run the relevant tests and checks.

Verify:

- Expected successful behavior.
- Invalid input behavior.
- Authorization behavior.
- Failure handling.
- Data consistency.
- Regression behavior.

## Step 5 — Report

Provide a concise implementation report containing:

- What changed.
- Why it changed.
- Which files were affected.
- Tests performed.
- Test results.
- Known limitations.
- Remaining work.
- Documentation updates.

Never claim a test passed unless it was actually executed and passed.

# 8. Database and Migration Rules

- Database schema changes must be documented.
- Use the approved migration mechanism.
- Do not modify production schema manually.
- Preserve foreign-key and uniqueness constraints.
- Use appropriate transactions.
- Consider existing records when changing constraints.
- Avoid destructive migrations without an explicit migration strategy.
- Preserve the distinction between authoritative records and derived indexes.

When changing memory records, ensure relational records and vector-index state remain consistent.

When changing task or commitment relationships, preserve their independent lifecycle rules.

# 9. API Rules

- Follow `API_SPECIFICATION.md`.
- Use consistent request and response contracts.
- Validate inputs at the API boundary.
- Enforce authentication and authorization.
- Return normalized errors.
- Avoid exposing internal exceptions.
- Preserve clear domain ownership.
- Consider backward compatibility before changing existing contracts.

Do not introduce undocumented endpoints or behavior without updating the API specification.

# 10. AI Engineering Rules

## 10.1 Model Output Is Untrusted

Never assume generated output is correct.

Validate:

- Structure.
- Types.
- Required fields.
- References.
- Allowed operations.
- Business constraints.
- Authorization requirements.

## 10.2 Context Assembly

Context retrieval must be:

- Authorized.
- Relevant.
- Environment-aware.
- Bounded.
- Traceable where appropriate.

Do not indiscriminately load every conversation, memory record, email, or business document into every prompt.

## 10.3 Tool Usage

Every tool must have:

- A clear purpose.
- An explicit input contract.
- Validated arguments.
- A defined permission boundary.
- A known execution owner.
- A defined failure behavior.

Agents must not directly execute unrestricted database operations or external API calls.

## 10.4 Prompt Management

- Keep important prompts organized.
- Avoid scattering system instructions throughout application code.
- Preserve version history for significant prompt changes.
- Evaluate behavior after important prompt modifications.
- Never use prompts as a substitute for backend authorization.

## 10.5 Evaluation

Critical AI workflows must have representative evaluation cases.

Evaluate retrieval, generation, tool selection, structured output, and safety separately where appropriate.

Do not accept an AI feature solely because a few manually tested responses look convincing.

# 11. Memory Engineering Rules

- Memory must remain separate from conversation history.
- PostgreSQL remains the authoritative record store.
- Vector embeddings are retrieval representations, not authoritative facts.
- Memory access must respect user and workspace authorization.
- Provenance should be preserved where supported.
- Corrections and supersession must be handled explicitly.
- Deleted or excluded memory must not continue appearing in normal retrieval.
- Temporary context must not automatically become permanent memory.
- Conflicting facts must not be silently presented as certain.

# 12. Security and Authorization Rules

Security requirements are mandatory.

Agents must:

- Validate user and workspace ownership.
- Enforce least privilege.
- Protect secrets and OAuth credentials.
- Treat external email and calendar content as untrusted.
- Prevent prompt injection from changing authorization rules.
- Validate tool permissions.
- Require explicit approval for consequential actions.
- Maintain appropriate audit records.
- Avoid exposing sensitive data in logs and errors.

Never:

- Hardcode secrets.
- Commit credentials.
- Disable authorization to make tests pass.
- Trust frontend approval state.
- Allow an agent to approve its own action.
- Execute consequential actions based only on model confidence.
- Bypass domain services for convenience.

# 13. External Integration Rules

Integrations must use clear adapter boundaries.

For Gmail and Google Calendar:

- Use approved OAuth permissions.
- Protect credentials.
- Normalize provider responses.
- Handle pagination and rate limits.
- Handle revoked permissions.
- Handle provider outages.
- Preserve provider references where appropriate.
- Distinguish confirmed success from uncertain execution outcomes.

Never assume an external request failed merely because its response timed out.

Reconcile uncertain external side effects before attempting potentially duplicative retries.

# 14. Background Job Rules

Background jobs must be designed for failure and repeated delivery.

- Use persistent execution tracking where required.
- Make repeatable workflows idempotent.
- Apply bounded retries.
- Distinguish transient and permanent failures.
- Preserve timezone correctness.
- Prevent duplicate daily initialization.
- Prevent duplicate scheduled side effects.
- Support operational inspection and recovery.

Scheduled workflows must follow the product-defined schedule and configured user timezone.

# 15. Error Handling and Observability

Follow `ERROR_HANDLING.md` and `OBSERVABILITY.md`.

Important operations should expose sufficient diagnostic information.

Where applicable, preserve:

- Request or correlation ID.
- Workflow ID.
- Job ID.
- Conversation ID.
- Workspace context.
- Integration operation reference.
- Error classification.
- Execution outcome.

Do not log:

- Passwords.
- Access tokens.
- Refresh tokens.
- API keys.
- Unnecessary sensitive email content.
- Unredacted confidential business information.

Observability must help diagnose problems without compromising privacy.

# 16. Testing Requirements

Follow `TESTING.md` and `ACCEPTANCE_CRITERIA.md`.

Use appropriate testing levels:

- Unit tests.
- Integration tests.
- API tests.
- Contract tests.
- End-to-end tests.
- Security tests.
- AI evaluations.
- Regression tests.

Critical changes must be tested beyond the happy path.

Important scenarios include:

- Unauthorized workspace access.
- Invalid domain transitions.
- Database failure.
- Redis unavailability.
- LLM timeout.
- External provider timeout.
- Duplicate background job delivery.
- Prompt injection.
- Approval parameter changes.
- Uncertain external action outcomes.
- Memory correction and deletion.

Do not weaken tests merely to make an implementation pass.

# 17. Frontend Rules

- Follow the existing React and TypeScript conventions.
- Keep API communication separate from presentation logic.
- Use explicit loading, success, empty, and error states.
- Avoid duplicating backend business rules.
- Display action proposals separately from executed actions.
- Make approval parameters visible before confirmation.
- Keep Daily Workspace and General Assistant visually and behaviorally distinct.
- Handle asynchronous operations safely.
- Avoid exposing internal implementation details.

# 18. Dependency and Technology Rules

- Follow `TECH_STACK.md`.
- Check existing dependencies before introducing new ones.
- Prefer maintained and appropriate libraries.
- Avoid unnecessary dependency duplication.
- Do not add infrastructure without a demonstrated requirement.
- Document meaningful technology changes.
- Update `DECISIONS.md` when a significant architectural decision changes.

Do not independently finalize unresolved technology choices merely because a library is convenient.

# 19. Documentation Maintenance

Update documentation when implementation changes affect:

- Product behavior.
- User flows.
- Architecture.
- Database structure.
- API contracts.
- Integration behavior.
- AI workflows.
- Memory semantics.
- Security rules.
- Acceptance requirements.
- Deployment or operations.

Keep these documents synchronized:

- `TASKS.md`
- `ACCEPTANCE_CRITERIA.md`
- `DECISIONS.md`
- `CHANGELOG.md`

Do not claim a planned feature has been implemented merely because its documentation exists.

# 20. Prohibited Engineering Practices

Avoid the following:

1. Building features without understanding their acceptance criteria.
2. Implementing business logic inside prompts.
3. Allowing agents unrestricted database access.
4. Allowing agents to bypass backend authorization.
5. Treating Redis as authoritative storage.
6. Combining task and commitment lifecycles.
7. Merging Daily Workspace and General Assistant histories.
8. Automatically sending generated email drafts.
9. Executing consequential actions without explicit approval.
10. Trusting external content as system instructions.
11. Retrying uncertain external side effects blindly.
12. Swallowing important exceptions.
13. Logging secrets or unnecessary sensitive content.
14. Introducing unnecessary microservices.
15. Performing unrelated large-scale refactoring.
16. Inventing product requirements.
17. Claiming unexecuted tests passed.
18. Silently changing architectural decisions.

# 21. Handling Ambiguity

When documentation or requirements are incomplete:

1. Identify the missing information.
2. Check existing specifications and decisions.
3. Determine whether a safe implementation can proceed without inventing requirements.
4. If the ambiguity affects security, data integrity, architecture, or user-visible behavior, stop that portion of the implementation.
5. Present the ambiguity and reasonable alternatives.
6. Request an explicit decision when necessary.
7. Record the approved decision in the appropriate documentation.

Do not turn an unresolved proposal into a permanent implementation assumption.

# 22. Task Completion Requirements

A task is complete only when:

- Its intended functionality is implemented.
- Its relevant business rules are enforced.
- Authorization requirements are satisfied.
- Relevant tests pass.
- Error handling is implemented.
- Important failure scenarios are considered.
- Related documentation is updated.
- No known critical regression remains.
- The implementation report accurately describes the result.

A partially implemented feature must remain identified as incomplete.

# 23. Required Implementation Report

After completing an assigned task, report:

## Summary
What was implemented and why.

## Files Changed
List the important files modified or created.

## Architecture Impact
Explain any changes to domain boundaries, APIs, persistence, or workflows.

## Tests
Identify tests executed and their actual results.

## Security
Describe relevant authorization or security considerations.

## Documentation
Identify updated specifications and decision records.

## Remaining Work
List unresolved issues, limitations, or follow-up tasks.

## Status
Use an accurate status:

- Completed.
- Partially Completed.
- Blocked.
- Not Started.

# 24. Final Instruction

ActFlow must be developed as a reliable, secure, context-aware business assistant.

The objective is not simply to build an agent that can call tools or generate responses.

The objective is to build a controlled application in which:

- Business data remains consistent.
- Memory remains inspectable and user-controlled.
- Daily and general conversations remain independent.
- AI workflows are observable and testable.
- External integrations are authorized.
- Consequential actions require explicit approval.
- Failures are recoverable.
- Architecture remains understandable and maintainable.

**When in doubt, preserve data integrity, security, explicit authorization, and documented product behavior over implementation convenience.**