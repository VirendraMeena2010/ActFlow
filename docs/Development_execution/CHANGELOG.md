# CHANGELOG.md

# ActFlow — Project Changelog

**Document Type:** Project Change History  
**Version:** 1.0  
**Project:** ActFlow  
**Target Release:** MVP Q1 2027  
**Changelog Format:** Keep a Changelog-inspired structure

---

# 1. Purpose

This document maintains a chronological record of meaningful changes made to ActFlow.

It provides visibility into:

- New features.
- Product changes.
- Architecture changes.
- API changes.
- Database changes.
- AI workflow changes.
- Security improvements.
- Bug fixes.
- Performance improvements.
- Dependency and infrastructure changes.
- Breaking changes.
- Release milestones.

The changelog helps developers, contributors, and future maintainers understand how the product has evolved.

# 2. Changelog Principles

## 2.1 Record Meaningful Changes

Record changes that affect product behavior, architecture, APIs, data structures, integrations, or operational behavior.

Do not record every minor code edit.

## 2.2 Chronological Organization

Changes should be organized by release version or development milestone.

Newest entries should appear first.

## 2.3 Explain User and System Impact

Each entry should explain what changed and why it matters.

Avoid vague entries such as:

- Updated backend.
- Improved AI.
- Fixed some bugs.
- Changed database.

Prefer specific descriptions of the affected behavior.

## 2.4 Preserve Historical Records

Released changelog entries should not be silently rewritten.

If a historical entry is incorrect, correct it transparently through the project's documentation process.

## 2.5 Link Related Decisions

Architecture and product changes should reference their relevant decision IDs from `DECISIONS.md`.

# 3. Change Categories

Use the following categories.

| Category | Meaning |
|---|---|
| Added | New feature or capability |
| Changed | Modification to existing behavior |
| Deprecated | Feature scheduled for removal |
| Removed | Feature or capability removed |
| Fixed | Bug or incorrect behavior corrected |
| Security | Security-related change |
| Performance | Performance or resource optimization |
| Infrastructure | Deployment, infrastructure, or operational change |
| AI | Model, prompt, memory, agent, or evaluation change |
| Database | Schema, migration, or persistence change |
| Documentation | Documentation-only change |

# 4. Versioning Strategy

ActFlow should use semantic versioning once it begins publishing stable releases.

Version format:

**MAJOR.MINOR.PATCH**

- MAJOR: Incompatible API or major architectural changes.
- MINOR: Backward-compatible feature additions.
- PATCH: Backward-compatible fixes and improvements.

During early development, internal milestones may use milestone identifiers such as:

- `0.1.0` — Project foundation.
- `0.2.0` — Core business domain.
- `0.3.0` — Conversation environments.
- `0.4.0` — Memory foundation.
- `0.5.0` — Daily operational workflows.
- `0.6.0` — Email intelligence.
- `0.7.0` — Calendar and meeting intelligence.
- `0.8.0` — AI orchestration and controlled actions.
- `0.9.0` — Reliability and MVP validation.
- `1.0.0` — First stable release, if release criteria are satisfied.

These are proposed milestones, not commitments to release on specific dates.

# 5. Entry Format

Each release or milestone should use the following structure:

## [Version] — YYYY-MM-DD

### Added
- New features or capabilities.

### Changed
- Modified behavior or architecture.

### Fixed
- Corrected issues.

### Security
- Security-related improvements.

### Performance
- Performance improvements.

### Infrastructure
- Deployment and operational changes.

### Documentation
- Documentation changes.

### Breaking Changes
- Incompatible changes and migration requirements.

### Related Decisions
- Relevant decision IDs.

### Related Tasks
- Relevant task IDs.

Only include categories that contain meaningful changes.

# 6. Development History

The following sections establish the changelog structure and intended development milestones.

They are planning placeholders, not claims that these releases have already shipped.

## [Unreleased]

### Added
- Reserved for completed changes that have not yet been assigned to a release.

### Changed
- Reserved for changes to existing behavior.

### Fixed
- Reserved for verified bug fixes.

### Security
- Reserved for security improvements.

### Performance
- Reserved for performance improvements.

### Infrastructure
- Reserved for infrastructure changes.

### Documentation
- Reserved for documentation updates.

---

## [0.1.0] — Project Foundation

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Initial ActFlow repository structure.
- Project documentation organization.
- Product and engineering specification baseline.
- Initial development conventions.
- Initial architecture direction.
- Initial decision register.

### Expected Scope
- Backend application foundation.
- Frontend application foundation.
- Configuration management.
- Environment separation.
- Database connection.
- Initial deployment pipeline.

### Related Documentation
- `PRD.md`
- `ARCHITECTURE.md`
- `SYSTEM_DESIGN.md`
- `TECH_STACK.md`
- `CODING_STANDARDS.md`

---

## [0.2.0] — Core Business Domain

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- User and workspace domain.
- Task management.
- Commitment management.
- Task-commitment relationships.
- Core conversation persistence.
- Business context foundation.

### Expected Scope
- Domain validation.
- Database migrations.
- Repository and service boundaries.
- Initial API contracts.
- Authorization enforcement.

### Related Documentation
- `DATABASE_SCHEMA.md`
- `API_SPECIFICATION.md`
- `FEATURE_SPECIFICATIONS.md`

---

## [0.3.0] — Independent Conversation Environments

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Daily Workspace.
- General Assistant.
- Date-bound Daily Workspace lifecycle.
- Independent conversation histories.
- User-created daily conversations.
- Environment-aware context routing.

### Changed
- Conversation handling becomes environment-aware.
- Daily and General Assistant lifecycles are separated.

### Expected Scope
- Timezone-aware date calculation.
- Idempotent Daily Workspace initialization.
- Independent conversation retrieval.
- Shared workspace context access.

### Related Decisions
- `ADR-006`
- `ADR-007`

---

## [0.4.0] — Persistent Memory Foundation

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Founder Profile memory category.
- Business Knowledge memory category.
- Recent Operations memory category.
- Ephemeral Context memory category.
- Persistent memory records.
- Semantic retrieval.
- Memory provenance and lifecycle support.
- User memory inspection and correction capabilities.

### Changed
- AI context assembly incorporates relevant authorized memory.

### Expected Scope
- PostgreSQL memory persistence.
- pgvector integration.
- Retrieval evaluation.
- Memory conflict handling.
- Supersession and exclusion behavior.

### Related Decisions
- `ADR-002`
- `ADR-003`
- `ADR-007`

---

## [0.5.0] — Daily Operational Intelligence

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Daily Cockpit.
- Morning Briefing workflow.
- Meeting Preparation scheduling foundation.
- EOD Review workflow.
- Weekly Retrospective workflow.
- Background execution records.
- Daily operational context assembly.

### Changed
- Daily Workspace becomes the primary operational view for date-specific work.

### Expected Scope
- Timezone-aware scheduling.
- Job idempotency.
- Retry and recovery.
- Workflow persistence.
- Daily task and commitment aggregation.

### Related Documentation
- `AGENT_WORKFLOWS.md`
- `MEMORY_ARCHITECTURE.md`
- `OBSERVABILITY.md`

---

## [0.6.0] — Email Intelligence

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Gmail integration.
- Email retrieval.
- Email categorization.
- Action item extraction.
- Context-aware email drafting.
- Email source references.

### Changed
- Daily operational context incorporates authorized email information.

### Expected Scope
- Secure OAuth handling.
- Token lifecycle management.
- Email normalization.
- Classification evaluation.
- Draft persistence.
- Separation of drafting and sending.

### Related Decisions
- `ADR-009`
- `ADR-011`

---

## [0.7.0] — Calendar and Meeting Intelligence

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Google Calendar integration.
- Calendar event retrieval.
- Meeting context assembly.
- Meeting preparation briefing.
- Meeting-related action extraction.
- Meeting scheduling triggers.

### Changed
- Daily Workspace incorporates calendar-driven operational context.

### Expected Scope
- Timezone-aware event handling.
- Meeting preparation 30 minutes before scheduled meetings.
- Related email retrieval.
- Task and commitment association.
- Meeting briefing persistence.

---

## [0.8.0] — AI Orchestration and Controlled Actions

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- LangGraph workflow implementation.
- Central tool registry.
- Model routing abstraction.
- AI workflow observability.
- Evaluation infrastructure.
- Guardrail enforcement.
- Action proposal lifecycle.
- Explicit approval workflow.
- Controlled external action execution.
- Action audit records.

### Changed
- AI workflows use registered backend capabilities.
- Consequential actions follow backend authorization and approval.

### Expected Scope
- Validated workflow state.
- Structured output validation.
- Tool permission checks.
- Exact approval parameter binding.
- External execution verification.
- Uncertain-outcome reconciliation.

### Related Decisions
- `ADR-005`
- `ADR-009`
- `ADR-010`

---

## [0.9.0] — Reliability and MVP Validation

<text color="secondary" size="sm">Planned milestone — not yet released</text>

### Added
- Production-oriented observability.
- Critical workflow regression tests.
- Security validation.
- Background job recovery verification.
- Performance baselines.
- Backup and recovery validation.
- MVP end-to-end test coverage.

### Changed
- Critical workflows are evaluated against formal acceptance criteria.
- Deployment and operational procedures are validated.

### Expected Scope
- Error monitoring.
- Structured logging.
- Distributed tracing where selected.
- AI evaluation regression.
- Integration failure handling.
- Release readiness review.

---

## [1.0.0] — ActFlow MVP

<text color="secondary" size="sm">Planned milestone — target Q1 2027</text>

### Expected Scope

- Independent Daily Workspace and General Assistant.
- Persistent business memory.
- Daily operational intelligence.
- Task and commitment management.
- Gmail intelligence.
- Google Calendar and meeting intelligence.
- AI workflow orchestration.
- Controlled external actions within the approved MVP scope.
- User-controlled memory.
- Security and authorization enforcement.
- Operational observability.
- Validated production deployment.

### Release Conditions

The release must satisfy the mandatory gates in `ACCEPTANCE_CRITERIA.md`.

No planned milestone should be represented as a released version until the implementation has been completed and verified.

# 7. Breaking Change Documentation

Any breaking change must include:

- Affected feature or API.
- Reason for the change.
- Previous behavior.
- New behavior.
- Affected clients or integrations.
- Database migration requirements.
- Compatibility considerations.
- Required user or operator action.

Breaking changes must be communicated before deployment where they affect existing users or integrations.

# 8. Database and Migration Changelog

Database changes should be recorded when they materially affect:

- Table structure.
- Column definitions.
- Constraints.
- Relationships.
- Indexes.
- Memory records.
- Conversation persistence.
- External action records.
- Background job state.

Each significant database entry should reference the corresponding migration identifier and describe:

- Schema change.
- Data migration requirement.
- Compatibility impact.
- Rollback considerations.

Migration files remain the authoritative executable history of database schema changes.

# 9. AI and Model Change Documentation

Changes to AI behavior must be recorded when they affect:

- Model provider.
- Model selection.
- Model routing.
- System prompts.
- Agent responsibilities.
- Workflow structure.
- Memory retrieval.
- Tool definitions.
- Guardrails.
- Evaluation datasets.
- Evaluation metrics.

For significant AI changes, record:

- Previous configuration.
- New configuration.
- Reason for the change.
- Expected behavioral impact.
- Evaluation evidence.
- Regression findings.
- Related decision IDs.

Model or prompt changes must not be considered successful solely because generated responses appear better in a small number of manual examples.

# 10. Security Change Documentation

Security-related changes must be recorded with sufficient detail to establish what protection changed.

Examples:

- Authorization improvements.
- Workspace isolation fixes.
- OAuth token protection.
- Approval validation.
- Prompt injection defenses.
- Tool permission changes.
- Audit logging.
- Sensitive data redaction.
- Dependency security updates.

Avoid publishing secrets, exploitable implementation details, or sensitive vulnerability information in the public changelog.

# 11. Changelog Maintenance Workflow

Whenever a meaningful change is completed:

1. Identify the affected feature or system component.
2. Determine the appropriate change category.
3. Write a concise description of the change.
4. Explain user-visible or operational impact.
5. Reference relevant task IDs.
6. Reference relevant decision IDs when applicable.
7. Add migration or breaking-change information if required.
8. Place unreleased changes under `[Unreleased]`.
9. Move verified changes into the appropriate release entry when releasing.
10. Confirm that the entry accurately describes the shipped behavior.

# 12. Changelog Quality Rules

A valid changelog entry must:

- Describe an actual change or clearly identify itself as planned.
- Avoid claiming unfinished features are complete.
- Avoid vague descriptions.
- Identify important compatibility effects.
- Reference related migrations where applicable.
- Reference relevant architecture decisions where applicable.
- Avoid exposing sensitive implementation details.
- Remain understandable without reading commit history.

# 13. Relationship with Other Documents

| Document | Relationship |
|---|---|
| `PRD.md` | Records implementation changes to product requirements |
| `MVP_SCOPE.md` | Records changes to MVP inclusion and exclusion |
| `ARCHITECTURE.md` | Records architectural evolution |
| `DATABASE_SCHEMA.md` | Records significant data-model changes |
| `API_SPECIFICATION.md` | Records API behavior changes |
| `MEMORY_ARCHITECTURE.md` | Records memory-system changes |
| `GUARDRAILS.md` | Records safety and authorization changes |
| `EVALUATION.md` | Records AI evaluation changes |
| `OBSERVABILITY.md` | Records monitoring and tracing changes |
| `DECISIONS.md` | Records why important changes were selected |
| `TASKS.md` | Tracks implementation work |
| `ACCEPTANCE_CRITERIA.md` | Defines how changes are verified |

---

# 14. Final Maintenance Rule

The changelog must describe what ActFlow actually becomes over time.

Planned milestones are useful for development planning, but they must never be confused with completed implementation or released functionality.

**Every meaningful release should have a traceable relationship between its implementation tasks, architectural decisions, acceptance evidence, and changelog entry.**

**Document Status:** Initial Changelog Structure  
**Release Status:** No release is declared by this document.