# ActFlow — User Flows

**Document:** USER_FLOWS.md  
**Version:** 1.0  
**Product:** ActFlow  
**Status:** Product Specification  
**Parent Document:** PRD.md

---

# 1. Purpose

This document defines the complete user interaction model for ActFlow.

It describes:

- User onboarding and workspace initialization.
- Gmail and Google Calendar connection.
- Daily Workspace navigation.
- General Assistant navigation.
- System-generated conversations.
- User-created conversations.
- Shared business memory interactions.
- Task and commitment management.
- Meeting preparation.
- Email drafting and approval.
- Daily and weekly operational workflows.

The objective is to establish predictable user experiences and clear system behavior before implementation begins.

# 2. Primary User Interface Model

ActFlow provides two independent conversational environments.

## 2.1 Daily Workspace

**Purpose:** Daily execution and operational management.

Every calendar date has its own workspace.

The Daily Workspace contains:

1. Daily Cockpit.
2. System-Initialized Conversations.
3. User-Initiated Daily Conversations.
4. Tasks and Commitments.
5. Email Intelligence.
6. Meeting Preparation.
7. Pending Approvals.

### Daily Workspace Structure

- Selected date.
- Schedule overview.
- Priority emails.
- Active tasks.
- Outstanding commitments.
- Approval queue.
- Conversation list.

### Conversation Categories

**System Conversations**

Automatically initialized by system events or scheduled routines.

Examples:
- Morning Briefing.
- Meeting Preparation.
- Important operational alerts.

**User Daily Conversations**

Created manually by the user.

Examples:
- Afternoon prioritization.
- Organizing today's work.
- Reviewing pending client responses.

All conversations remain associated with their respective daily workspace.

## 2.2 General Assistant

**Purpose:** Strategic thinking and long-term business continuity.

General Assistant conversations are independent of calendar dates.

Examples:
- Product Roadmap.
- Fundraising Strategy.
- Business Planning.
- Hiring Strategy.
- Architecture Discussions.

### General Assistant Capabilities

- Create persistent topic-based conversations.
- Continue previous discussions.
- Retrieve relevant business context.
- Read daily operational information.
- Query tasks and commitments.
- Update shared business memory.
- Generate contextual drafts.

General Assistant conversations are exclusively user-initiated.

# 3. Global Navigation Flow

The application provides a persistent navigation structure.

### Primary Navigation

1. Daily Workspace.
2. General Assistant.
3. Tasks and Commitments.
4. Approvals.
5. Settings.

### Navigation Behavior

**Daily Workspace:** Opens the selected date's workspace.

**General Assistant:** Opens persistent strategic conversations.

**Tasks and Commitments:** Displays operational tasks and outstanding promises.

**Approvals:** Displays proposed external actions awaiting user authorization.

**Settings:** Provides account configuration and connected integration management.

The user can move between the two conversational environments without losing the current conversation state.

# 4. User Flow 01 — Onboarding and Workspace Setup

## Public Entry and Authentication Handoff (2026-11-10)

- Anonymous first-time visitors see the product landing page at `/`, independently of the authenticated Admin and Employee layouts.
- Product, Features, How it works, and View Demo navigate to public-page sections. The interactive product preview contains illustrative content only and does not initialize a Daily Workspace or conversation.
- Sign In uses `/login`; Sign Up and Get Started use `/register`. These are the existing forms, not a new authentication flow. Restored sessions at `/` retain the existing `/start` handoff.
- `/start` resolves the existing authorized destination: organization onboarding, Admin overview, or the Employee experience subject to workspace assignment. Signup itself does not grant a workspace or change an identity's environment.
- The demo is an explicit coming-soon placeholder until a published video is supplied; legal disclosures are unpublished placeholders, not legal policies.

**ADR-015 qualification:** The individual-workspace setup flow below is a historical product proposal, not current automatic provisioning behavior. Accepted ADR-015 and explicit organization/workspace assignment take precedence; this landing task does not implement the remaining preference, integration, or automatic-initialization steps.

## Objective

Create an individual ActFlow workspace and establish the user's operating preferences.

## Entry Point

First-time application access.

## Flow

1. User opens ActFlow.
2. System displays the onboarding interface.
3. User creates or authenticates their account.
4. System creates an individual workspace.
5. User configures their timezone.
6. User configures working hours.
7. User provides basic founder/business profile information.
8. User connects Gmail.
9. User authorizes the requested Google permissions.
10. User connects Google Calendar.
11. System validates integration connectivity.
12. System initializes the first Daily Workspace.
13. User enters the main application.

## System Responsibilities

- Create user record.
- Create workspace configuration.
- Store timezone and working hours.
- Initiate OAuth2 authorization.
- Securely store authorized tokens.
- Verify Gmail and Calendar access.
- Initialize workspace data.

## Expected Outcome

The user reaches the ActFlow Daily Workspace with connected Google services.

# 5. User Flow 02 — Daily Workspace Initialization

## Objective

Automatically create a date-bound operational workspace.

## Trigger

Calendar date rollover or first access to a date without an existing workspace.

## Flow

1. System identifies the user's local calendar date.
2. System checks whether a Daily Workspace already exists.
3. If one exists, retrieve the existing workspace.
4. Otherwise, create a new workspace.
5. Retrieve relevant calendar events.
6. Synchronize relevant email information.
7. Retrieve unresolved tasks.
8. Retrieve outstanding commitments.
9. Calculate initial priority information.
10. Prepare the Daily Workspace cockpit.
11. Check whether scheduled system workflows need to run.
12. Display the initialized workspace.

## System Responsibilities

- Maintain one Daily Workspace per user per date.
- Respect the user's configured timezone.
- Prevent duplicate workspace creation.
- Retrieve shared operational context.
- Preserve historical workspace records.

## Expected Outcome

The user sees a workspace representing the selected calendar date.

# 6. User Flow 03 — Daily Workspace Cockpit

## Objective

Give the user a centralized overview of their current business day.

## Entry Point

User opens Daily Workspace.

## Interface Components

### A. Schedule

Displays:

- Upcoming meetings.
- Meeting duration.
- Attendees.
- Event status.

### B. Priority Emails

Displays:

- Important incoming emails.
- Sender information.
- Email summary.
- Required action.
- Priority classification.

### C. Tasks

Displays:

- Pending tasks.
- In-progress tasks.
- Completed tasks.
- Overdue tasks.

### D. Commitments

Displays:

- Stakeholder.
- Commitment description.
- Due date.
- Status.

### E. Approvals

Displays proposed external actions awaiting authorization.

### F. Conversations

Displays:

- System-generated conversations.
- User-created daily conversations.

## User Actions

- Open an email summary.
- Review a meeting.
- Open a preparation conversation.
- Create a daily conversation.
- Update task status.
- Review commitments.
- Open pending approvals.

## Expected Outcome

The user understands the current operational state without manually searching multiple tools.

# 7. User Flow 04 — Morning Briefing

## Objective

Prepare a concise operational overview at the beginning of the business day.

## Trigger

Scheduled execution at 8:00 AM in the user's configured timezone.

## System Workflow

1. Scheduled worker activates.
2. System retrieves the current Daily Workspace.
3. Retrieve today's calendar events.
4. Retrieve relevant priority emails.
5. Retrieve unresolved commitments.
6. Retrieve overdue and pending tasks.
7. Retrieve relevant business memory.
8. AI synthesizes the information.
9. System generates the morning briefing.
10. System initializes a Morning Briefing conversation.
11. Briefing becomes available in the Daily Workspace.

## Briefing Content

- Today's schedule.
- Important meetings.
- Priority emails.
- Outstanding commitments.
- Overdue tasks.
- Recommended immediate focus.

## User Interaction

1. User opens Morning Briefing.
2. User reviews the generated summary.
3. User asks follow-up questions.
4. ActFlow retrieves supporting context.
5. User discusses priorities.
6. User may request task creation or draft preparation.

## Expected Outcome

The user begins the day with a contextual understanding of what needs attention.

# 8. User Flow 05 — User-Initiated Daily Conversation

## Objective

Allow the user to discuss operational activities associated with a particular date.

## Entry Point

Daily Workspace → New Conversation.

## Flow

1. User opens the selected Daily Workspace.
2. User clicks New Conversation.
3. System creates a conversation associated with that date.
4. User enters a message.
5. Backend identifies user intent.
6. System retrieves relevant daily context.
7. Relevant shared business memory is retrieved when required.
8. AI generates a response.
9. Conversation is persisted.
10. Any extracted operational information is processed separately.

## Example

User:

"Help me prioritize the remaining work for today."

ActFlow:

1. Retrieves remaining tasks.
2. Checks today's meetings.
3. Identifies urgent commitments.
4. Considers relevant pending emails.
5. Suggests a priority order.

## Expected Outcome

The user gets assistance with that day's operational activities.

# 9. User Flow 06 — General Assistant Conversation

## Objective

Provide a persistent environment for strategic discussions and long-term business continuity.

## Entry Point

General Assistant → New Conversation.

## Flow

1. User opens General Assistant.
2. User creates a new conversation.
3. User provides a topic or message.
4. System creates a date-independent conversation.
5. Backend identifies intent.
6. System retrieves relevant business memory.
7. System retrieves additional operational context when needed.
8. AI generates a response.
9. Conversation is persisted.
10. Relevant long-term information may be proposed for memory storage.

## Example

User:

"Let's discuss our product roadmap for the next six months."

ActFlow:

1. Retrieves existing product context.
2. Retrieves previous relevant strategic discussions.
3. Understands existing initiatives.
4. Continues the strategic conversation.
5. Updates relevant shared business context when appropriate.

## Expected Outcome

The user can continue strategic discussions across multiple days without losing context.

# 10. User Flow 07 — Shared Business Memory

**Current explicit-user slice (ADR-013):** `/memory` provides reviewed creation, category/sharing selection, provenance/version inspection, correction, supersession, exclusion/restoration and deletion. Own-message Remember actions open review rather than automatically saving. Private records stay owner-only and never enter workspace-visible replies; explicit organization sharing can serve both environments without merging histories. Lexical retrieval is implemented; automatic capture and semantic steps below remain future workflow requirements.

## Objective

Allow both conversational environments to use a shared source of business context.

## Core Rule

Daily Workspace and General Assistant have independent conversations but communicate through shared business data.

## Flow

1. User sends a message.
2. System identifies whether contextual retrieval is required.
3. System extracts relevant entities and concepts.
4. Memory retrieval identifies matching business information.
5. Retrieved context is passed to the AI workflow.
6. AI generates a contextual response.
7. New information is evaluated for potential memory updates.
8. Validated information is stored in the shared memory layer.

## Example

In General Assistant:

User discusses a new enterprise customer and their commercial requirements.

Later, in Daily Workspace:

User asks:

"What should I prepare before today's customer meeting?"

ActFlow retrieves relevant customer information from shared business memory.

## Expected Outcome

Both environments maintain conversational separation while sharing business knowledge.

# 11. User Flow 08 — Commitment Identification

**Current manual slice (ADR-014):** Own completed user messages expose Create commitment/Create task actions. The review form leaves title/deadline/stakeholder choices to the user and creates a Pending record only after explicit confirmation. AI identification/extraction in the flow below is not implemented; tentative language is not silently promoted.

## Objective

Identify promises and obligations expressed in conversations and supported communication sources.

## Example Input

"I'll send the revised proposal to Sarah tomorrow."

## System Flow

1. New message or supported communication enters the processing pipeline.
2. System identifies potential commitment language.
3. AI extracts relevant information.
4. System identifies the stakeholder.
5. System identifies the promised action.
6. System determines whether a due date is available.
7. System calculates extraction confidence.
8. If required information is missing, the system requests clarification.
9. Validated commitment is stored.
10. Commitment becomes available in the shared operational data layer.
11. Relevant Daily Workspaces can display the commitment.

## Commitment Attributes

- Stakeholder.
- Stakeholder email, when available.
- Commitment description.
- Due date.
- Source conversation.
- Confidence score.
- Status.

## Important Distinction

The commitment represents the obligation.

Tasks represent the individual actions required to fulfill that obligation.

## Expected Outcome

The user can track promises without manually remembering every commitment.

# 12. User Flow 09 — Meeting Preparation

## Objective

Automatically prepare contextual information before external meetings.

## Trigger

Thirty minutes before an eligible calendar event.

## System Flow

1. Scheduled worker identifies an upcoming meeting.
2. System retrieves the calendar event.
3. System identifies meeting participants.
4. System matches participants against historical Gmail conversations.
5. System retrieves relevant business memory.
6. System retrieves outstanding commitments.
7. System retrieves relevant previous discussions.
8. AI generates the meeting briefing.
9. System initializes a Meeting Preparation conversation.
10. Briefing appears in the corresponding Daily Workspace.

## Meeting Briefing Content

- Meeting details.
- Participant information.
- Previous discussions.
- Outstanding commitments.
- Relevant business context.
- Suggested talking points.

## User Interaction

1. User opens the Meeting Preparation conversation.
2. User reviews the briefing.
3. User asks contextual questions.
4. ActFlow retrieves additional information.
5. User prepares for the meeting.

## Expected Outcome

The user enters meetings with relevant historical and operational context.

# 13. User Flow 10 — Email Intelligence and Triage

## Objective

Transform incoming email threads into an organized operational queue.

## Trigger

Email synchronization or a relevant email event.

## System Flow

1. System detects new or updated email information.
2. Email data is retrieved through authorized Gmail access.
3. Thread information is normalized.
4. AI analyzes the email.
5. System generates a summary.
6. System categorizes the thread.
7. System determines whether founder action is required.
8. Potential commitments are identified.
9. Relevant information is stored.
10. Daily Workspace email information is updated.

## Email Categories

**Awaiting Founder Action**

The sender expects a response or deliverable.

**Awaiting External Action**

The founder has responded and is waiting for another party.

**Informational**

No immediate response is required.

## Expected Outcome

The user can prioritize meaningful communications instead of manually scanning the entire inbox.

# 14. User Flow 11 — Email Drafting and Approval

## Objective

Prepare contextual email responses while maintaining user control over external communication.

## Entry Point

User requests a draft or opens an email requiring action.

## Flow

1. User selects an email thread.
2. User requests a response draft.
3. System retrieves the original thread.
4. System retrieves relevant stakeholder context.
5. AI generates a response.
6. Draft is validated.
7. Proposed action is staged.
8. User receives an approval notification.
9. User opens the approval interface.
10. User reviews the complete draft.
11. User approves or rejects the action.
12. If approved, backend verifies authorization.
13. Gmail API sends the email.
14. Execution result is recorded.
15. Audit trail is updated.

## Approval Interface

Must display:

- Recipient.
- Subject.
- Complete message body.
- Related source context.
- Action being authorized.

## Important Rule

AI-generated drafts must never be sent without explicit user approval.

## Expected Outcome

The user can delegate response preparation while retaining control over communication.

# 15. User Flow 12 — Calendar Conflict Resolution

## Objective

Identify scheduling conflicts and suggest alternative meeting times.

## System Flow

1. Calendar synchronization identifies an overlapping event.
2. System retrieves relevant event details.
3. System evaluates event participants and importance.
4. System identifies potential scheduling conflicts.
5. AI generates alternative scheduling suggestions.
6. Suggestions are displayed to the user.
7. User reviews proposed changes.
8. User approves a selected change.
9. Backend validates authorization.
10. Google Calendar API executes the approved modification.
11. Execution is recorded in the audit log.

## Expected Outcome

The user can resolve scheduling conflicts with contextual suggestions and controlled execution.

# 16. User Flow 13 — Task and Commitment Management

**Current interface:** `/work` separates task and commitment lists/details, responsibility/priority/date controls, independent lifecycle actions, same-workspace link/unlink reviews and archive confirmation. Due and scheduled dates are independent, including overdue catch-up. Completing a task never fulfills a commitment; fulfillment requires a separate explicit operation and never completes tasks. Backend ownership/role/version checks remain authoritative.

## Objective

Provide a centralized interface for operational actions and outstanding obligations.

## Task Operations

- Create task.
- View task.
- Update task.
- Mark task complete.
- Identify overdue tasks.

## Commitment Operations

- View commitment.
- Review stakeholder.
- Review due date.
- Update status.
- Associate related tasks.
- Track fulfillment.

## Flow

1. User opens Tasks and Commitments.
2. System retrieves records from the shared database.
3. User filters or reviews records.
4. User selects an item.
5. User updates the relevant information.
6. Backend validates the change.
7. Database is updated.
8. Relevant Daily Workspace information is refreshed.

## Expected Outcome

Operational actions and stakeholder obligations remain independently trackable.

# 17. User Flow 14 — End-of-Day Review

## Objective

Summarize daily execution and identify unresolved work.

## Trigger

Scheduled execution at 5:30 PM.

## System Flow

1. Scheduled worker activates.
2. System retrieves the current Daily Workspace.
3. Retrieve the morning plan.
4. Retrieve completed tasks.
5. Retrieve remaining tasks.
6. Retrieve unresolved commitments.
7. Identify outstanding operational items.
8. Generate an end-of-day review.
9. Prepare rollover suggestions.
10. Display the review in the Daily Workspace.

## Review Content

- Completed tasks.
- Incomplete tasks.
- Unresolved commitments.
- Pending follow-ups.
- Suggested rollover items.

## Expected Outcome

The user understands what was completed and what requires further attention.

# 18. User Flow 15 — Weekly Retrospective

## Objective

Provide a consolidated overview of weekly operational activity.

## Trigger

Friday at 5:00 PM.

## System Flow

1. Weekly worker activates.
2. System retrieves the week's Daily Workspaces.
3. Retrieve completed deliverables.
4. Retrieve outstanding commitments.
5. Retrieve pending tasks.
6. Analyze relevant operational activity.
7. Generate weekly retrospective.
8. Present the summary to the user.

## Expected Outcome

The user receives a consolidated overview of the week's activities and outstanding obligations.

# 19. User Flow 16 — Approval Management

## Objective

Provide centralized control over consequential external actions.

## Entry Point

Approvals section.

## Flow

1. User opens Approvals.
2. System retrieves staged actions.
3. User selects a pending action.
4. System displays the complete action payload.
5. User reviews the target and consequences.
6. User approves or rejects the action.
7. Backend validates the approval.
8. Approved action proceeds to execution.
9. Rejected action is marked accordingly.
10. Execution result is recorded.

## Approval States

- Staged.
- Approved.
- Executed.
- Rejected.
- Failed.

## Security Rule

An AI agent cannot independently authorize its own consequential external action.

# 20. Cross-Environment Interaction Rules

The following rules are mandatory.

| Rule | Behavior |
|---|---|
| Conversation Separation | Conversations never automatically move between environments |
| Shared Business Memory | Both environments can retrieve relevant shared context |
| Shared Commitments | Commitments are stored independently of conversation location |
| Shared Tasks | Tasks can be accessed from either environment |
| Daily Context | Daily conversations prioritize their associated date |
| Strategic Context | General Assistant conversations maintain topic-based continuity |
| External Actions | Both environments use the same approval-gated execution model |

# 21. Error and Exceptional User Flows

ActFlow must provide predictable behavior when external services or AI workflows fail.

## Gmail Connection Failure

- Display integration status.
- Inform the user that email functionality is unavailable.
- Preserve existing local records.
- Allow reconnection.

## Calendar Connection Failure

- Display integration status.
- Preserve existing workspace information.
- Prevent unsupported calendar modifications.

## AI Processing Failure

- Display a clear processing failure.
- Preserve the original user message.
- Allow retry.
- Avoid creating unverified commitments or external actions.

## Missing Commitment Information

- Mark the commitment as requiring clarification.
- Ask the user for missing information.
- Do not invent a due date or stakeholder identity.

## External Action Failure

- Display execution failure.
- Preserve the staged action and its status.
- Record the failure.
- Prevent duplicate execution during retry.

# 22. Core User Experience Principles

1. **Context First:** The user should not repeatedly explain existing business context.
2. **Separation of Workspaces:** Daily execution and strategic thinking must remain independent.
3. **Proactive Assistance:** Important information should surface without requiring manual searches.
4. **Persistent Continuity:** Business context should survive individual conversation sessions.
5. **Controlled Execution:** Consequential actions require explicit user authorization.
6. **Operational Clarity:** Tasks, commitments, emails, and meetings must remain distinguishable.
7. **Failure Transparency:** Users must understand when an integration or workflow fails.

---

# 23. Document Completion Criteria

This document is considered complete when:

- All primary user journeys are defined.
- Daily Workspace behavior is specified.
- General Assistant behavior is specified.
- Conversation separation rules are explicit.
- Shared memory interactions are defined.
- Email and Calendar workflows are documented.
- Commitment and task workflows are documented.
- Approval workflows are documented.
- Scheduled system workflows are documented.
- Major failure scenarios are identified.

**Next Document:** FEATURE_SPECIFICATIONS.md
