# INTEGRATION_DESIGN.md

# ActFlow — External Integration Architecture

**Document:** Integration Design  
**Version:** 1.0  
**Product:** ActFlow  
**Backend:** FastAPI  
**Primary Integrations:** Gmail API, Google Calendar API  
**Database:** PostgreSQL 16  
**Background Processing:** Redis + Celery / ARQ  
**Status:** Initial Design Specification

---

# 1. Purpose

This document defines the integration architecture for connecting ActFlow with external services.

The initial MVP focuses on two Google services:

1. Gmail API.
2. Google Calendar API.

These integrations provide the operational information required by ActFlow's Daily Assistant, General Assistant, Morning Briefing, Meeting Preparation, and email workflows.

The integration architecture must support:

- Secure OAuth authorization.
- Initial data synchronization.
- Incremental synchronization.
- External change detection.
- Data normalization.
- Integration health monitoring.
- Token refresh.
- Error handling.
- Controlled external execution.
- Integration disconnection.

The architecture should also make future integrations possible without tightly coupling the entire application to Google-specific implementations.

---

# 2. Integration Architecture Principles

## 2.1 External services are source systems

Google remains the source of truth for Gmail and Calendar data.

ActFlow maintains synchronized internal representations to support:

- Fast application queries.
- Context retrieval.
- AI workflows.
- Daily cockpit generation.
- Historical analysis.

ActFlow must distinguish between synchronized information and information modified directly by an authorized user.

## 2.2 Modular integration architecture

Gmail and Calendar should have separate integration modules.

They can share infrastructure for:

- OAuth management.
- Token encryption.
- Background job scheduling.
- Retry handling.
- Logging.
- Synchronization state.
- Error reporting.

They should not share provider-specific synchronization logic.

## 2.3 Asynchronous synchronization

Initial synchronization and large data retrieval operations should run in background workers.

The frontend should not wait for large synchronization operations to finish.

## 2.4 Incremental synchronization

After initial synchronization, ActFlow should retrieve only changed data where the provider supports incremental synchronization.

This reduces:

- API consumption.
- Synchronization time.
- Background processing cost.
- Duplicate database writes.

## 2.5 External execution is separate from synchronization

Reading Gmail and Calendar data is different from modifying them.

Synchronization workflows must not automatically gain permission to send emails or modify calendar events.

External execution remains subject to the approval architecture defined in `SECURITY_DESIGN.md` and `AGENT_DESIGN.md`.

---

# 3. High-Level Integration Architecture

## 3.1 Logical architecture

The integration system contains these components:

| Component | Responsibility |
|---|---|
| OAuth Manager | Authorization and credential lifecycle |
| Integration Registry | Tracks connected Google accounts |
| Gmail Adapter | Communicates with Gmail API |
| Calendar Adapter | Communicates with Calendar API |
| Token Manager | Encrypts, decrypts, refreshes credentials |
| Sync Coordinator | Creates and coordinates synchronization jobs |
| Sync Workers | Execute provider synchronization |
| Data Normalizer | Converts external records into internal models |
| Persistence Layer | Stores synchronized records |
| Change Detector | Identifies updated or deleted records |
| Execution Service | Performs approved external operations |
| Integration Monitor | Tracks integration health and failures |

## 3.2 Integration data flow

1. User connects a Google account.
2. OAuth Manager completes authorization.
3. Token Manager securely stores credentials.
4. Integration Registry marks the integration connected.
5. Sync Coordinator schedules initial synchronization.
6. Background workers retrieve provider data.
7. Data Normalizer converts provider responses.
8. Persistence Layer stores synchronized records.
9. Sync State records synchronization progress.
10. Future changes are detected through provider-supported mechanisms.
11. Incremental synchronization updates internal records.

## 3.3 Integration boundaries

The application should interact with internal integration services rather than calling Gmail or Calendar APIs directly from:

- Frontend components.
- LLM prompts.
- LangGraph nodes without controlled tool interfaces.
- Unrelated business modules.

This keeps external API behavior inside a defined backend boundary.

---

# 4. Google OAuth Integration

## 4.1 Purpose

OAuth allows ActFlow to access the user's Gmail and Calendar information with explicit authorization.

The OAuth implementation must follow the security requirements in `SECURITY_DESIGN.md`.

## 4.2 Connection lifecycle

The expected lifecycle is:

1. User opens integration settings.
2. User selects Connect Google.
3. Backend creates an OAuth authorization request.
4. User is redirected to Google's authorization page.
5. User grants the requested permissions.
6. Google redirects to the backend callback.
7. Backend validates the callback.
8. Backend exchanges the authorization code.
9. Backend retrieves granted scopes and account information.
10. Credentials are encrypted and stored.
11. Integration status is updated.
12. Initial synchronization is scheduled.

## 4.3 OAuth scopes

Scopes should be selected according to actual MVP functionality.

Potential scope categories include:

| Capability | Scope requirement |
|---|---|
| Read email messages | Gmail read access |
| Read email metadata | Gmail metadata access |
| Create email drafts | Gmail draft access |
| Send approved emails | Gmail send access |
| Read calendar events | Calendar event read access |
| Create calendar events | Calendar event write access |
| Modify calendar events | Calendar event write access |

The exact Google scope strings must be verified against the selected Gmail and Calendar API operations before implementation.

Do not request broad permissions simply because they may be useful in a future release.

## 4.4 Scope separation

ActFlow should maintain a clear distinction between:

- Scopes required for reading.
- Scopes required for drafting.
- Scopes required for external execution.

Where the provider's OAuth model and application architecture permit, permissions should be requested only when the corresponding feature requires them.

## 4.5 Integration records

Each integration record should track:

- Integration identifier.
- Workspace identifier.
- Provider.
- Connected Google account.
- Connection status.
- Granted scopes.
- Credential reference.
- Last successful synchronization.
- Last synchronization error.
- Creation timestamp.
- Updated timestamp.

Raw OAuth credentials must not be exposed through integration APIs.

---

# 5. Integration Registry

## 5.1 Purpose

The Integration Registry maintains the state of connected external services.

It acts as the internal source of truth for integration status.

## 5.2 Integration states

Suggested lifecycle:

| Status | Meaning |
|---|---|
| Pending Authorization | OAuth process started |
| Connected | Authorization completed |
| Syncing | Initial or incremental sync running |
| Healthy | Recent synchronization successful |
| Degraded | Some operations are failing |
| Reauthorization Required | Credentials are no longer usable |
| Disconnected | User disconnected integration |
| Error | Integration encountered an unrecoverable error |

These states should be modeled consistently across the backend and frontend.

## 5.3 Integration health

The application should expose useful integration health information:

- Connected account.
- Current status.
- Last successful sync.
- Last attempted sync.
- Synchronization progress where available.
- Error requiring user attention.

The frontend should not display sensitive credential information.

---

# 6. Gmail Integration Architecture

## 6.1 Purpose

Gmail integration provides email intelligence to ActFlow.

It enables:

- Email synchronization.
- Email thread retrieval.
- Email classification.
- Email summarization.
- Email search.
- Contextual email drafting.
- Approval-gated email sending.

## 6.2 Gmail module responsibilities

The Gmail module should handle:

1. Gmail API communication.
2. Message retrieval.
3. Thread retrieval.
4. Message metadata extraction.
5. Label and status synchronization.
6. Incremental synchronization.
7. Change notifications where supported.
8. Draft creation.
9. Approved email sending.
10. Provider error handling.

## 6.3 Internal email representation

Gmail data should be normalized into ActFlow's internal database model.

### Email Thread

Represents a logical email conversation.

Suggested fields:

- Thread identifier.
- Workspace identifier.
- Integration identifier.
- Provider thread identifier.
- Subject.
- Participants.
- Latest message timestamp.
- Thread summary.
- Classification.
- Synchronization metadata.

### Email Message

Represents an individual message within a thread.

Suggested fields:

- Message identifier.
- Thread identifier.
- Provider message identifier.
- Sender.
- Recipients.
- CC recipients.
- Subject.
- Body representation.
- Received timestamp.
- Sent timestamp where applicable.
- Labels.
- Attachment metadata.
- Provider state.
- Last synchronized timestamp.

The database schema remains the authoritative specification for final field definitions.

## 6.4 Email synchronization strategy

The Gmail integration should support two synchronization modes.

### A. Initial synchronization

Performed after the user connects Gmail.

Process:

1. Validate the integration.
2. Retrieve the authorized Gmail account.
3. Determine the initial synchronization range.
4. Retrieve matching message and thread data.
5. Normalize the provider response.
6. Persist records.
7. Store synchronization checkpoints.
8. Continue until the selected initial range is processed.
9. Mark initial synchronization complete.

Initial synchronization should be bounded by an explicitly defined product retention and history policy.

ActFlow should not assume that it must import the user's entire Gmail history.

### B. Incremental synchronization

Performed after initial synchronization.

Process:

1. Read the last successful synchronization checkpoint.
2. Request changed Gmail data.
3. Identify new and updated messages.
4. Retrieve additional required message details.
5. Update internal records.
6. Process relevant state changes.
7. Persist the new checkpoint.
8. Record synchronization results.

The synchronization checkpoint must only advance after the corresponding data has been safely processed.

#### Bounded and resumable pagination

A synchronization invocation reads a bounded number of provider pages. When the budget is exhausted while the provider still reports a continuation, the read is **not** a checkpoint: ActFlow stores the provider's own continuation for the page that was not read, together with the query it belongs to (the `startHistoryId` of a history query, or the profile `historyId` captured before a full listing's first page), and the checkpoint stays where it was. The next invocation resumes at that page.

Consequences that must be preserved by any future change:

- The continuation is written only after the pages already read are committed, so a crash can lose progress but can never skip records.
- A resuming full listing commits the baseline captured at its first page, so changes that arrived during the scan are replayed rather than missed.
- An unusable page token or an expired history cursor restarts that read from a fresh baseline; re-reading is idempotent, so this wastes work at worst.
- A transient provider failure keeps the continuation for the next attempt and is never reported as a completed sync.
- A continuation belongs to one mailbox and is discarded if it cannot be proven replayable (unknown mode, missing query cursor, or older than the configured freshness window).
- Two interleaved syncs can never lower a committed checkpoint.

## 6.5 Email thread reconstruction

Gmail organizes messages into threads.

ActFlow should preserve this relationship.

When multiple messages belong to the same thread:

- Associate them with one internal thread.
- Preserve individual message records.
- Maintain message ordering.
- Track the latest relevant activity.
- Update thread-level summaries when necessary.

The system should not treat every message as an unrelated conversation.

## 6.6 Email classification

After synchronization, email intelligence workflows can classify relevant messages.

Initial categories:

1. Awaiting Founder Action.
2. Awaiting External Action.
3. Informational.

Classification should be stored separately from the raw provider message.

This allows ActFlow to reclassify messages without changing their original content.

## 6.7 Email summaries

Summaries should be generated through a controlled AI workflow.

A summary should:

- Reflect the available thread content.
- Preserve important dates and commitments.
- Distinguish explicit requests from inferred requests.
- Avoid inventing missing information.
- Be linked to its source thread.
- Be refreshed when relevant thread content changes.

## 6.8 Email search

Email search should support application-level filtering such as:

- Subject.
- Sender.
- Recipient.
- Date range.
- Classification.
- Thread status.
- Relevant keywords.

Where appropriate, provider-side search can reduce the amount of data retrieved.

The application must still enforce workspace and integration ownership.

---

# 7. Gmail Change Detection

## 7.1 Purpose

ActFlow must detect changes that occur directly in Gmail after initial synchronization.

Examples:

- New incoming messages.
- New sent messages.
- Updated labels.
- Read-state changes.
- Deleted messages.

## 7.2 Notification-based synchronization

Gmail supports push notifications through its watch mechanism.

The integration may use Google Cloud Pub/Sub notifications to trigger incremental synchronization.

The notification should be treated as a signal that changes may exist, not as a complete representation of the changed email content.

## 7.3 Notification workflow

1. Register the Gmail watch.
2. Store the watch expiration information.
3. Receive a provider notification.
4. Validate the notification and its expected origin.
5. Identify the affected integration.
6. Schedule an incremental synchronization job.
7. Retrieve actual changes from Gmail.
8. Update internal records.
9. Advance the synchronization checkpoint.
10. Record the processing result.

## 7.4 Watch renewal

Gmail watch registrations expire and must be renewed.

The system should:

- Track expiration.
- Schedule renewal before expiry.
- Record renewal failures.
- Use fallback synchronization if notifications are temporarily unavailable.

## 7.5 Duplicate notifications

Notifications may be repeated or delivered close together.

Synchronization jobs should therefore be idempotent.

The system must not create duplicate internal email messages because it received duplicate notifications.

---

# 8. Email Drafting and Sending

## 8.1 Draft generation

Email Draft Generation is an AI workflow.

It uses:

- User intent.
- Relevant email thread.
- Relevant business memory.
- Communication preferences.

The output is a draft, not a sent email.

## 8.2 Draft lifecycle

Suggested lifecycle:

**Generated → User Reviewed → Proposed → Pending Approval → Approved → Sent / Failed**

The exact application statuses should be consistent with the action and approval data model.

## 8.3 Draft persistence

Draft content should be stored internally before external execution.

This enables:

- User editing.
- Approval review.
- Version tracking.
- Retry handling.
- Auditability.

## 8.4 Sending workflow

1. User requests an email draft.
2. ActFlow retrieves relevant thread context.
3. AI generates the draft.
4. User reviews or edits it.
5. ActFlow creates a proposed action.
6. User explicitly approves the complete payload.
7. Backend validates approval.
8. Gmail execution service sends the email.
9. Provider response is recorded.
10. Execution state is updated.
11. Audit event is created.

## 8.5 Sending safeguards

Before sending:

- Validate the integration.
- Validate recipient information.
- Validate the approved payload.
- Confirm approval status.
- Prevent duplicate execution.
- Record the provider result.

The agent must never send an email merely because its own reasoning concluded that sending would be helpful.

---

# 9. Google Calendar Integration Architecture

## 9.1 Purpose

Calendar integration gives ActFlow access to scheduling and meeting context.

It supports:

- Event synchronization.
- Daily schedule generation.
- Meeting preparation.
- Conflict identification.
- Event updates through approved actions.
- Calendar-aware assistant responses.

## 9.2 Calendar module responsibilities

The Calendar module handles:

1. Calendar API communication.
2. Calendar event retrieval.
3. Event normalization.
4. Attendee synchronization.
5. Recurring event handling.
6. Incremental synchronization.
7. Change notifications where supported.
8. Calendar conflict analysis.
9. Proposed event creation.
10. Approved event modification.

## 9.3 Internal event representation

A normalized calendar event should contain:

- Internal event identifier.
- Workspace identifier.
- Integration identifier.
- Provider event identifier.
- Calendar identifier.
- Event title.
- Description.
- Start timestamp.
- End timestamp.
- Timezone.
- Location where available.
- Attendee information.
- Organizer information.
- Event status.
- Recurrence information.
- Provider update timestamp.
- Last synchronized timestamp.

Final field definitions must remain consistent with `DATABASE_SCHEMA.md`.

## 9.4 Initial synchronization

After calendar authorization:

1. Identify the connected calendar account.
2. Identify calendars available to the authorized integration.
3. Apply the configured calendar selection policy.
4. Determine the initial synchronization window.
5. Retrieve relevant events.
6. Normalize event records.
7. Persist events and attendees.
8. Store synchronization checkpoints.
9. Mark initial synchronization complete.

The initial date range must be configurable and aligned with the MVP requirements.

## 9.5 Incremental synchronization

After initial synchronization:

1. Retrieve the previous synchronization checkpoint.
2. Request events changed since that checkpoint.
3. Process new events.
4. Update changed events.
5. Process cancellation or deletion states.
6. Update attendee information.
7. Persist the new checkpoint.
8. Record synchronization results.

## 9.6 Timezone handling

Timezone correctness is essential.

ActFlow must distinguish between:

- User timezone.
- Calendar timezone.
- Event timezone.
- Stored timestamp representation.

Store timestamps in a consistent normalized representation while preserving the timezone information needed to display and interpret events correctly.

Daily Workspace boundaries must use the user's configured local timezone.

For example, the start of a Daily Workspace must not be calculated using UTC midnight if the user's local date differs.

## 9.7 Recurring events

Recurring calendar events require special handling.

The integration must distinguish between:

- Recurring event definitions.
- Individual event instances.
- Modified instances.
- Cancelled instances.

The system should avoid creating duplicate event records when retrieving recurring event instances.

## 9.8 Attendee synchronization

Attendees should be stored as structured event relationships.

Relevant fields may include:

- Display name.
- Email address.
- Response status.
- Organizer status.
- Optional attendee metadata.

Participant identity matching should be handled by the Meeting Intelligence workflow rather than assumed from email address alone.

---

# 10. Calendar Change Detection

## 10.1 Purpose

ActFlow must detect changes made directly in Google Calendar.

Examples:

- New meetings.
- Rescheduled meetings.
- Cancelled meetings.
- Updated attendees.
- Changed meeting descriptions.

## 10.2 Notification mechanism

Google Calendar supports push notifications through its watch mechanism.

Notifications should trigger incremental synchronization.

They should not be treated as complete event records.

## 10.3 Notification workflow

1. Register the calendar watch.
2. Store channel and resource metadata.
3. Receive a notification.
4. Validate the expected channel and resource.
5. Identify the affected integration.
6. Schedule synchronization.
7. Retrieve changed event data.
8. Update internal records.
9. Persist the new synchronization state.
10. Record processing results.

## 10.4 Watch renewal

Calendar notification channels have an expiration lifecycle.

The integration must:

- Track channel expiration.
- Renew channels before expiry.
- Record renewal failures.
- Use scheduled incremental synchronization as a fallback.

## 10.5 Duplicate and missing notifications

The system must tolerate:

- Duplicate notifications.
- Delayed notifications.
- Notifications arriving out of order.
- Temporary notification loss.

Provider synchronization checkpoints remain the basis for recovering actual data changes.

---

# 11. Synchronization Coordinator

## 11.1 Purpose

The Sync Coordinator manages synchronization jobs across connected integrations.

It should be implemented as a reusable application service.

## 11.2 Responsibilities

- Schedule initial synchronization.
- Schedule incremental synchronization.
- Create background jobs.
- Track job state.
- Prevent duplicate active jobs where appropriate.
- Record synchronization progress.
- Coordinate retries.
- Update integration health.

## 11.3 Job types

| Job | Purpose |
|---|---|
| Gmail Initial Sync | Initial email import |
| Gmail Incremental Sync | Retrieve changed emails |
| Gmail Watch Renewal | Renew notification registration |
| Calendar Initial Sync | Initial event import |
| Calendar Incremental Sync | Retrieve changed events |
| Calendar Watch Renewal | Renew notification registration |
| Manual Sync | User-requested synchronization |

## 11.4 Job lifecycle

Suggested lifecycle:

**Queued → Running → Succeeded / Partially Succeeded / Failed / Cancelled**

## 11.5 Job metadata

Every job should record:

- Job identifier.
- Workspace identifier.
- Integration identifier.
- Provider.
- Job type.
- Trigger source.
- Start timestamp.
- Completion timestamp.
- Status.
- Checkpoint information.
- Records processed.
- Error details.

## 11.6 Concurrency

The system should avoid unsafe concurrent synchronization operations for the same integration and synchronization stream.

Concurrency controls should prevent:

- Conflicting checkpoint updates.
- Duplicate writes.
- Unnecessary provider API usage.
- Overlapping jobs corrupting synchronization state.

---

# 12. Synchronization State Management

## 12.1 Purpose

Synchronization state records how much external data has been successfully processed.

It is essential for incremental synchronization and recovery.

## 12.2 State fields

A synchronization state record may contain:

- Integration identifier.
- Resource type.
- Sync cursor or provider checkpoint.
- Last attempted synchronization.
- Last successful synchronization.
- Current job identifier.
- Status.
- Last error.
- Updated timestamp.

## 12.3 Checkpoint rules

- Checkpoints must be stored durably.
- Checkpoints must not advance before required records are persisted.
- Failed synchronization must preserve a recoverable state.
- Duplicate provider records must be handled idempotently.
- Checkpoint updates must be protected against concurrent jobs.

## 12.4 Gmail checkpoint

Gmail synchronization can use its provider-supported history mechanism.

The integration should persist the relevant history checkpoint and use it for incremental change retrieval.

If the checkpoint becomes invalid or unavailable, the system must perform an appropriate recovery synchronization.

## 12.5 Calendar checkpoint

Calendar synchronization should use the provider-supported synchronization token mechanism.

If a synchronization token becomes invalid, the integration must recover through a fresh synchronization for the configured range.

---

# 13. Data Normalization and Persistence

## 13.1 Purpose

Provider-specific data structures should not leak throughout the application.

The integration adapters should convert external data into stable internal representations.

## 13.2 Normalization process

1. Receive provider response.
2. Validate required fields.
3. Convert provider identifiers into internal references.
4. Normalize timestamps.
5. Normalize participants.
6. Normalize event or email state.
7. Preserve required provider metadata.
8. Persist through application repositories.

## 13.3 Provider identifier preservation

Store external identifiers separately from internal primary keys.

This supports:

- Reconciliation.
- Incremental updates.
- Provider API operations.
- Duplicate prevention.
- Debugging.

## 13.4 Upsert behavior

Synchronization should use idempotent upsert behavior.

If a provider record already exists:

- Update the existing record.
- Preserve its internal identifier.
- Update synchronization metadata.
- Avoid creating duplicates.

## 13.5 Deletions and cancellations

Provider-side deletions and cancellations should be represented accurately.

The application must distinguish between:

- A cancelled event.
- A deleted event.
- A missing event caused by incomplete synchronization.
- A temporarily inaccessible record.

Do not delete internal records merely because they were absent from one partial API response.

---

# 14. Integration with Agent Workflows

## 14.1 Purpose

The integration modules supply data and controlled operations to the agent architecture.

Agents should not directly manage provider authentication or synchronization checkpoints.

## 14.2 Workflow mapping

| Agent workflow | Gmail integration | Calendar integration |
|---|---|---|
| Daily Assistant | Email retrieval | Schedule retrieval |
| General Assistant | Relevant email retrieval | Relevant event retrieval |
| Morning Briefing | Priority email context | Today's schedule |
| Meeting Preparation | Relevant email threads | Event and attendee details |
| Email Intelligence | Message and thread retrieval | Not normally required |
| Email Draft Generation | Thread retrieval and draft execution path | Not normally required |
| Action Proposal | Source email references | Source event references |
| Execution Service | Approved email sending | Approved event changes |

## 14.3 Context retrieval

Agent workflows should retrieve normalized internal records wherever possible.

The integration adapter should be called when:

- Fresh provider data is required.
- A synchronization operation is necessary.
- An approved external operation must execute.

This avoids unnecessary direct provider API calls during ordinary conversations.

## 14.4 Freshness requirements

Different workflows require different freshness levels.

Examples:

- Daily cockpit: recent synchronized schedule and email state.
- Meeting preparation: sufficiently fresh event and participant information.
- Email draft: current thread context.
- Email sending: current integration and approval state.

The application should define when provider data must be refreshed before proceeding.

---

# 15. Error Handling

## 15.1 Error categories

| Error | Expected behavior |
|---|---|
| Invalid OAuth credentials | Request reauthorization |
| Expired access token | Attempt secure token refresh |
| Revoked permission | Mark integration as requiring reauthorization |
| Provider rate limit | Apply bounded backoff |
| Provider outage | Retry when appropriate |
| Invalid sync checkpoint | Start recovery synchronization |
| Invalid provider response | Record and reject invalid data |
| Network timeout | Retry according to operation policy |
| Duplicate notification | Deduplicate or safely reprocess |
| Database failure | Preserve recoverable synchronization state |

## 15.2 Retry policy

Retries should use bounded exponential backoff with jitter where appropriate.

The system should distinguish between:

- Temporary errors.
- Permanent authorization errors.
- Invalid requests.
- Rate limits.
- Provider outages.

Do not retry permanent errors indefinitely.

## 15.3 Partial synchronization

A synchronization job may partially succeed.

The system must record:

- Successfully processed records.
- Failed records where identifiable.
- Checkpoint status.
- Recovery requirements.

The integration must not report complete success if required data remains unprocessed.

## 15.4 User-facing errors

Errors should be understandable.

Examples:

- Gmail authorization expired.
- Calendar synchronization temporarily unavailable.
- Initial synchronization is still running.
- Google service is temporarily unavailable.

Do not expose raw provider error payloads or credentials.

---

# 16. Rate Limits and Quota Management

## 16.1 Purpose

Google APIs impose usage limits and quotas.

ActFlow must manage provider requests efficiently.

## 16.2 Required controls

- Batch compatible retrieval operations where supported.
- Avoid unnecessary repeated requests.
- Use incremental synchronization.
- Apply bounded retries.
- Respect provider retry instructions.
- Avoid overlapping synchronization jobs.
- Track API failures and quota errors.

## 16.3 Request prioritization

When provider capacity is constrained, prioritize operations according to product importance.

Suggested order:

1. User-requested operations.
2. Upcoming meeting preparation.
3. Daily Workspace freshness.
4. Routine incremental synchronization.
5. Non-urgent background refresh.

The exact scheduling policy should be tuned through monitoring.

---

# 17. Integration Disconnection

## 17.1 Purpose

Users must be able to disconnect Gmail or Calendar independently.

## 17.2 Disconnection workflow

1. User requests disconnection.
2. Backend verifies ownership.
3. Integration is marked as disconnecting.
4. New synchronization jobs are prevented.
5. Active jobs are cancelled or safely terminated.
6. Provider credentials are revoked where supported.
7. Stored credentials are removed.
8. Integration state is updated.
9. User receives confirmation.

## 17.3 Previously synchronized data

The product must define whether previously synchronized records remain available after disconnection.

Disconnection must not silently be treated as full account deletion.

The retention policy should be consistent across:

- Emails.
- Calendar events.
- Derived summaries.
- Embeddings.
- Cached records.
- Related memory references.

---

# 18. Security Requirements

All integration functionality must follow `SECURITY_DESIGN.md`.

Additional integration-specific requirements:

- Google tokens are encrypted at rest.
- Tokens are decrypted only inside trusted backend services.
- Frontend never receives refresh tokens.
- OAuth callbacks validate state.
- Provider notifications are validated.
- Webhook endpoints do not trust unverified payloads.
- Integration jobs enforce workspace ownership.
- External operations require approval.
- Provider responses are validated.
- Email and calendar content are treated as untrusted input.
- Integration logs exclude sensitive credentials and unnecessary message content.

---

# 19. Observability and Monitoring

## 19.1 Integration metrics

Track:

- Initial sync duration.
- Incremental sync duration.
- Records processed.
- Synchronization success rate.
- Synchronization failure rate.
- Provider API latency.
- Provider quota errors.
- Token refresh failures.
- Watch renewal failures.
- Job retry counts.
- Last successful synchronization.

## 19.2 Trace information

Every synchronization operation should have:

- Job identifier.
- Integration identifier.
- Workspace reference.
- Provider.
- Job type.
- Trace identifier.
- Start and completion timestamps.
- Outcome.

## 19.3 Alerts

Potential alerts:

- Repeated token refresh failure.
- Integration disconnected unexpectedly.
- Synchronization checkpoint invalid.
- Watch renewal failure.
- Repeated synchronization failures.
- Excessive provider quota errors.
- Unusually long-running synchronization.

---

# 20. Testing Strategy

## 20.1 OAuth tests

- Valid authorization succeeds.
- Invalid state is rejected.
- Invalid callback is rejected.
- Missing required scopes are detected.
- Token encryption is verified.
- Token refresh is handled correctly.
- Revoked credentials trigger reauthorization.

## 20.2 Gmail tests

- Initial synchronization imports expected records.
- Incremental synchronization processes changes.
- Threads are reconstructed correctly.
- Duplicate messages are not created.
- Classification is stored independently.
- Watch notifications trigger synchronization.
- Deleted or updated messages are handled correctly.

## 20.3 Calendar tests

- Initial synchronization imports expected events.
- Incremental synchronization processes changes.
- Recurring events are represented correctly.
- Attendee relationships are preserved.
- Timezone conversion is correct.
- Cancelled events are handled correctly.
- Duplicate notifications do not create duplicate events.

## 20.4 Reliability tests

- Provider timeout.
- Rate limiting.
- Temporary outage.
- Invalid checkpoint.
- Partial synchronization.
- Worker interruption.
- Concurrent synchronization.
- Token refresh failure.

## 20.5 Execution tests

- Draft creation does not send email.
- Sending requires approval.
- Calendar modifications require approval.
- Changed payload invalidates previous approval.
- Duplicate external execution is prevented where supported.
- Provider execution results are accurately recorded.

---

# 21. MVP Implementation Roadmap

## Phase 1 — Integration Foundation

Implement:

- Integration Registry.
- Google OAuth flow.
- Token encryption.
- Integration status APIs.
- Secure credential access.
- Background job infrastructure.

## Phase 2 — Gmail Integration

Implement:

- Gmail adapter.
- Initial synchronization.
- Email and thread persistence.
- Incremental synchronization.
- Email search.
- Email classification integration.

## Phase 3 — Calendar Integration

Implement:

- Calendar adapter.
- Initial synchronization.
- Event and attendee persistence.
- Incremental synchronization.
- Timezone handling.
- Recurring event handling.

## Phase 4 — Change Notifications

Implement:

- Gmail watch registration.
- Calendar watch registration.
- Notification endpoints.
- Watch renewal.
- Incremental sync triggers.
- Fallback synchronization.

## Phase 5 — AI and Execution Integration

Implement:

- Email Intelligence.
- Morning Briefing data retrieval.
- Meeting Preparation data retrieval.
- Email Draft Generation.
- Approval-gated email execution.
- Approval-gated calendar modifications.

## Phase 6 — Reliability and Hardening

Implement:

- Retry policies.
- Integration monitoring.
- Checkpoint recovery.
- Quota management.
- Disconnection workflows.
- Integration regression tests.

---

# 22. Open Design Decisions

| Decision | Status |
|---|---|
| Exact Gmail OAuth scopes | To be finalized |
| Exact Calendar OAuth scopes | To be finalized |
| Initial email history range | To be finalized |
| Initial calendar history range | To be finalized |
| Email body retention policy | To be finalized |
| Attachment processing in MVP | To be finalized |
| Google Pub/Sub deployment configuration | To be finalized |
| Notification renewal schedule | To be finalized |
| Calendar selection policy | To be finalized |
| Recurring event storage strategy | To be finalized |
| Synchronization frequency | To be finalized |
| Provider quota thresholds | To be finalized |
| Integration disconnection retention behavior | To be finalized |
| Automated commitment extraction from Gmail | Unresolved MVP scope decision |

These decisions must be finalized before production integration deployment.

---

# 23. Integration Definition of Done

- [ ] Integration Registry is implemented.
- [ ] Google OAuth authorization works.
- [ ] OAuth state validation is implemented.
- [ ] Tokens are encrypted at rest.
- [ ] Gmail initial synchronization works.
- [ ] Gmail incremental synchronization works.
- [ ] Email threads are reconstructed correctly.
- [ ] Gmail synchronization checkpoints are persisted.
- [ ] Calendar initial synchronization works.
- [ ] Calendar incremental synchronization works.
- [ ] Calendar timezone handling is correct.
- [ ] Recurring events are handled.
- [ ] Attendee information is synchronized.
- [ ] Provider notifications are validated.
- [ ] Notification renewal is implemented.
- [ ] Synchronization jobs are idempotent.
- [ ] Retry and recovery behavior is tested.
- [ ] Integration health is visible.
- [ ] Email drafting is separated from sending.
- [ ] Email execution requires approval.
- [ ] Calendar modification requires approval.
- [ ] Integration disconnection is supported.
- [ ] Sensitive integration data is excluded from logs.
- [ ] Workspace ownership is enforced throughout integration workflows.

---

# 24. Final Integration Architecture Definition

ActFlow uses separate Gmail and Google Calendar adapters behind a common integration infrastructure.

OAuth Manager handles authorization, Token Manager protects credentials, and Integration Registry maintains connection state.

The Sync Coordinator schedules background synchronization. Provider-specific workers perform initial and incremental synchronization, while notification mechanisms trigger additional updates.

External data is normalized into ActFlow's internal database and made available to authorized application and agent workflows.

Email sending and calendar modification are handled separately through approval-gated execution services.

The architecture preserves Google as the external source of truth while providing ActFlow with a reliable, queryable representation of business communication and scheduling information.

---

**End of Integration Design Specification**