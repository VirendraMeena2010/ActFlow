# ActFlow — Product Requirements Document (PRD)

**Version:** 1.0  
**Product:** ActFlow  
**Category:** AI-Powered Executive Assistant  
**Target Release:** Q1 2027  
**Primary Integrations:** Gmail API and Google Calendar API  
**Architecture:** Modular Monolith + LangGraph  
**Execution Model:** Approval-Gated Autonomous Agent

---

# 1. Product Vision

## 1.1 What is ActFlow?

ActFlow is a personal AI executive assistant designed to reduce administrative overhead for founders, startup CEOs, business leaders, and independent consultants.

It connects with Gmail and Google Calendar to continuously understand ongoing discussions, scheduled meetings, business decisions, tasks, and commitments.

Unlike traditional chatbots that wait for instructions and operate within isolated conversations, ActFlow maintains persistent business context and proactively prepares information and operational workflows.

ActFlow combines six core capabilities:

1. **AI-Powered Email Intelligence:** Email thread summarization, importance scoring, categorization, and proactive response drafting.
2. **Calendar and Meeting Management:** Calendar understanding, conflict detection, participant context retrieval, and meeting preparation.
3. **Daily Planning and Prioritization:** Daily briefings, priority identification, task organization, and end-of-day reviews.
4. **Task and Commitment Tracking:** Identification of explicit and implicit commitments from conversations and tracking them through resolution.
5. **Persistent Business Memory:** Long-term contextual understanding of business entities, stakeholders, decisions, and preferences.
6. **Controlled Execution:** Human approval before consequential external actions.

### Product Promise

"Your business day, understood and organized by AI."

## 1.2 Product Positioning

| Attribute | Specification |
|---|---|
| Product Category | Autonomous AI Executive Assistant and Daily Workspace |
| Primary Users | Solo Founders, Startup CEOs, Managing Partners, Independent Consultants |
| Initial Environment | Individual Founder Workspace (Web Desktop) |
| Initial Integrations | Gmail and Google Calendar |
| Primary Interface | Structured Visual Workspace + Persistent Chat |
| Operating Model | Event-driven, Scheduled, User-initiated |
| Intelligence Engine | Shared Business Context and Entity Memory |
| Execution Safety | Human-in-the-loop approval |

## 1.3 Core Product Promise

ActFlow continuously answers four questions for the founder:

**1. Status:** What is happening in my business right now?

**2. Attention:** What specific items genuinely require my focus?

**3. Priority:** What should I execute next, and in what order?

**4. Delegation:** Can ActFlow handle routine operational work for me?

---

# 2. Problem Statement

## 2.1 The Operational Overhead Problem

Business leaders manage operational context across multiple disconnected tools:

- Gmail for client communications.
- Google Calendar for meetings and schedules.
- Personal notes for strategic thoughts.
- Task managers for pending actions.
- External communication tools for discussions.

This fragmentation creates unnecessary cognitive overhead.

Founders must repeatedly remember who said what, what was promised, when something is due, and which historical information is relevant to an upcoming meeting.

## 2.2 Major Pain Points

| Pain Point | Manifestation | Consequence |
|---|---|---|
| Information Fragmentation | Emails, events, and tasks exist in separate tools | Context switching and lost connections |
| Inbox Overload | Important emails mixed with notifications | Delayed responses and missed opportunities |
| Manual Prioritization | Manually reviewing numerous emails and tasks | High cognitive load |
| Superficial Meeting Preparation | Historical discussions are rarely reviewed | Unprepared meetings |
| Forgotten Commitments | Promises remain untracked | Missed deadlines and damaged relationships |
| Amnesic AI Assistants | AI conversations lose continuity | Repeated explanation of business context |
| Reactive Workflows | Assistants wait for prompts | Missed proactive opportunities |
| Incomplete Execution | AI produces drafts but does not complete approved workflows | Manual operational effort |

## 2.3 Why Existing AI Chatbots Fail

Traditional chatbots operate within individual conversation sessions.

For example, when a founder says:

"I will send the term sheet revision to Sarah after our 3 PM call."

A conventional chatbot may respond but does not necessarily:

- Identify Sarah as a stakeholder.
- Associate the commitment with the 3 PM meeting.
- Store the commitment in persistent business memory.
- Track whether the commitment has been fulfilled.
- Prepare a follow-up draft after the meeting.

**ActFlow Principle:** An executive assistant should understand commitments, connect related events, prepare relevant artifacts, and present consequential actions for approval.

---

# 3. Target Users and Ideal Customer Profile

## 3.1 Primary User Segments

### A. Startup Founders and CEOs

Primary ICP.

Characteristics:

- Teams of approximately 1–25 people.
- Manage investors, prospective employees, and enterprise clients.
- Operate without dedicated administrative staff.
- Have overloaded inboxes and calendars.

### B. Independent Strategic Consultants

Characteristics:

- Manage approximately 3–8 clients.
- Handle multiple deliverables simultaneously.
- Depend on accurate follow-ups, scheduling, and proposal generation.

### C. Boutique Agency Owners

Characteristics:

- Handle sales calls and account management.
- Manage internal delivery.
- Need centralized briefings and customer-request tracking.

### D. Busy Executives and Department Heads

Characteristics:

- Manage back-to-back meetings.
- Need contextual meeting preparation.
- Require fast, accurate follow-up drafting.

## 3.2 Excluded Segments for v1

- Large enterprises requiring advanced organizational identity, compliance, and approval hierarchies.
- Casual consumers without complex business workflows.
- Multi-app environments requiring integrations beyond Google Workspace.

### Excluded Integrations

- Jira
- Linear
- Asana
- Notion
- WhatsApp
- Slack
- Microsoft 365

---

# 4. Core Product Architecture and User Experience

ActFlow provides two separate conversational environments connected through a shared intelligence and business memory layer.

## 4.1 Daily Workspace (Date-Bound)

**Purpose:** Daily execution and operational management.

Every calendar date has a dedicated workspace.

It contains:

### Visual Overview

- Daily schedule and timeline.
- Priority radar.
- Pending email summaries.
- Active tasks.
- Outstanding commitments.
- Pending approvals.

### System-Initialized Conversations

Automatically created through system triggers.

Examples:

- Morning Briefing.
- Client Meeting Preparation.
- Important operational alerts.

### User-Initiated Daily Conversations

Users can create conversations for tasks related to the selected day.

Examples:

- Afternoon prioritization.
- Organizing today's meetings.
- Reviewing pending client responses.

All conversations remain associated with their respective daily workspace.

## 4.2 General Assistant (Date-Independent)

**Purpose:** High-level thinking, strategic planning, and long-term continuity.

The General Assistant provides persistent topic-based conversations.

Examples:

- Product Roadmap and Architecture Strategy.
- Fundraising Strategy.
- Executive Hiring Criteria.
- Business Planning.

Capabilities:

- Persistent conversational history.
- Access to shared business context.
- Memory retrieval and updates.
- Reading daily operational information.
- Querying tasks and commitments.
- Draft preparation.

The General Assistant is exclusively user-initiated.

## 4.3 Separation and Shared Intelligence Rules

The two environments must remain independent in their conversational lifecycles.

| Feature | Daily Workspace | General Assistant |
|---|---|---|
| Organization | Calendar date | Topic/entity |
| Initiation | System and user | User only |
| Primary Purpose | Daily execution | Strategic thinking |
| Lifecycle | Date-bound | Long-lived |
| Conversation History | Archived by date | Persistent |
| Shared Data | Reads and writes | Reads and writes |

**Strict Architectural Rule:**

Conversations must never automatically cross boundaries.

A General Assistant conversation does not become a Daily Workspace conversation, and a Daily Workspace conversation does not become a General Assistant conversation.

Both environments communicate through shared database entities, tasks, commitments, and business memory.

---

# 5. Core Product Capabilities

## 5.1 Gmail Intelligence

ActFlow integrates with Gmail through user-authorized OAuth2.

Capabilities:

### Continuous Thread Ingestion

Retrieve:

- Email headers.
- Thread snippets.
- Message bodies.
- Participants.
- Thread metadata.

### Email Categorization

Every relevant email thread should be categorized into:

1. **Awaiting Founder Action:** The sender is waiting for a reply, draft, or deliverable.
2. **Awaiting External Action:** The founder has responded and the next action belongs to another party.
3. **Informational:** Updates, invoices, newsletters, and other messages that require no response.

### Commitment Recognition

Identify promises such as:

"I'll send the updated pricing by Friday."

### Safety-First Drafting

- Generate contextual responses.
- Include relevant source context.
- Store drafts in a pending approval queue.
- Never send emails without explicit approval.

## 5.2 Google Calendar and Meeting Intelligence

### Participant Graph Matching

Match meeting attendees against:

- Historical Gmail conversations.
- Existing business memory.
- Previous meeting information.

### Automated Meeting Briefings

Trigger 30 minutes before relevant external meetings.

The briefing includes:

- Meeting agenda.
- Participant information.
- Historical discussions.
- Previous decisions.
- Open commitments.
- Suggested talking points.

### Conflict Resolution

- Detect overlapping events.
- Evaluate relative importance.
- Suggest alternative scheduling options.

Calendar modifications require explicit approval.

## 5.3 Tasks vs. Commitments

ActFlow maintains a distinction between tasks and commitments.

| Attribute | Task | Commitment |
|---|---|---|
| Definition | Discrete operational action | Promise or obligation |
| Origin | User command or system suggestion | Email, meeting notes, or conversation |
| Relationship | Can fulfill a commitment | Can contain multiple related tasks |
| Example | Export ARR spreadsheet | Send cap table analysis to Mark by Wednesday |

A commitment represents the obligation, while tasks represent the work required to fulfill it.

## 5.4 Memory Hierarchy

ActFlow uses four memory levels.

### Level 1: Founder Profile

Examples:

- Working hours.
- Timezone.
- Communication preferences.
- VIP contacts.
- Decision-making preferences.

Lifetime: Permanent.

### Level 2: Business Knowledge

Examples:

- Product definitions.
- Active deals.
- Strategic initiatives.
- Partner organizations.

Lifetime: Long-term.

### Level 3: Recent Operations

Examples:

- Recent emails.
- Daily operational logs.
- Open conversation states.
- Intermediate drafts.

Lifetime: 7–14 days.

### Level 4: Ephemeral Context

Examples:

- Active session scratchpad.
- Single-turn tool calls.
- Temporary API responses.
- Working LLM context.

Lifetime: Active call.

---

# 6. Operating Model and Triggers

ActFlow operates through three trigger categories.

## 6.1 Event-Driven Triggers

Trigger examples:

- Incoming urgent email.
- Calendar rescheduling.
- Relevant external updates.

System behavior:

1. Receive event.
2. Identify relevant context.
3. Perform background processing.
4. Update the Daily Workspace.
5. Generate alerts when urgency thresholds are met.

## 6.2 Time-Scheduled Triggers

Default routines:

| Time | Routine | Behavior |
|---|---|---|
| 8:00 AM | Morning Briefing | Review schedule, priority emails, and unresolved commitments |
| T-30 minutes | Meeting Preparation | Retrieve attendee context and prepare briefing |
| 5:30 PM | End-of-Day Review | Compare planned and completed tasks |
| Friday 5:00 PM | Weekly Retrospective | Summarize completed deliverables and outstanding commitments |

## 6.3 User-Initiated Triggers

Triggered by direct conversational prompts.

Possible operations:

- Contextual information retrieval.
- Email search.
- Draft generation.
- Task management.
- Commitment queries.
- Explicit external action requests.

---

# 7. Functional Requirements

Priority definitions:

- P0: Must-have for v1 MVP.
- P1: Important post-MVP.
- P2: Future roadmap.

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | Onboarding and Workspace Setup | P0 |
| FR-02 | Gmail OAuth Connection | P0 |
| FR-03 | Google Calendar Connection | P0 |
| FR-04 | Daily Workspace Engine | P0 |
| FR-05 | System Conversations | P0 |
| FR-06 | User Daily Chats | P0 |
| FR-07 | General Assistant Chats | P0 |
| FR-08 | Persistent Conversation History | P0 |
| FR-09 | Shared Memory Store | P0 |
| FR-10 | Schedule Cockpit | P0 |
| FR-11 | Email Triage Pipeline | P0 |
| FR-12 | Commitment Tracking | P0 |
| FR-13 | Meeting Preparation Engine | P0 |
| FR-14 | Email Drafting | P0 |
| FR-15 | Event Modification | P0 |
| FR-16 | Execution Audit Log | P0 |
| FR-17 | Daily Briefing Worker | P1 |
| FR-18 | End-of-Day Review Worker | P1 |
| FR-19 | Gmail Webhook Synchronization | P1 |
| FR-20 | Conversation Search | P1 |
| FR-21 | Memory Management UI | P1 |
| FR-22 | Weekly Executive Report | P2 |
| FR-23 | Custom Routine Builder | P2 |

---

# 8. Security and Non-Functional Requirements

## 8.1 Security and Privacy

- Encrypt OAuth tokens at rest using AES-256-GCM.
- Use commercial LLM APIs with appropriate data privacy protections.
- Enforce tenant isolation through PostgreSQL Row Level Security.
- Support complete account deletion.
- Purge associated tokens, emails, and memories within 24 hours.

## 8.2 Performance

| Metric | Target |
|---|---|
| Workspace Cockpit Load | Below 800 ms |
| Chat Time to First Token | Below 1.2 seconds |
| Email Synchronization | Incremental |
| Heavy Background Processing | Asynchronous |

## 8.3 Three-Tier Action Trust Model

### Tier 1: Safe Analysis

Execution authority: Fully autonomous.

Examples:

- Read emails.
- Analyze schedules.
- Extract commitments.
- Generate briefings.

### Tier 2: Proposed State

Execution authority: Prepare and suggest.

Examples:

- Draft email responses.
- Stage tasks.
- Suggest calendar slots.

The user reviews the proposed artifacts.

### Tier 3: External Action

Execution authority: Explicit approval only.

Examples:

- Sending emails.
- Creating calendar events.
- Modifying calendar events.
- Deleting records.

Before execution, the UI must display the complete action payload, target, and consequences.

---

# 9. System Architecture and Technology Stack

ActFlow follows a modular monolith architecture with LangGraph-based agent workflows.

| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | React, TypeScript, Tailwind CSS | Workspace and conversational UI |
| Backend | FastAPI, Python 3.11+ | API, authentication and integrations |
| Agent Engine | LangGraph | Stateful agent workflows |
| Database | PostgreSQL 16 | Relational data |
| Vector Search | pgvector | Semantic memory retrieval |
| Worker Queue | Redis + Celery / ARQ | Background processing |
| Integrations | Gmail API and Google Calendar API | External data and actions |
| Observability | Langfuse + Structured JSON Logs | LLM tracing and application diagnostics |

## 9.1 Architectural Components

### Frontend

- Daily Workspace.
- General Assistant.
- Conversation interfaces.
- Schedule cockpit.
- Approval modals.

### Backend

- Authentication.
- OAuth token management.
- API endpoints.
- Approval engine.
- Background scheduling.

### AI Workflow Engine

- Email triage.
- Meeting preparation.
- Commitment extraction.
- Draft generation.
- Context retrieval.

### Data Layer

- PostgreSQL.
- pgvector.
- Redis.
- Gmail.
- Google Calendar.
- Langfuse.

---

# 10. Database and Data Model Requirements

The database must maintain independent entities for:

- Users.
- Daily Workspaces.
- Conversations.
- Commitments.
- Memories.
- Action Verifications.

The schema must support:

1. Independent conversation lifecycles.
2. Shared business memory.
3. Date-bound workspaces.
4. Persistent conversational history.
5. Commitment tracking.
6. Approval state management.
7. External action auditing.

The detailed database schema and relationships will be specified separately in `DATABASE_SCHEMA.md`.

---

# 11. MVP Scope and Boundaries

## 11.1 In-Scope Features

- Single-founder Google Workspace OAuth integration.
- Daily Workspace auto-instantiation.
- Manual date navigation.
- Morning Briefing conversations.
- Pre-Meeting Preparation conversations.
- General Assistant threads.
- Shared memory retrieval.
- Email draft generation.
- Approval-gated email execution.
- Append-only action audit trail.

## 11.2 Out-of-Scope Features

- Multi-tenant team workspaces.
- Delegation hierarchies.
- Slack, Notion, Linear, HubSpot integrations.
- Microsoft 365 integration.
- Real-time audio recording.
- Call transcription.
- Autonomous browser automation.
- Self-hosted LLMs.
- Mobile applications.

---

# 12. Implementation Roadmap

| Phase | Focus | Deliverables | Target |
|---|---|---|---|
| Phase 1 | Core Architecture | Database, FastAPI, React navigation, authentication scaffolding | Week 2 |
| Phase 2 | Google Integrations | OAuth, Gmail ingestion, Calendar sync, webhooks | Week 4 |
| Phase 3 | AI and Memory | LangGraph workflows, commitment parsing, pgvector | Week 6 |
| Phase 4 | Proactive Automation | Scheduled workers, meeting preparation, EOD workflows | Week 8 |
| Phase 5 | Execution Verification | Approval workflow, Gmail execution, audit logs | Week 10 |
| Phase 6 | Hardening and Pilot | Production testing with five active founders | Week 12 |

---

# 13. Evaluation Metrics

Initial product success targets:

| Metric | Target |
|---|---|
| Daily Briefing Read Rate | Greater than 65% |
| Commitment Precision | Greater than 80% |
| Draft Acceptance Rate | Greater than 70% |

These are target KPIs, not currently measured performance results.

---

# 14. Risk Assessment

| Risk | Impact | Mitigation |
|---|---|---|
| AI Hallucination | Incorrect professional communication | Mandatory Tier 3 approval |
| Notification Fatigue | User abandonment | Adaptive urgency thresholds |
| Stale Memory | Outdated business context | Memory inspection and management |
| Google API Quota Exhaustion | Synchronization failures | Incremental sync and exponential backoff |

---

# 15. Competitive Differentiation

| Dimension | Generic Chatbots | Workflow Automation | ActFlow |
|---|---|---|---|
| Context | Session-bound | Stateless workflows | Persistent business memory |
| Daily UX | Chat window | Disconnected workflows | Daily Cockpit |
| Meeting Preparation | Manual context input | Basic calendar triggers | Historical contextual synthesis |
| Execution | Text generation | Trigger-action pipelines | Approval-gated execution |

---

# 16. Core Architectural Decisions

The following principles must be preserved:

1. **Decoupled Conversations:** Daily Workspace and General Assistant maintain independent conversational lifecycles.
2. **Shared Relational Spine:** Tasks, commitments, and memory remain independent database entities rather than being locked inside chat transcripts.
3. **Human-Gated Execution:** Consequential external actions require explicit user approval.
4. **Modular Monolith:** The initial product uses a modular FastAPI and PostgreSQL architecture rather than unnecessary microservices.
5. **LangGraph Workflows:** Stateful agent workflows handle AI-driven operations.

---

# 17. MVP Acceptance Criteria

The MVP is ready for founder pilot testing when the following end-to-end sequence works reliably:

1. Connect Gmail and Google Calendar through OAuth2.
2. Open the automatically initialized Daily Workspace.
3. Review the generated Morning Briefing.
4. Open an automatically generated Meeting Preparation conversation.
5. Create an independent Daily Workspace conversation.
6. Switch to General Assistant and create a strategic conversation.
7. State a commitment in either environment.
8. Verify that the commitment is stored in the shared data layer.
9. Review a contextual email follow-up draft.
10. Approve the draft and verify successful Gmail execution with an audit trail.

---

**Document Status:** Product requirements baseline  
**Version:** 1.0  
**Next Document:** USER_FLOWS.md