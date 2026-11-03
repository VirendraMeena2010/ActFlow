# MVP_SCOPE.md

# ActFlow — MVP Scope Definition

**Document:** MVP Scope  
**Version:** 1.0  
**Product:** ActFlow  
**Target Release:** Q1 2027  
**Status:** Product scope definition

---

## 1. Purpose

This document defines the Minimum Viable Product (MVP) of ActFlow.

Its purpose is to establish:

- What functionality must exist in the first release.
- What functionality can be simplified for the MVP.
- What functionality must be deferred.
- Which integrations are permitted.
- Which user journeys must work end to end.
- What constitutes a successful MVP release.
- What engineering work must not be started prematurely.

The MVP is not intended to be a complete executive operating system.

It is intended to prove that a founder can use ActFlow to understand their business day, manage operational context, prepare for meetings, and execute selected email and calendar actions with AI assistance and human approval.

---

## 2. MVP Objective

### 2.1 Primary objective

Build a functional AI-powered executive assistant that connects to a founder's Gmail and Google Calendar, maintains persistent business context, and provides two distinct conversational environments:

1. Daily Workspace — for date-specific operational work.
2. General Assistant — for persistent, date-independent strategic conversations.

Both environments can access shared business records and memory without automatically sharing conversation histories.

### 2.2 Core product hypothesis

Founders lose time and operational clarity because business information is distributed across email, calendar events, tasks, commitments, and separate conversations.

ActFlow should reduce this fragmentation by bringing relevant information into one context-aware workspace.

### 2.3 What the MVP must demonstrate

A user should be able to:

- Connect Gmail and Google Calendar.
- Open a Daily Workspace for a particular date.
- Understand their schedule and important operational information.
- Receive an AI-generated Morning Briefing.
- Prepare for upcoming meetings.
- Create and continue daily conversations.
- Start separate General Assistant conversations.
- Retrieve shared business context from either environment.
- Generate email drafts based on relevant context.
- Review and approve external actions.
- Verify that approved actions were executed.
- Inspect an audit trail of executed actions.

---

## 3. Target User and Operating Assumptions

### 3.1 Initial target user

The MVP targets an individual business operator, primarily:

- Solo founders.
- Startup CEOs.
- Independent consultants.
- Managing partners.
- Boutique agency owners.

### 3.2 Initial operating model

| Area | MVP assumption |
|---|---|
| Workspace | One founder workspace |
| Primary user | One founder |
| Authentication | Individual account |
| Email provider | Gmail / Google Workspace |
| Calendar provider | Google Calendar |
| Language | English-first |
| Timezone | User-configured timezone |
| AI interaction | Text-based |
| Deployment | Web application |
| Architecture | Modular monolith |
| Execution model | Human-approved external actions |

### 3.3 Explicit limitations

The MVP does not need to support:

- Multiple employees sharing one workspace.
- Complex organizational hierarchies.
- Team-level permission management.
- Multiple email providers.
- Multiple calendar providers.
- Enterprise administration.

These capabilities may be considered after the initial product has been validated.

---

## 4. MVP Feature Classification

Features are classified into three categories.

| Priority | Meaning |
|---|---|
| P0 — Must-have | Required for the MVP to be considered functional |
| P1 — Next phase | Valuable, but not required for the first release |
| P2 — Later | Deferred until the core product is validated |

A feature appearing in the original functional requirements matrix does not automatically mean every advanced version of that feature belongs in the MVP.

---

## 5. P0 — Must-Have Features

### 5.1 Authentication and workspace setup

The user must be able to:

- Create an account.
- Authenticate securely.
- Complete initial workspace setup.
- Configure their timezone.
- Connect Google services.
- View connection status.
- Disconnect an integration.

**Acceptance condition:** A user can sign in and reach an initialized ActFlow workspace.

### 5.2 Gmail integration

Required capabilities:

- Google OAuth authorization.
- Gmail account connection.
- Email synchronization.
- Email thread retrieval.
- Relevant email metadata extraction.
- Email categorization.
- Email summaries.
- Identification of emails requiring founder attention.

Initial email categories:

1. Awaiting Founder Action.
2. Awaiting External Action.
3. Informational.

The system should retain enough source information to connect an AI-generated insight to its original email.

**Acceptance condition:** The Daily Workspace can display synchronized and categorized email information.

### 5.3 Google Calendar integration

Required capabilities:

- Google OAuth authorization.
- Calendar connection.
- Event synchronization.
- Daily event retrieval.
- Event details and participant information.
- Upcoming meeting visibility.
- Basic scheduling conflict identification.

**Acceptance condition:** The Daily Workspace displays the user's relevant calendar events for the selected date.

### 5.4 Daily Workspace

The application must initialize a Daily Workspace for each user and local calendar date.

Required capabilities:

- Date-based workspace initialization.
- Manual date navigation.
- Daily schedule display.
- Important email visibility.
- Task and commitment visibility.
- Pending approval visibility.
- Daily conversation access.

The workspace should be recoverable when the user revisits a previously initialized date.

**Acceptance condition:** The user can navigate between dates and access the corresponding daily operational context.

### 5.5 Daily conversations

The Daily Workspace must support:

**System-initialized conversations:**

- Morning Briefing.
- Meeting Preparation.

**User-created conversations:**

- Additional discussions associated with the selected date.
- Persistent conversation history.
- Contextual access to the selected day's operational information.

System-initialized conversations should be created according to the relevant product triggers.

**Important boundary:** A Daily conversation belongs to its date-bound environment. It must not automatically become a General Assistant conversation.

### 5.6 General Assistant

The General Assistant must support:

- User-created conversations.
- Persistent conversation history.
- Topic-based discussions.
- Date-independent conversations.
- Retrieval of relevant shared business memory.
- Access to relevant operational records when needed.

Example topics:

- Product strategy.
- Fundraising.
- Hiring.
- Business planning.
- Architecture decisions.

The General Assistant must not automatically create system conversations.

**Acceptance condition:** A user can continue a strategic discussion independently of the currently selected Daily Workspace date.

### 5.7 Shared business memory

Both conversational environments must be able to retrieve relevant shared business context.

The MVP must support the core memory hierarchy:

1. Founder Profile.
2. Business Knowledge.
3. Recent Operations.
4. Ephemeral Context.

The implementation should distinguish persistent business records from conversation transcripts.

Required capabilities:

- Store business context.
- Retrieve relevant context.
- Associate context with appropriate users and workspaces.
- Update or supersede existing information where supported.
- Preserve source references where available.

**Important:** Shared memory does not mean shared conversation history.

Daily Workspace conversations and General Assistant conversations remain separate.

### 5.8 Tasks and commitments

The product must distinguish between:

**Task:** A discrete piece of work that needs to be completed.

**Commitment:** An obligation or promise made by the founder or another party.

A commitment may require multiple tasks to fulfill.

P0 should include the ability to represent, retrieve, and manage the core task and commitment records.

The exact scope of automated commitment extraction remains an open product decision. See Section 8.

### 5.9 Meeting preparation

The system must support meeting preparation conversations.

Required capabilities:

- Identify upcoming meetings.
- Retrieve event information.
- Identify participants where possible.
- Retrieve relevant historical context.
- Present useful preparation information.
- Create a Meeting Preparation conversation.

The system should use relevant emails and business memory to provide context.

**Acceptance condition:** A user can open an upcoming meeting and receive a contextual preparation experience.

### 5.10 Email intelligence and drafting

Required capabilities:

- Retrieve relevant email context.
- Summarize email threads.
- Identify the relevant communication context.
- Generate email drafts.
- Present drafts for user review.

The AI must not send a generated email automatically.

### 5.11 Approval-gated execution

The MVP must implement a human approval boundary for external actions.

At minimum, email sending must require explicit user approval.

The approval interface must show:

- Action being performed.
- Intended recipient or target.
- Complete proposed content or payload.
- Relevant consequences.
- Approval or rejection controls.

After approval:

- Execute the authorized action.
- Record the execution result.
- Store an audit entry.
- Make failures visible to the user.

The AI agent cannot approve its own proposed actions.

### 5.12 Execution audit trail

The system must maintain an append-only record of external actions.

The audit trail should include:

- User identity.
- Action type.
- Target resource.
- Proposed action details.
- Approval information.
- Execution status.
- Timestamp.
- Error information where applicable.

**Acceptance condition:** A user can inspect whether an approved action was executed successfully.

---

## 6. Supporting MVP Requirements

These capabilities support the P0 experience and should be implemented at the level necessary for reliable operation.

### 6.1 Background processing

Use background processing for operations that should not block the main user experience.

Examples:

- Email synchronization.
- Calendar synchronization.
- Scheduled briefing generation.
- Meeting preparation triggers.
- Other scheduled workflows.

### 6.2 Scheduled workflows

The initial scheduling model includes:

| Workflow | Intended schedule |
|---|---|
| Morning Briefing | 8:00 AM |
| Meeting Preparation | 30 minutes before meeting |
| EOD Review | 5:30 PM |
| Weekly Retrospective | Friday, 5:00 PM |

All schedules use the user's configured timezone.

The original PRD includes these workflows, but their exact implementation priority should be checked against the P0/P1 functional requirements matrix before expanding their scope.

### 6.3 Notifications

Provide the minimum notification behavior required to make important operational information visible.

Examples:

- Pending approvals.
- Relevant urgent email updates.
- Upcoming meeting preparation.
- Integration connection failures.

Do not build a complex notification platform for the MVP.

### 6.4 Error handling

The application must handle:

- Expired Google authorization.
- Integration failures.
- Synchronization errors.
- LLM failures.
- Background job failures.
- Failed external actions.
- Missing or incomplete context.

Errors must be observable and communicated appropriately.

---

## 7. MVP Screens and Pages

The initial application should remain focused.

### 7.1 Authentication

Responsibilities:

- Sign-in.
- Account creation.
- Authentication state.
- Secure session handling.

### 7.2 Onboarding and integrations

Responsibilities:

- Workspace setup.
- Timezone configuration.
- Gmail connection.
- Google Calendar connection.
- Integration status.

### 7.3 Daily Workspace

Responsibilities:

- Selected date.
- Daily cockpit.
- Schedule.
- Important emails.
- Tasks and commitments.
- Pending approvals.
- Daily conversations.

### 7.4 Conversation interface

Responsibilities:

- Display conversation history.
- Send messages.
- Stream or display AI responses.
- Show relevant references and context.
- Support Daily and General Assistant environments.

The two environments must remain visually and logically distinguishable.

### 7.5 General Assistant

Responsibilities:

- Display persistent strategic conversations.
- Create new conversations.
- Continue previous conversations.
- Retrieve shared business context.

### 7.6 Approval interface

Responsibilities:

- Display pending actions.
- Show the complete action payload.
- Allow approval or rejection.
- Display execution results.

### 7.7 Basic settings

Responsibilities:

- User preferences.
- Timezone.
- Integration status.
- Account settings.

A comprehensive administration panel is not required.

---

## 8. Important Scope Decision: Commitment Extraction

The original product requirements contain an ambiguity:

- Commitment tracking appears as a P0 requirement.
- Automated commitment extraction from communications also appears outside or deferred from the initial MVP boundaries.

These are different capabilities and must not be treated as one feature.

### 8.1 Scope separation

| Capability | MVP interpretation |
|---|---|
| Store commitment records | P0 |
| Retrieve commitment records | P0 |
| Display commitments in Daily Workspace | P0 |
| User-created commitments | Include in P0 |
| Update commitment status | Core management capability |
| Extract commitments from user conversations | Requires explicit scope confirmation |
| Automatically extract commitments from Gmail | Do not assume P0 |
| Automatically extract commitments from calendar events | Do not assume P0 |

### 8.2 Recommended MVP boundary

For the initial implementation:

- Support manually created commitments.
- Support commitment retrieval and management.
- Preserve the data model for future automated extraction.
- Do not build a complex autonomous commitment extraction pipeline until the product decision is confirmed.

This is a recommendation, not a confirmed change to the original PRD.

### 8.3 Decision required

Before implementing automated extraction, confirm:

1. Whether user conversation extraction belongs in P0.
2. Whether Gmail-based extraction belongs in P0 or P1.
3. Whether calendar-derived commitments are required in the MVP.

Until these decisions are made, implementation should not silently assume that every extraction workflow is required.

---

## 9. Integration Scope

### 9.1 Included integrations

| Integration | MVP status |
|---|---|
| Gmail API | Required |
| Google Calendar API | Required |
| LLM provider | Required |
| PostgreSQL | Required |
| Redis | Supporting infrastructure |
| Observability | Required at a practical MVP level |

### 9.2 Excluded integrations

Do not implement these in the MVP:

- Slack.
- Notion.
- Linear.
- HubSpot.
- Microsoft 365.
- Other calendar providers.
- Other email providers.

The initial product should validate its core experience using Google's ecosystem.

---

## 10. Action Trust and Permission Model

All AI-driven actions must follow a clear trust model.

### Tier 1 — Safe Analysis

The system may perform these operations autonomously:

- Read synchronized information.
- Summarize emails.
- Analyze calendar events.
- Retrieve memory.
- Generate briefings.
- Prepare meeting context.
- Identify possible tasks and commitments.

### Tier 2 — Proposed State

The system may prepare proposals, but these remain unexecuted:

- Email drafts.
- Proposed tasks.
- Suggested calendar slots.
- Proposed operational updates.

### Tier 3 — External Action

Explicit approval is required before:

- Sending an email.
- Creating a calendar event.
- Modifying a calendar event.
- Deleting external resources.

The exact external actions enabled in the MVP must remain limited to the approved feature scope.

The approval mechanism must be enforced by the backend, not merely by hiding or disabling frontend controls.

---

## 11. Non-Functional Requirements

### 11.1 Performance targets

| Metric | Target |
|---|---:|
| Daily cockpit load | Under 800 ms |
| Chat time to first token | Under 1.2 seconds |
| Email synchronization | Incremental |
| Heavy processing | Asynchronous |

These are target values, not claims of achieved performance.

### 11.2 Security

Required security considerations:

- Secure authentication.
- OAuth token encryption at rest.
- AES-256-GCM for OAuth token encryption.
- User and workspace data isolation.
- PostgreSQL Row-Level Security where applicable.
- Secure integration token handling.
- Backend authorization checks.
- Explicit approval before external execution.
- Append-only execution audit records.

### 11.3 Privacy and deletion

The system must provide an account deletion process.

The original PRD specifies that associated tokens, emails, and memories should be purged within 24 hours.

This requirement must be considered in the data lifecycle and integration design.

### 11.4 Observability

The MVP must provide enough observability to investigate:

- Agent workflow execution.
- LLM requests.
- Tool calls.
- Background jobs.
- Integration errors.
- External action execution.
- Latency and failures.

A complete enterprise observability platform is unnecessary.

---

## 12. Architecture Constraints

The MVP should use a modular monolith.

Expected technology choices:

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Tailwind CSS |
| Backend | FastAPI, Python 3.11+ |
| Agent orchestration | LangGraph |
| Database | PostgreSQL 16 |
| Vector search | pgvector |
| Cache and shared state | Redis |
| Background jobs | Celery or ARQ |
| Email integration | Gmail API |
| Calendar integration | Google Calendar API |
| Observability | Langfuse and structured JSON logs |

### 12.1 Architectural boundaries

The implementation should separate major responsibilities into logical modules:

- Authentication.
- Workspace management.
- Integrations.
- Email intelligence.
- Calendar intelligence.
- Daily Workspace.
- Conversations.
- Memory.
- Tasks and commitments.
- Agent workflows.
- Approval management.
- Action execution.
- Audit logging.
- Background jobs.

### 12.2 What not to build

Do not introduce the following without a demonstrated need:

- Microservices.
- Kubernetes infrastructure.
- Complex multi-agent orchestration.
- A custom distributed event platform.
- Multiple databases for separate domains.
- A custom workflow engine.
- A custom LLM gateway.
- A complex plugin marketplace.

The architecture should be extensible, but the first release should remain operationally simple.

---

## 13. Critical MVP User Journeys

The following journeys define the essential end-to-end product behavior.

### Journey 1 — First-time onboarding

1. User creates an account.
2. User completes workspace setup.
3. User configures timezone.
4. User connects Gmail.
5. User connects Google Calendar.
6. System verifies integration status.
7. System initializes the workspace.

**Success:** The user reaches a working Daily Workspace with connected Google services.

### Journey 2 — Daily operations

1. User opens the Daily Workspace.
2. System loads the selected date.
3. Schedule is displayed.
4. Important emails are displayed.
5. Tasks and commitments are displayed.
6. Pending approvals are visible.
7. User can navigate to another date.

**Success:** The user can understand the day's operational context from one workspace.

### Journey 3 — Morning Briefing

1. The scheduled trigger runs.
2. System retrieves relevant daily information.
3. System analyzes schedule and important emails.
4. System retrieves relevant business memory.
5. System generates a briefing.
6. A Morning Briefing conversation is created or updated according to the product's conversation lifecycle.
7. User reviews the briefing.

**Success:** The user receives a useful, date-specific operational briefing.

### Journey 4 — Meeting Preparation

1. System identifies an upcoming meeting.
2. The meeting preparation trigger runs.
3. System retrieves event details.
4. System identifies participants where possible.
5. System retrieves relevant email and business context.
6. System generates preparation information.
7. A Meeting Preparation conversation becomes available.
8. User reviews the context.

**Success:** The user can prepare for a meeting using relevant business information.

### Journey 5 — Daily conversation

1. User opens a selected date.
2. User creates a new Daily conversation.
3. User discusses an operational topic.
4. System retrieves relevant daily and shared business context.
5. Conversation is persisted.
6. User can return to it later.

**Success:** The conversation remains associated with its Daily Workspace date.

### Journey 6 — General Assistant conversation

1. User opens General Assistant.
2. User creates a strategic conversation.
3. User discusses a persistent business topic.
4. System retrieves relevant shared memory.
5. Conversation is saved independently.
6. User can continue it later.

**Success:** The strategic conversation remains independent of Daily Workspace conversations.

### Journey 7 — Shared business context

1. User creates or updates a business record in a supported workflow.
2. The record is stored in shared business data.
3. User opens another conversational environment.
4. System retrieves the relevant record.
5. The response uses that context.

**Success:** Both environments can use shared business records without merging their conversation histories.

### Journey 8 — Email drafting and approval

1. User requests an email draft.
2. System retrieves relevant email and business context.
3. System generates a draft.
4. User reviews the recipient and content.
5. User approves or rejects the proposed action.
6. If approved, backend executes the authorized action.
7. Execution result is recorded.
8. User can inspect the audit record.

**Success:** An external email action is only performed after explicit approval.

---

## 14. P1 — Deferred Features

The following capabilities should be considered for the next development phase.

- Daily briefing worker enhancements.
- End-of-day review automation.
- Gmail webhook-based synchronization.
- Conversation search.
- Memory management UI.
- Advanced notification behavior.
- More sophisticated commitment extraction.
- Improved operational analytics.

The exact release order should be determined by pilot feedback and implementation dependencies.

---

## 15. P2 — Later Features

These features are outside the first release:

- Weekly executive reports.
- Custom routine builder.
- Multi-user workspaces.
- Delegation hierarchies.
- Team administration.
- Additional SaaS integrations.
- Microsoft 365 support.
- Real-time audio.
- Call transcription.
- Autonomous browser automation.
- Self-hosted LLM infrastructure.
- Mobile applications.

---

## 16. Explicit Anti-Scope

The following rules prevent unnecessary expansion during MVP development.

### Do not build:

1. A full enterprise productivity suite.
2. A multi-tenant team collaboration platform.
3. A universal integration platform.
4. A fully autonomous executive agent.
5. A complex multi-agent architecture without a concrete need.
6. A custom LLM provider infrastructure.
7. A large analytics dashboard.
8. A custom workflow automation builder.
9. An advanced memory administration product.
10. A mobile application.
11. A real-time voice assistant.
12. A generalized browser automation system.

### Engineering rule

If a proposed feature does not directly support one of the critical MVP user journeys, it should not automatically enter the first-release scope.

Record it for later evaluation instead.

---

## 17. MVP Acceptance Checklist

The MVP is considered functionally complete only when the following conditions are satisfied.

### Account and integrations

- [ ] User can create an account and sign in.
- [ ] User can configure timezone.
- [ ] User can connect Gmail.
- [ ] User can connect Google Calendar.
- [ ] Integration status is visible.
- [ ] Integration failures are handled.

### Daily Workspace

- [ ] A Daily Workspace is initialized for a date.
- [ ] User can navigate between dates.
- [ ] Daily schedule is visible.
- [ ] Important emails are visible.
- [ ] Tasks and commitments are accessible.
- [ ] Pending approvals are visible.

### Conversations

- [ ] Morning Briefing conversation is supported.
- [ ] Meeting Preparation conversation is supported.
- [ ] User can create Daily conversations.
- [ ] User can create General Assistant conversations.
- [ ] Conversation history persists.
- [ ] Daily and General conversations remain separate.
- [ ] Both environments can retrieve shared business context.

### Intelligence

- [ ] Email threads can be summarized.
- [ ] Emails can be categorized.
- [ ] Meeting context can be retrieved.
- [ ] Meeting preparation can be generated.
- [ ] Shared business memory can be retrieved.
- [ ] Tasks and commitments can be managed.

### Execution

- [ ] Email drafts can be generated.
- [ ] Approval interface displays the complete proposed action.
- [ ] External execution requires explicit approval.
- [ ] Approved actions execute through the backend.
- [ ] Execution failures are visible.
- [ ] Action audit records are persisted.

### Security and reliability

- [ ] User data is isolated.
- [ ] OAuth tokens are encrypted at rest.
- [ ] Backend authorization is enforced.
- [ ] External actions cannot self-approve.
- [ ] Important workflows are observable.
- [ ] Account deletion and data purge are supported according to the defined policy.

---

## 18. Definition of Done

A feature is not complete merely because its UI exists or its API returns a successful response.

A P0 feature is complete when:

1. Its user-facing behavior is implemented.
2. Its backend business logic is implemented.
3. Required data is persisted correctly.
4. Authorization and ownership checks are enforced.
5. Relevant error conditions are handled.
6. Relevant logs and traces are available.
7. Its acceptance conditions are verified.
8. It works with the actual integrated product flow.

For external actions, completion also requires:

- Approval enforcement.
- Execution verification.
- Audit persistence.

---

## 19. Key Risks and Dependencies

| Risk | Potential impact | Required response |
|---|---|---|
| Google OAuth complexity | Integration delays | Validate OAuth early |
| Gmail synchronization | Incomplete email context | Implement incremental synchronization |
| Calendar synchronization | Incorrect daily schedule | Validate event handling |
| Poor memory retrieval | Irrelevant AI responses | Test retrieval quality |
| Agent hallucinations | Incorrect operational decisions | Use structured outputs and source context |
| Duplicate background jobs | Duplicate briefings or actions | Design idempotent workflows |
| Unauthorized execution | External side effects | Enforce backend approval checks |
| Slow LLM responses | Poor user experience | Use asynchronous processing and latency monitoring |
| Scope expansion | Delayed release | Enforce P0/P1/P2 boundaries |

---

## 20. Open Product Decisions

The following decisions must be resolved before the relevant implementation begins.

| Decision | Current status |
|---|---|
| Automated commitment extraction from conversations | Open |
| Automated Gmail commitment extraction in MVP | Open |
| Calendar-derived commitment extraction in MVP | Open |
| Exact EOD Review priority | Confirm against P0/P1 matrix |
| Exact Weekly Retrospective priority | Confirm against P0/P1 matrix |
| Detailed notification delivery behavior | To be finalized |
| Conversation lifecycle for recurring system briefings | To be specified |

Open decisions should be recorded in the project decision log rather than silently resolved by the implementation team.

---

## 21. Release Strategy

The MVP should be developed and validated in progressive stages.

### Stage 1 — Foundation

- Authentication.
- Workspace provisioning.
- Database foundation.
- Gmail OAuth.
- Calendar OAuth.

### Stage 2 — Operational workspace

- Daily Workspace initialization.
- Calendar cockpit.
- Email cockpit.
- Basic task and commitment records.

### Stage 3 — AI and memory

- Conversation infrastructure.
- General Assistant.
- Daily conversations.
- Shared business memory.
- Morning Briefing.
- Meeting Preparation.

### Stage 4 — Controlled execution

- Email drafting.
- Approval management.
- Email execution.
- Action audit trail.

### Stage 5 — Validation and hardening

- End-to-end testing.
- Integration failure handling.
- Security validation.
- Performance measurement.
- Pilot feedback.
- Release readiness.

This sequence is a development organization of the existing MVP scope, not a change to the product's feature requirements.

---

## 22. Final MVP Definition

ActFlow MVP is a web-based AI executive assistant for an individual founder.

It connects Gmail and Google Calendar, provides a date-bound Daily Workspace and an independent General Assistant, maintains shared business memory, supports meeting preparation and operational context retrieval, and enables email drafting with explicit human approval before external execution.

The first release should prove five things:

1. **Context:** ActFlow can understand relevant business information.
2. **Continuity:** It can preserve useful context across sessions.
3. **Organization:** It can organize the founder's day.
4. **Intelligence:** It can generate useful briefings and meeting preparation.
5. **Controlled execution:** It can prepare actions and execute them only after approval.

Anything beyond these objectives should be evaluated against the product roadmap rather than added automatically to the MVP.

---

**End of MVP Scope Definition**