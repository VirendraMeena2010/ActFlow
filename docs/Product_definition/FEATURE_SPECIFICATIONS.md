# ActFlow — Feature Specifications

**Document:** FEATURE_SPECIFICATIONS.md  
**Version:** 1.0  
**Product:** ActFlow  
**Parent Documents:** PRD.md, USER_FLOWS.md  
**Status:** Engineering Specification

---

# 1. Purpose

This document defines the functional behavior of every major ActFlow feature.

Each feature specification includes:

- Feature objective.
- User interaction.
- System behavior.
- Inputs and outputs.
- Business rules.
- Validation requirements.
- Failure handling.
- Acceptance criteria.

The document serves as the functional contract between product requirements, backend engineering, frontend engineering, and AI workflow implementation.

# 2. Feature Inventory

ActFlow is divided into the following functional modules.

| Module | Features |
|---|---|
| Authentication | Account authentication and workspace provisioning |
| Integrations | Gmail OAuth and Calendar OAuth |
| Daily Workspace | Workspace initialization and date navigation |
| General Assistant | Persistent topic-based conversations |
| Conversations | System-generated and user-generated chats |
| Email Intelligence | Ingestion, classification, summarization |
| Calendar Intelligence | Event synchronization and conflict detection |
| Meeting Intelligence | Participant matching and meeting preparation |
| Task Management | Task creation and lifecycle management |
| Commitment Management | Commitment extraction and tracking |
| Memory | Persistent business context and retrieval |
| Agent Engine | Orchestration and workflow execution |
| Draft Management | Contextual email generation |
| Approval Management | Human authorization |
| Execution | Approved external actions |
| Automation | Scheduled and event-driven workflows |
| Observability | Execution tracing and auditability |

# 3. Authentication and Workspace Provisioning

## 3.1 Account Authentication

**Objective:** Provide authenticated access to an individual ActFlow workspace.

### Functional Requirements

- Users must authenticate before accessing workspace data.
- Each user must have an independent workspace.
- User identity must be associated with all stored operational records.
- Unauthorized access must be rejected.

### Inputs

- Authentication credentials or supported authentication identity.

### Outputs

- Authenticated user identity.
- Workspace access.
- User configuration.

### Acceptance Criteria

- A valid user can access their workspace.
- An unauthenticated request cannot access protected resources.
- User records are associated with the correct workspace.
- User data cannot be accessed by another user.

## 3.2 Workspace Provisioning

**Objective:** Initialize the user's operational environment.

### Functional Requirements

The system must maintain:

- User profile.
- Timezone.
- Working hours.
- Integration status.
- Workspace configuration.

### Business Rules

- Each user has an individual workspace.
- Timezone must be used for all scheduled workflows.
- Working hours must be configurable.
- Workspace creation must be idempotent.

### Acceptance Criteria

- A new user receives an initialized workspace.
- Configuration persists between sessions.
- Workspace data remains associated with its owner.

# 4. Gmail Integration

## 4.1 Gmail OAuth Connection

**Objective:** Connect the user's Gmail account securely.

### Functional Requirements

- OAuth2 authorization.
- Scoped Gmail permissions.
- Secure token storage.
- Token refresh.
- Connection status tracking.
- Integration disconnection.

### Business Rules

- Only user-authorized permissions may be used.
- Access tokens and refresh tokens must not be exposed to the frontend.
- Expired access tokens must be refreshed securely.
- Revoked authorization must disable Gmail-dependent operations.

### Acceptance Criteria

- User can connect Gmail.
- System validates authorization.
- Tokens are stored securely.
- Integration status is accurately displayed.
- Revoked connections are handled gracefully.

## 4.2 Email Synchronization

**Objective:** Retrieve email information for operational intelligence.

### Functional Requirements

The system must retrieve:

- Message identifiers.
- Thread identifiers.
- Sender and recipient information.
- Subject.
- Timestamp.
- Message body.
- Thread metadata.

### Business Rules

- Synchronization should be incremental.
- Existing messages must not be duplicated.
- Relevant thread history must be available for contextual analysis.
- Synchronization failures must not corrupt existing records.

### Acceptance Criteria

- Relevant email threads are stored.
- Duplicate ingestion is prevented.
- Updated threads can be synchronized.
- Synchronization errors are recorded.

## 4.3 Email Classification

**Objective:** Organize email threads by required action.

### Categories

1. Awaiting Founder Action.
2. Awaiting External Action.
3. Informational.

### Processing Requirements

- Analyze thread content.
- Identify sender intent.
- Identify expected response.
- Determine whether action is required.
- Produce a structured classification.
- Generate a short thread summary.

### Output

- Thread ID.
- Classification.
- Summary.
- Priority.
- Required action.
- Confidence score.

### Acceptance Criteria

- Every processed thread receives a valid classification or an explicit unknown/review state.
- Classification output follows the expected schema.
- The system does not silently treat uncertain classifications as confirmed facts.

# 5. Google Calendar Integration

## 5.1 Calendar OAuth Connection

**Objective:** Establish authorized access to Google Calendar.

### Functional Requirements

- OAuth2 authorization.
- Secure token storage.
- Token refresh.
- Connection status.
- Calendar permission validation.

### Acceptance Criteria

- User can authorize Calendar access.
- Calendar events can be retrieved.
- Invalid authorization is handled.
- Calendar operations respect granted permissions.

## 5.2 Calendar Synchronization

**Objective:** Retrieve relevant events for Daily Workspace operations.

### Event Attributes

- Event ID.
- Title.
- Description.
- Start time.
- End time.
- Attendees.
- Organizer.
- Location.
- Event status.

### Business Rules

- Event timestamps must respect timezone information.
- Duplicate events must not be created.
- Updated events must replace or update existing synchronized data.
- Cancelled events must be reflected in local state.

### Acceptance Criteria

- Current and upcoming events are available.
- Event updates are reflected.
- Events appear on the correct local calendar date.

## 5.3 Calendar Conflict Detection

**Objective:** Identify overlapping meetings and propose alternatives.

### Functional Requirements

- Detect overlapping events.
- Retrieve event participants.
- Evaluate relevant event context.
- Identify alternative available time slots.
- Present proposed changes to the user.

### Business Rules

- Conflict detection must be deterministic.
- Suggested alternatives must be checked against calendar availability.
- Suggestions must not modify external events.
- Calendar modifications require explicit approval.

### Acceptance Criteria

- Overlapping events are detected.
- Valid alternative slots are presented.
- No external modification occurs without approval.

# 6. Daily Workspace Engine

## 6.1 Workspace Initialization

**Objective:** Maintain one operational workspace per user per calendar date.

### Functional Requirements

- Create Daily Workspace automatically.
- Retrieve existing workspace when available.
- Associate workspace with user and date.
- Retrieve schedule and operational context.
- Support historical date navigation.

### Business Rules

- Workspace uniqueness is defined by user and date.
- User timezone determines the calendar date.
- Repeated initialization must not create duplicate workspaces.
- Historical workspaces must remain accessible.

### Acceptance Criteria

- A workspace is available for every initialized date.
- Existing workspaces are reused.
- Date navigation retrieves the correct workspace.

## 6.2 Daily Cockpit

**Objective:** Present the day's operational information.

### Components

- Schedule.
- Priority Emails.
- Tasks.
- Commitments.
- Pending Approvals.
- Conversations.

### Functional Requirements

- Display relevant records.
- Show current operational states.
- Allow navigation to detailed records.
- Reflect updates from backend operations.

### Acceptance Criteria

- All relevant sections display their corresponding data.
- Empty states are handled.
- Data belongs to the selected date and user.

# 7. Conversation Management

## 7.1 System-Initialized Conversations

**Objective:** Automatically create conversations for scheduled or event-triggered workflows.

### Supported Conversation Types

- Morning Briefing.
- Meeting Preparation.
- Operational Alerts.

### Functional Requirements

- Create conversation when a supported trigger fires.
- Associate it with the correct Daily Workspace.
- Store its conversation type.
- Maintain conversation history.
- Prevent duplicate conversations for the same workflow instance.

### Acceptance Criteria

- System conversations appear in the correct workspace.
- Conversation history persists.
- Repeated triggers do not create unintended duplicates.

## 7.2 User-Initiated Daily Conversations

**Objective:** Allow users to discuss operational matters associated with a particular date.

### Functional Requirements

- Create new daily conversation.
- Associate it with the selected Daily Workspace.
- Persist messages.
- Retrieve relevant daily context.
- Support continuation of existing conversations.

### Business Rules

- Every daily conversation belongs to a Daily Workspace.
- Its lifecycle is independent of General Assistant conversations.
- Shared tasks and commitments remain separate entities.

### Acceptance Criteria

- New conversations appear in the selected date.
- Historical conversations remain accessible.
- Conversation data is not mixed with General Assistant threads.

## 7.3 General Assistant Conversations

**Objective:** Support long-lived strategic conversations.

### Functional Requirements

- Create persistent conversations.
- Associate conversations with topics.
- Persist messages.
- Retrieve relevant business memory.
- Support continuity across sessions.

### Business Rules

- General Assistant conversations are not associated with Daily Workspace dates.
- Creation is user-initiated.
- Conversations can read and write shared business context.

### Acceptance Criteria

- Conversations persist across sessions.
- Previous discussions can be continued.
- Daily conversation history is not automatically merged into General Assistant threads.

## 7.4 Conversation Persistence

**Objective:** Maintain reliable conversational history.

### Required Data

- Conversation ID.
- User ID.
- Conversation type.
- Title.
- Message history.
- Creation timestamp.
- Update timestamp.

### Acceptance Criteria

- User messages persist.
- Assistant responses persist.
- Conversation ownership is enforced.
- Conversation type is maintained.

# 8. Shared Business Memory

## 8.1 Memory Storage

**Objective:** Maintain persistent business information independent of individual conversations.

### Memory Categories

1. Founder Profile.
2. Business Knowledge.
3. Recent Operations.
4. Ephemeral Context.

### Functional Requirements

- Store validated information.
- Associate memory with its owner.
- Support semantic retrieval.
- Maintain memory categories.
- Support updates to existing information.

## 8.2 Memory Retrieval

**Objective:** Retrieve relevant context for AI workflows.

### Processing

1. Receive user query or workflow context.
2. Identify relevant entities and concepts.
3. Generate retrieval representation.
4. Search relevant memory.
5. Rank retrieved results.
6. Apply relevance filtering.
7. Provide selected context to the AI workflow.

### Business Rules

- Memory retrieval must respect user isolation.
- Retrieved information must be relevant to the current request.
- Outdated or conflicting information must not be treated as unquestionably valid.
- Memory categories must respect their retention policies.

## 8.3 Memory Updates

**Objective:** Maintain accurate and useful business context.

### Functional Requirements

- Identify potential new memories.
- Validate information.
- Detect possible duplicates.
- Associate memories with relevant entities.
- Support updates and corrections.

### Acceptance Criteria

- Memory records are associated with the correct user.
- Duplicate information is controlled.
- Updated information is retrievable.
- Invalid or uncertain information is not silently promoted to confirmed memory.

# 9. Task Management

## 9.1 Task Creation

**Objective:** Create actionable operational items.

### Task Sources

- Direct user requests.
- System suggestions.
- Actions associated with commitments.

### Task Attributes

- Task ID.
- Title.
- Description.
- Due date.
- Priority.
- Status.
- Related commitment.
- User ID.

## 9.2 Task Lifecycle

Supported states:

- Pending.
- In Progress.
- Completed.
- Cancelled.

### Functional Requirements

- Create task.
- Retrieve task.
- Update task.
- Change task status.
- Associate task with a commitment.

### Acceptance Criteria

- Task changes persist.
- Invalid state transitions are rejected.
- Tasks appear in relevant operational views.

# 10. Commitment Management

## 10.1 Commitment Extraction

**Objective:** Identify promises made in supported communication sources.

### Example

"I'll send the revised proposal to Sarah tomorrow."

### Extracted Information

- Stakeholder: Sarah.
- Obligation: Send revised proposal.
- Due date: Tomorrow.
- Source: Original conversation.
- Confidence score.

### Functional Requirements

- Identify commitment language.
- Extract obligation.
- Identify stakeholder.
- Identify due date when available.
- Validate extracted fields.
- Request clarification when necessary.

### Business Rules

- Missing due dates must not be invented.
- Stakeholder identity must be grounded in available information.
- Uncertain extraction must be reviewable.
- Commitment and task records remain separate.

## 10.2 Commitment Lifecycle

Supported states:

- Pending.
- In Progress.
- Fulfilled.
- Cancelled.

### Acceptance Criteria

- Commitments can be retrieved.
- Status changes persist.
- Related tasks remain associated.
- Original source information remains traceable.

# 11. Meeting Intelligence

## 11.1 Participant Matching

**Objective:** Connect calendar participants with existing business context.

### Functional Requirements

- Retrieve event attendees.
- Match email addresses.
- Search relevant email threads.
- Retrieve related memories.
- Identify outstanding commitments.

### Business Rules

- Matching must be based on reliable identifiers.
- Ambiguous identity matches must not be silently treated as confirmed.

## 11.2 Meeting Briefing Generation

**Objective:** Prepare contextual information before meetings.

### Inputs

- Calendar event.
- Participant information.
- Historical email threads.
- Relevant memories.
- Open commitments.
- Previous meeting context.

### Outputs

- Meeting summary.
- Participant context.
- Previous discussion points.
- Outstanding obligations.
- Suggested talking points.

### Acceptance Criteria

- Briefing is associated with the correct event.
- Source context is traceable.
- Missing information is not fabricated.
- Briefing appears in the correct Daily Workspace.

# 12. Email Draft Management

## 12.1 Draft Generation

**Objective:** Prepare contextual email responses.

### Inputs

- Original email thread.
- Recipient information.
- Relevant business memory.
- User instructions.

### Outputs

- Recipient.
- Subject.
- Message body.
- Source context.
- Draft status.

### Functional Requirements

- Generate contextual response.
- Validate output.
- Preserve relevant conversation context.
- Stage draft for review.

### Acceptance Criteria

- Draft content is available for review.
- Recipient and message details are visible.
- Drafts cannot bypass approval requirements.

## 12.2 Draft Approval

**Objective:** Require explicit authorization before external communication.

### Functional Requirements

- Create approval record.
- Display complete draft.
- Support approve and reject actions.
- Validate user authorization.
- Record decision.

### Acceptance Criteria

- Only authorized users can approve their own actions.
- Approval applies to the exact reviewed payload.
- Modified payloads require renewed approval.

# 13. Action Execution Engine

## 13.1 Approval-Gated Execution

**Objective:** Execute consequential external actions only after explicit authorization.

### Supported Actions

- Send Gmail messages.
- Create Calendar events.
- Modify Calendar events.
- Delete supported records.

### Execution Process

1. Receive approved action.
2. Verify action ownership.
3. Verify approval status.
4. Validate action payload.
5. Check that approval matches the current payload.
6. Execute external operation.
7. Record result.
8. Update action status.

### Business Rules

- Agents cannot independently approve their own external actions.
- Approval must be explicit.
- Rejected actions must not execute.
- Duplicate execution must be prevented.
- Every consequential execution must be auditable.

## 13.2 Action Audit Log

Required information:

- Action ID.
- User ID.
- Action type.
- Original payload.
- Approval information.
- Execution timestamp.
- Execution result.
- External reference ID.

Audit records must be append-only.

# 14. Scheduled Automation

## 14.1 Morning Briefing Worker

**Schedule:** 8:00 AM.

Responsibilities:

- Retrieve daily schedule.
- Retrieve priority emails.
- Retrieve open commitments.
- Retrieve pending tasks.
- Generate briefing.
- Initialize system conversation.

## 14.2 Meeting Preparation Worker

**Schedule:** 30 minutes before eligible meetings.

Responsibilities:

- Retrieve event.
- Match participants.
- Retrieve historical context.
- Retrieve open commitments.
- Generate briefing.
- Initialize system conversation.

## 14.3 End-of-Day Worker

**Schedule:** 5:30 PM.

Responsibilities:

- Retrieve planned activities.
- Compare completed tasks.
- Identify unresolved commitments.
- Generate retrospective.
- Prepare rollover suggestions.

## 14.4 Weekly Retrospective Worker

**Schedule:** Friday, 5:00 PM.

Responsibilities:

- Retrieve weekly activity.
- Summarize completed deliverables.
- Identify unresolved commitments.
- Prepare weekly report.

# 15. Notifications and Operational Alerts

**Objective:** Surface important operational events.

### Supported Events

- Urgent email.
- Meeting preparation availability.
- Calendar conflict.
- Pending approval.
- Overdue commitment.
- Workflow failure.

### Business Rules

- Notifications should respect urgency.
- Low-priority information should be grouped where appropriate.
- Duplicate notifications should be controlled.
- Users must be able to identify the related source record.

# 16. Search and Retrieval

**Objective:** Allow users to retrieve relevant historical information.

### Searchable Information

- Conversations.
- Daily briefings.
- Email summaries.
- Tasks.
- Commitments.
- Business memories.

### Functional Requirements

- Search within the authenticated user's data.
- Return relevant records.
- Identify source type.
- Provide navigation to original records.

Note: Full conversation search is classified as P1 in the original PRD.

# 17. Memory Management Interface

**Objective:** Allow users to inspect and control persistent business memory.

### Functional Requirements

- List memory records.
- View memory details.
- Edit memory information.
- Delete memory records.
- Identify memory category.
- Inspect associated entities.

Note: The dedicated Memory Management UI is classified as P1.

# 18. Settings and Integration Management

**Objective:** Allow users to manage workspace configuration.

### Functional Requirements

- Update timezone.
- Update working hours.
- View Gmail connection status.
- View Calendar connection status.
- Reconnect integrations.
- Disconnect integrations.
- Manage account deletion.

# 19. Cross-Feature Business Rules

The following rules apply across the application.

1. Daily Workspace and General Assistant conversations remain separate.
2. Tasks and commitments are independent entities.
3. Both conversational environments can access shared business memory.
4. All records must enforce user ownership.
5. Consequential external actions require explicit approval.
6. AI-generated information must be validated before important state changes.
7. External action execution must be auditable.
8. Scheduled workflows must respect user timezone.
9. Repeated triggers must not create duplicate operational records.
10. Integration failures must not corrupt persisted application data.

# 20. Feature Acceptance Standards

A feature is considered implementation-ready when:

- Its expected inputs are defined.
- Its outputs are defined.
- Business rules are explicit.
- Valid and invalid states are identified.
- Failure behavior is specified.
- User permissions are defined.
- Relevant database entities are identified.
- API interactions are defined or assigned for API specification.
- Testable acceptance criteria exist.

---

# 21. Scope and Priority Clarifications

The original PRD contains the following scope conflict:

Commitment identification is listed as P0 in the Functional Requirements Matrix, but automated commitment identification from communications appears in the deferred scope.

Until resolved, implementation must distinguish between:

- Manual or user-initiated commitment creation.
- Automated commitment extraction from emails.
- Automated commitment extraction from conversations.

These should not be assumed to have identical release priorities.

Additionally, the original PRD classifies several capabilities as P1 or P2. Their detailed specifications here do not automatically promote them to P0.

**Document Status:** Feature specification baseline  
**Version:** 1.0  
**Next Document:** MVP_SCOPE.md