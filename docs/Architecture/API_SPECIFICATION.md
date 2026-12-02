# API_SPECIFICATION.md

# ActFlow — Backend API Specification

**Document:** API Specification  
**Version:** 1.0  
**Product:** ActFlow  
**Backend:** FastAPI  
**API Style:** REST  
**Database:** PostgreSQL 16  
**Status:** Initial API Design

---

# 1. Purpose

This document defines the API contract between the ActFlow frontend and backend.

It specifies:

- API conventions.
- Authentication and authorization.
- User and workspace endpoints.
- Google integration endpoints.
- Daily Workspace endpoints.
- Conversation and messaging endpoints.
- Email and calendar endpoints.
- Tasks and commitments endpoints.
- Shared memory endpoints.
- AI workflow endpoints.
- Approval and execution endpoints.
- Audit endpoints.
- Error handling.
- Pagination and filtering.
- Security requirements.

The API should expose business capabilities rather than exposing internal database operations directly.

---

# 2. API Design Principles

## 2.1 RESTful structure

Use resource-oriented endpoints.

Examples of resources:

- Users.
- Workspaces.
- Daily Workspaces.
- Conversations.
- Messages.
- Emails.
- Calendar events.
- Tasks.
- Commitments.
- Memories.
- Proposed actions.
- Approvals.

## 2.2 Consistent response structure

Responses should use consistent conventions for:

- Successful operations.
- Validation failures.
- Authentication failures.
- Authorization failures.
- Missing resources.
- Integration failures.
- Internal errors.

## 2.3 Backend ownership

The backend is responsible for:

- Business logic.
- Data validation.
- Authorization.
- Database operations.
- Integration access.
- AI workflow orchestration.
- Approval enforcement.
- External action execution.

The frontend must not directly access PostgreSQL, Redis, OAuth credentials, or external provider credentials.

## 2.4 Environment isolation

Daily and General conversations must remain separate at the API level.

The backend must verify the environment and ownership of every conversation request.

## 2.5 Explicit external execution

An AI-generated proposal is not permission to execute an action.

External actions require a separate approval operation and backend authorization validation.

---

# 3. API Base Structure

The API should use a versioned base path.

**Base path:** `/api/v1`

All application endpoints should be grouped under this version.

The version prefix allows future API changes without unexpectedly breaking existing clients.

## 3.1 Resource groups

| Resource group | Responsibility |
|---|---|
| Auth | Authentication and sessions |
| Users | User profile and preferences |
| Workspaces | Workspace management |
| Integrations | Google OAuth and connection status |
| Daily Workspace | Date-specific workspace data |
| Conversations | Daily and General conversations |
| Messages | Conversation messages |
| Emails | Email intelligence |
| Calendar | Calendar events and meetings |
| Tasks | Task management |
| Commitments | Commitment management |
| Memory | Shared business memory |
| AI | AI workflow requests |
| Actions | Proposed actions and execution |
| Approvals | Human approval |
| Audit | Execution history |
| Jobs | Background workflow status |
| Health | Application health checks |

---

# 4. Authentication and Authorization

## 4.1 Authentication model

Every protected API request must be associated with an authenticated user.

The implemented mechanism is application-managed bcrypt registration/login and signed Bearer JWTs. Claims require a UUID subject, integer expiry/issuance times, and persisted token version. Every protected request validates the active nondeleted user and version; authenticated logout revokes previously issued sessions by incrementing that version. No refresh endpoint is implemented.

Registration requires at least 12 characters and at most 72 UTF-8 bytes. Login accepts existing short passwords while enforcing the same byte ceiling without truncation. Login/registration have bounded process-local throttling; multi-worker deployment requires a trusted shared edge limiter. Admin and employee authorization is resolved from backend memberships, never self-declared token/client role fields (ADR-015).

## 4.2 Authentication responsibilities

The authentication module handles:

- User registration.
- Sign-in.
- Session establishment.
- Session validation.
- Sign-out.
- Current user retrieval.

## 4.3 Authorization responsibilities

Every protected operation must verify:

1. The user is authenticated.
2. The resource exists.
3. The resource belongs to the user's workspace.
4. The user has permission to perform the requested operation.
5. The operation is valid for the resource's current state.

The backend must not trust workspace identifiers or user identifiers supplied by the frontend without verification.

## 4.4 Authentication endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| POST | `/auth/register` | Register a user, if application-managed registration is used |
| POST | `/auth/login` | Authenticate a user, if application-managed login is used |
| POST | `/auth/logout` | End the current session |
| GET | `/auth/me` | Retrieve the authenticated user |

If an external identity provider is selected, the registration and login routes should follow that provider's supported authentication flow rather than duplicating its responsibilities.

---

# 5. User and Workspace APIs

## 5.1 User endpoints

The profile/preferences/account-deletion endpoints in this subsection are planned, not implemented. Current identity retrieval is `/auth/me`.

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/users/me` | Retrieve current user profile |
| PATCH | `/users/me` | Update supported profile information |
| GET | `/users/me/preferences` | Retrieve user preferences |
| PATCH | `/users/me/preferences` | Update user preferences |
| DELETE | `/users/me` | Initiate account deletion |

### User profile information

The profile response may include:

- User identifier.
- Name.
- Email.
- Account status.
- Workspace reference.
- Creation timestamp.

Sensitive authentication information must never be returned.

### Preferences

Preference updates may include:

- Timezone.
- Working hours.
- Communication preferences.
- Decision preferences.
- Notification preferences.

The backend must validate timezone identifiers and supported preference structures.

## 5.2 Workspace endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET/POST | `/organizations` | List authorized organizations / create an organization with one Admin |
| GET/PATCH/DELETE | `/organizations/{organization_id}` | Authorized organization metadata; Admin settings or soft deletion |
| GET | `/organizations/{organization_id}/access` | Authoritative role/environment, assigned workspace or null, creation capability |
| GET/POST | `/organizations/{organization_id}/members` | Admin employee roster / explicit employee enrollment |
| PATCH/DELETE | `/organizations/{organization_id}/members/{user_id}` | Admin permission/status changes or employee removal |
| POST | `/organizations/{organization_id}/members/{user_id}/transfer-admin` | Transfer authority to a separate registered non-employee identity |
| GET/POST | `/organizations/{organization_id}/invitations` | Admin invitation listing/creation |
| DELETE | `/organizations/{organization_id}/invitations/{invitation_id}` | Admin invitation cancellation |
| POST | `/invitations/accept` | Authenticated matching employee identity accepts a token |
| GET/POST | `/organizations/{organization_id}/workspaces` | Admin full metadata / employee assigned metadata; capability-gated creation |
| GET | `/organizations/{organization_id}/workspaces/{workspace_id}` | Admin metadata access without employee membership |
| GET/PATCH | `/workspaces/{workspace_id}` | Employee assigned-workspace GET; separate Admin-only PATCH |
| GET/POST | `/organizations/{organization_id}/workspaces/{workspace_id}/members` | Eligible workspace roster / explicit Admin assignment |
| PATCH/DELETE | `/organizations/{organization_id}/workspaces/{workspace_id}/members/{user_id}` | Admin reassignment destination / removal |
| GET | `/organizations/{organization_id}/users/{user_id}/workspace-memberships` | Admin or that same employee assignment/history |
| GET | `/organizations/{organization_id}/audit-events` | Admin audit page (`limit` 1..100, `offset` >=0) |

Effective access returns `{organization_id, role: "admin"|"member", environment: "admin"|"employee", workspace_id: UUID|null, can_create_workspaces: boolean}`. Admin never receives an employee workspace ID. Unassigned employees cannot enter workspaces; organization membership or creation alone grants no workspace access. Employee creation requires an explicitly granted `can_create_workspaces`, false by default. Workspaces default to the legacy `general` metadata label; labels are not permissions.

Member PATCH accepts optional immutable `role`, `status` (`active`/`inactive`), and strictly boolean `can_create_workspaces`; at least one non-null field is required. Role conversion is rejected. Removal/deactivation revokes workspace membership; explicit rejoining/reactivation does not restore it. Assignment/reassignment uses a retained lifetime-unique row with content-free audit history. The deprecated `transfer-ownership` URL remains an alias only; no Owner role exists. Transfer retires the old Admin rather than converting them to employee. Organization DELETE is soft and revokes access while preserving records/audits.

---

# 6. Integration APIs

## 6.1 Integration connection endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/integrations` | List connected integrations |
| GET | `/integrations/{integration_id}` | Retrieve integration details |
| DELETE | `/integrations/{integration_id}` | Disconnect an integration |
| GET | `/integrations/{integration_id}/status` | Retrieve connection and synchronization status |

## 6.2 Google OAuth endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/integrations/google/oauth/start` | Initiate Google OAuth authorization |
| GET | `/integrations/google/oauth/callback` | Handle Google authorization callback |

The OAuth callback must validate the authorization response and protect against request forgery.

The backend is responsible for securely storing credentials.

OAuth tokens must never be returned to the frontend.

## 6.3 Supported providers

Initial providers:

- Gmail.
- Google Calendar.

The backend may represent both as integration records while maintaining provider-specific synchronization behavior.

## 6.4 Synchronization endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| POST | `/integrations/{integration_id}/sync` | Request a synchronization operation |
| GET | `/integrations/{integration_id}/sync-status` | Retrieve synchronization status |

Synchronization requests should normally enqueue background work rather than keeping the HTTP request open until every record has been processed.

The response should indicate whether the request was accepted and provide a way to inspect job status.

---

# 7. Daily Workspace APIs

## 7.1 Daily Workspace endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/daily-workspaces/{date}` | Retrieve a Daily Workspace for a date |
| POST | `/daily-workspaces/{date}/initialize` | Initialize a Daily Workspace if it does not exist |
| GET | `/daily-workspaces/{date}/cockpit` | Retrieve the daily cockpit |
| POST | `/daily-workspaces/{date}/meeting-prep` | Generate a date-bound meeting preparation conversation from a server-verified calendar event |
| GET | `/daily-workspaces/{date}/summary` | Retrieve a daily operational summary |

The date must use a clearly defined calendar-date format.

The backend interprets it using the workspace's configured timezone.

## 7.2 Daily cockpit response responsibilities

The cockpit endpoint should provide the information needed to render the selected date.

It may include:

- Daily Workspace metadata.
- Calendar events.
- Important emails.
- Tasks.
- Commitments.
- Pending approvals.
- Relevant system conversations.

The endpoint should avoid returning large email bodies or entire conversation histories when only summaries and references are required.

## 7.3 Initialization behavior

Initialization must be idempotent.

Repeated requests for the same workspace and local date must not create duplicate Daily Workspaces.

The database uniqueness constraint is the final protection against concurrent duplicate creation.

---

# 8. Conversation APIs

The conversation API supports both environments while enforcing their separate lifecycles.

## 8.1 Conversation endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/conversations` | List conversations using supported filters |
| POST | `/conversations` | Create a conversation |
| GET | `/conversations/{conversation_id}` | Retrieve conversation metadata |
| PATCH | `/conversations/{conversation_id}` | Update supported metadata |
| DELETE | `/conversations/{conversation_id}` | Delete or archive according to retention policy |

## 8.2 Conversation creation

Conversation creation must specify:

- Environment.
- Title or initial title metadata.
- Conversation type.
- Daily Workspace reference when applicable.

### Daily conversation

A Daily conversation must be associated with a valid Daily Workspace.

### General conversation

A General conversation must not be associated with a Daily Workspace.

The backend must reject invalid combinations.

Implemented create body is `{workspace_id, title?, conversation_type: "general"|"daily_user", daily_workspace_id?}`. General requires no day ID and never initializes Daily state. Daily creation requires an existing day owned by the requesting employee in that exact organization/workspace. Missing/mixed day shapes are `422`; foreign/missing authorized day is `404`. User-created `daily_system` or forged origin/creator fields are rejected. Both environments operate in the same assigned workspace, regardless of its retained daily/general label.

## 8.3 Conversation listing

Supported filters should include:

- Environment.
- Daily Workspace date.
- Conversation status.
- Creation date.
- Pagination cursor.

Examples of supported frontend use cases:

- List conversations for the selected Daily Workspace.
- List General Assistant conversations.
- Retrieve recent General conversations.
- Retrieve system-created Daily conversations.

The API must never return a Daily conversation in the General Assistant history simply because it has recent activity. Implemented GET requires `workspace_id`, defaults `conversation_type=general`, and accepts explicit `daily_workspace_id` for Daily user/system filtering. General/day filters cannot mix. Detail/history/send and General/user-Daily listing are owner-only; system-Daily ownership follows the bound day's employee. Admins cannot enter these employee endpoints. Historical status/date/cursor filters beyond this contract remain planned.

## 8.4 Conversation lifecycle

The backend should distinguish:

- User-created conversations.
- System-initialized conversations.
- Active conversations.
- Archived conversations.

System conversations must be created through authorized application workflows, not by allowing arbitrary frontend requests to impersonate system-generated records.

---

# 9. Message APIs

## 9.1 Message endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/conversations/{conversation_id}/messages` | Retrieve message history |
| POST | `/conversations/{conversation_id}/messages` | Submit a user message |
| GET | `/conversations/{conversation_id}/messages/{message_id}` | Retrieve a specific message |

## 9.2 Sending a message

When the frontend submits a message, the backend must:

1. Authenticate the user.
2. Validate conversation ownership.
3. Validate conversation environment.
4. Load relevant conversation history.
5. Resolve the appropriate workflow.
6. Retrieve relevant context.
7. Invoke the agent orchestration layer.
8. Persist the interaction.
9. Return or stream the response.

## 9.3 Message response behavior

The response may contain:

- User message identifier.
- Assistant message identifier.
- Conversation identifier.
- Response content.
- Relevant source references.
- Workflow status.
- Error information when applicable.

The frontend should not need to know internal LangGraph state structures.

## 9.4 Streaming

The API may support streaming responses for conversational workflows.

The transport can be selected during implementation, for example Server-Sent Events.

Streaming behavior should support:

- Initial response acknowledgement.
- Incremental response content.
- Completion notification.
- Controlled error reporting.

The frontend must be able to distinguish a completed response from an interrupted stream.

---

# 10. Email APIs

## 10.1 Email retrieval

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/emails` | Read-only live Gmail metadata preview with ActFlow classification |
| GET | `/emails/{email_id}` | Retrieve an email |
| GET | `/email-threads` | List email threads |
| GET | `/email-threads/{thread_id}` | Retrieve an email thread |
| GET | `/email-threads/{thread_id}/summary` | Retrieve or generate a thread summary |

## 10.2 Supported filters

The email listing API should support appropriate filters such as:

- Category.
- Date range.
- Read status.
- Sender.
- Thread.
- Search query.

For the live preview endpoint, the backend must enforce authenticated organization membership before Gmail access. It accepts `organization_id` (required), optional `start_at`/`end_at`, and `limit` (1–50; default 10). Its response contains nullable sender/subject/date metadata, snippet/labels/thread references, and the existing ActFlow classification. This preview neither persists email data nor persists credential refreshes; refreshed credentials are request-local.

## 10.3 Email classification

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/emails/categories` | Retrieve supported categories |
| POST | `/emails/{email_id}/classify` | Request classification or reclassification |

Classification should use the defined product categories:

- Awaiting Founder Action.
- Awaiting External Action.
- Informational.

The classification result should be persisted where appropriate and should remain distinguishable from the original Gmail labels.

## 10.4 Email draft generation

| Method | Endpoint | Responsibility |
|---|---|---|
| POST | `/emails/drafts` | Authenticated, user-scoped text-only draft generation; no organization, send, proposal, approval, or persistence |
| POST | `/emails/drafts/propose-send` | Create a pending `gmail.send_email` proposal from validated parameters; never approves or executes |
| GET | `/emails/drafts/{draft_id}` | Retrieve a stored draft |
| PATCH | `/emails/drafts/{draft_id}` | Update supported draft content |

Draft generation must not send the email. `POST /emails/drafts` accepts a bounded `original_email` (required `message_id`, nullable sender/subject, body preview up to 5,000 characters, optional received timestamp), purpose, optional tone, at most 10 key points (each 1–500 characters), and `max_length` from 50 to 2,000 (default 500). The authenticated endpoint returns the generated `DraftResponse`; it does not persist the draft or source context and disables LLM usage persistence for this operation.

If the generated draft is intended for external execution, `POST /emails/drafts/propose-send` accepts an authorized organization, optional authorized workspace, recipients, subject, body, optional reply/thread identifiers, and optional expiry. Parameters are validated against the registered `gmail.send_email` schema before proposal creation. The route returns a pending `ActionProposalResponse` with approval required, preserving the validated send parameters. It does not approve, execute, call Gmail, or pre-check Gmail write scope; the write-scope requirement is enforced during approved execution. The proposal is persisted and audited through the controlled action service.

---

# 11. Calendar APIs

## 11.1 Calendar event endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/calendar/events` | List synchronized calendar events |
| GET | `/calendar/events/{event_id}` | Retrieve an event |
| GET | `/calendar/events/upcoming` | Retrieve upcoming events |
| GET | `/calendar/events/{event_id}/attendees` | Retrieve meeting participants |

## 11.2 Supported filters

- Start date.
- End date.
- Calendar identifier.
- Event status.
- Upcoming time range.

Date and time interpretation must use explicit timezone rules.

## 11.3 Meeting preparation

| Method | Endpoint | Responsibility |
|---|---|---|
| POST | `/calendar/events/{event_id}/prepare` | Request meeting preparation |
| GET | `/calendar/events/{event_id}/preparation` | Retrieve preparation status and results |

Meeting preparation should normally run asynchronously.

The endpoint should provide a workflow or job reference so the frontend can retrieve the result.

## 11.4 Calendar modifications

The original MVP includes event modification as a functional requirement.

Any external modification must follow the proposed-action and approval lifecycle.

The API should not expose an unrestricted direct modification endpoint that bypasses approval.

---

# 12. Task APIs

The manual ADR-014 contract is implemented relative to `/api/v1`. AI extraction, reminders and natural-language tool execution remain separate unfinished workflows.

## 12.1 Task endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/tasks` | List tasks |
| POST | `/tasks` | Create a task |
| GET | `/tasks/{task_id}` | Retrieve a task |
| PATCH | `/tasks/{task_id}` | Update a task |
| DELETE | `/tasks/{task_id}` | Archive the selected task and remove its links |

Creation requires `workspace_id`, trimmed `title` (1-255 characters). Optional: nullable `description` (max 4,000), `priority`, nullable `assigned_to`, `due_at`, `scheduled_at`, `source_message_id`. The backend derives organization/creator/source, starts `pending` and rejects caller-supplied status/timestamps/authority fields.

Detail/PATCH/DELETE/list queries require an authorized `workspace_id`. PATCH requires body `expected_version` and supported changed fields; DELETE requires query `expected_version`. Nullable optional fields may be cleared; title/priority/status cannot be null. Immutable ownership/source fields are forbidden.

Task states are `pending`, `in_progress`, `completed`, `cancelled`; priorities `low`, `medium`, `high`, `urgent`, default `medium`. Active states may move to either active or terminal state; terminal states cannot reopen. Same-status requests are lifecycle no-ops; authorized metadata changes preserve completion timestamps when status is unchanged.

Dates are timezone-aware, optional and may be past. Due and scheduled dates are independent; catch-up after due is valid without moving the deadline. `is_overdue` is backend-derived for nonterminal records, not another persisted state.

Authorized employee creators can manage fields, assignments, archives and links. Assignees may change task status only. New assignees must be active employees assigned to the exact same organization/workspace. Admin identities cannot enter employee Work APIs, and legacy Owner labels grant no authority. Explicit reviewed provenance requires a completed own user message in an owned conversation within that workspace; assistant/system output is not accepted as confirmed provenance.

## 12.2 Task filters

Implemented optional filters:

- `status`, `priority`.
- Timezone-aware `due_before`, `due_after` (ordered range).
- `assigned_to`, `commitment_id`.
- `limit` (default 50, maximum 100), `offset` (nonnegative).

Lists return `{items, total, limit, offset}`. Records include IDs/scope, creator, title/description, state/priority, assignment, due/scheduled/completed times, immutable source references, timestamps, version, related commitment and backend `can_edit`, `can_change_status`, `is_overdue` flags. Only exact-workspace, unarchived records are returned; frontend flags never grant authority.

## 12.3 Task operations

The backend should validate:

- Task ownership.
- Valid status transitions.
- Due dates.
- Priority values.
- Related commitment ownership.

Task completion never automatically fulfills a commitment. Fulfillment requires its own explicit authorized operation. Archiving removes only selected task links, increments counterpart versions and does not change commitment lifecycle.

Inaccessible references/workspaces return `404`, denied mutations `403`, stale/terminal/link conflicts `409`, invalid request shapes `422`, invalid date ranges `400`, and temporary database failures a redacted `503`. Work errors include `detail` and a stable `code`.

---

# 13. Commitment APIs

Commitments are independent obligations, not task aliases. The following manual contract is implemented under ADR-014.

## 13.1 Commitment endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/commitments` | List commitments |
| POST | `/commitments` | Create a commitment |
| GET | `/commitments/{commitment_id}` | Retrieve a commitment |
| PATCH | `/commitments/{commitment_id}` | Update a commitment |
| DELETE | `/commitments/{commitment_id}` | Archive the selected commitment and remove its links |

Creation requires `workspace_id`, trimmed `title`. Optional fields: description/priority/due/source as for tasks, `owner_id` (defaults to caller) and nullable `committed_to` (max 240). Status starts `pending`; caller-supplied authority/lifecycle timestamps are forbidden.

States: `pending`, `in_progress`, `fulfilled`, `cancelled`. The responsible owner may make status-only changes; creator/organization owner/admin management rules, exact workspace access, version requirements, immutable provenance, date validation, pagination and redacted errors mirror task rules. Owner cannot be cleared and must be an active organization member. Fulfillment never completes or cancels associated tasks.

## 13.2 Commitment filters

Implemented optional filters:

- `status`, `priority`, ordered `due_before`/`due_after`.
- `owner_id`, exact `committed_to`, `task_id`, `source_type`.
- `limit` (default 50/max 100), nonnegative `offset`.

Responses contain owner/stakeholder/fulfilled time rather than task assignment/scheduled/completed fields, plus scope, source, version and backend permission/overdue flags. Lists have the same paginated shape as tasks.

## 13.3 Task relationships

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/commitments/{commitment_id}/tasks` | Retrieve linked tasks |
| POST | `/commitments/{commitment_id}/tasks` | Associate a task with a commitment |
| DELETE | `/commitments/{commitment_id}/tasks/{task_id}` | Remove a task relationship |

Linked-task GET is paginated and requires workspace. Link POST body is `{task_id, expected_version, expected_task_version}` and returns the updated task (`200`). Unlink DELETE requires both expected versions as query parameters and returns `204`. Both versions increment; both records need management rights and the same workspace/organization. A task has at most one commitment; reparenting requires explicit unlink before link. Status never propagates. Commitment archival removes links and increments task versions without changing task states or deleting tasks.

## 13.4 Commitment extraction

AI task and commitment extraction from conversations is implemented under the extraction contract below. Extraction produces reviewable suggestions only; no work record is created until the user explicitly approves a suggestion.

## 13.5 Extraction endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| POST | `/extractions` | Extract task and commitment suggestions from a conversation |
| GET | `/extractions` | List extraction suggestions for a conversation |
| PATCH | `/extractions/{extraction_id}/approve` | Approve (optionally editing) and create the work record |
| PATCH | `/extractions/{extraction_id}/reject` | Reject a pending suggestion |
| PATCH | `/extractions/{extraction_id}/dismiss` | Dismiss a pending suggestion |

`POST /extractions` body is `{conversation_id}`. Extraction reads completed user messages from the conversation, calls the LLM gateway with a structured schema, validates and deduplicates the output, and persists pending suggestions bound to their source message. Workspace timezone is forwarded to the model; tenant and workspace isolation are enforced.

`PATCH .../approve` requires `expected_version` and an optional edit body (title/description/priority/due_at/assigned_to/owner_id/committed_to). On success it creates a task or commitment through the existing work services and marks the suggestion approved. `reject` and `dismiss` require `expected_version` and mark the suggestion accordingly. Stale versions (`409`), already-decided suggestions (`409`), missing workspaces (`404`), and invalid input (`422`) are rejected with `detail` and `code`.

Automated extraction does not send email, modify calendars, or execute any external action; it is a suggestion-only contract.

## 13.6 Guardrails endpoints

Guardrails evaluate AI inputs, outputs, and proposed actions before they affect application state. Paths are relative to `/api/v1`. These routes require authentication and return a decision (`allow`, `reject`, or `require_approval`) against a named, versioned policy; they do not execute actions.

| Method | Endpoint | Responsibility |
|---|---|---|
| POST | `/guardrails/evaluate/input` | Evaluate an AI input against the input validation policy |
| POST | `/guardrails/evaluate/output` | Evaluate a model output against the output validation policy |
| POST | `/guardrails/evaluate/action` | Evaluate a proposed action against the action authorization policy |
| GET | `/guardrails/policies` | List registered guardrail policies and their rules |

Input evaluation rejects malformed/oversized input, prompt-injection patterns, and cross-tenant organization/workspace references. Output evaluation rejects invalid structured output and missing required fields. Action evaluation enforces server-side authorization, workspace boundaries, action allowlists, and explicit approval requirements. Decisions are fail-closed and logged as structured observability events.

---

# 14. Shared Memory APIs

The explicit-user contract below is implemented under ADR-013. Paths are relative to `/api/v1`. Semantic search, automatic capture and embedding selection remain planned, not implemented.

## 14.1 Memory endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/memories` | List accessible memory records |
| POST | `/memories` | Create a memory record |
| GET | `/memories/{memory_id}` | Retrieve a memory |
| PATCH | `/memories/{memory_id}` | Update supported memory information |
| DELETE | `/memories/{memory_id}` | Hard-delete the selected record and all its versions |
| POST | `/memories/{memory_id}/supersede` | Explicitly replace a record and preserve lineage |
| POST | `/memories/search` | Search active authorized memory using lexical retrieval |

Every operation carries an authorized `workspace_id`: creation/search bodies; listing/detail/PATCH/supersession/DELETE queries. Organization, creator, private ownership, verification and provenance are backend-derived.

POST requires workspace, category and content. Optional fields: `scope` (default `private`), `summary`, `fact_key`, `source_message_id`, `valid_until`. Trimmed content is 1-4,000 characters; summary at most 240; topic key at most 100 lowercase letters/digits/`._/-`, starting with a letter/digit. A source must be the caller's own completed user message in that workspace. Recent Operations requires a timezone-aware future expiry within 14 days; stable categories may have optional future expiry.

PATCH requires `expected_version`. Supported changes: `content`, nullable `summary`, `status` (`active`/`excluded`), nullable `valid_until`, `change_reason`. Content/summary corrections require a nonblank reason. Superseded records cannot be corrected/reactivated. Scope/category/provenance/topic are immutable.

Supersession requires expected version, replacement content and change reason; optional summary/source/expiry are validated as new confirmed content. Category/scope/topic are inherited and the old record becomes superseded. DELETE requires query `expected_version`; it removes only the selected record and its versions, not independent superseded records or conversations.

Workspace-shared create/correct/exclude/restore/supersede/delete are Admin-only, irrespective of creator. Organization-shared creator/membership policy is preserved; employee-private and Admin-private mutations require their specific owner and organization. Admin-private uses `admin_private` and organization context without employee membership; Admin workspace-shared requests supply matching organization/workspace context. Legacy `private`, `workspace`, and `organization` values are preserved without record relabeling. Cleanup of archived data remains scope-authorized; creation/correction/restoration/supersession require an active context. Stale versions/active duplicates return `409`; inaccessible records `404`; denied workspace access `403`; invalid shapes `422`; invalid validity rules `400`; database failures a redacted `503`. Errors use `detail` and stable memory `code` where applicable. See ADR-015 for the override of the earlier creator-only workspace policy.

Listing returns `{items, total, limit, offset}`, default limit 50/max 100, with category/scope/status filters. Excluded/superseded/expired records remain inspectable; deleted records do not. Detail adds latest 100 versions descending and `versions_total`. Record responses include ownership, source, validity, verification, version, supersession, `can_edit` and `is_current`.

## 14.2 Memory categories

The API persists the first three product categories; the fourth remains transient:

1. Founder Profile.
2. Business Knowledge.
3. Recent Operations.
4. Ephemeral Context (request/conversation context, not accepted for persistence).

## 14.3 Memory search

Search requires `workspace_id` and a nonblank query up to 1,000 characters. Supported optional filters are:

- `memory_type`.
- `scope`.
- `source_type`.
- Timezone-aware `updated_since`.
- `limit` from 1 to 20.

Only active/valid/unexpired authorized records participate. Strongest distinct English-stemmed term coverage is retained, then full-text rank and recency. Response: `{items: [{memory, score}], method: "lexical"}`. Scores are normalized PostgreSQL ranks, not semantic similarity/confidence. Semantic retrieval is unfinished.

## 14.4 Memory source information

Memory retrieval should preserve source references where available.

The frontend may display a source or provenance indicator without needing access to internal embedding data.

## 14.5 Environment access

Private memory is owner-only within the organization across authorized workspaces and is not injected into workspace-visible replies. Workspace records stay in that workspace. Explicit organization sharing permits active members to use shared facts across Daily and General contexts.

Both Daily and General workflows can use the memory service.

They must not gain automatic access to the other environment's conversation transcript.

---

# 15. AI Workflow APIs

AI endpoints expose product-level workflows rather than raw LangGraph graph execution.

## 15.1 Workflow categories

| Workflow | Responsibility |
|---|---|
| Daily Assistant | Handle Daily conversation messages |
| General Assistant | Handle General conversation messages |
| Morning Briefing | Generate daily briefing |
| Meeting Preparation | Prepare an upcoming meeting |
| Email Draft | Generate an email draft |
| Memory Retrieval | Retrieve relevant business context |

## 15.2 Workflow request behavior

A workflow request should identify the relevant application resource.

Examples:

- Conversation identifier.
- Daily Workspace date.
- Calendar event identifier.
- Email thread identifier.

The backend derives the authenticated user and workspace from the request context.

The frontend must not be allowed to choose arbitrary internal workflow states or bypass authorization by submitting an agent-specific identifier.

## 15.3 Workflow status

For asynchronous workflows, expose status retrieval.

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/workflows/{workflow_id}` | Retrieve workflow status |
| GET | `/workflows/{workflow_id}/result` | Retrieve completed workflow result |

The workflow identifier must be authorized against the current user and workspace.

## 15.4 Internal orchestration boundary

The API layer should not expose internal LangGraph node names, graph checkpoints, private prompts, or unrestricted tool execution capabilities.

These are implementation details.

---

# 16. Proposed Action APIs

## 16.1 Proposed action endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/actions` | List proposed actions |
| POST | `/actions` | Create a proposed action through an authorized application workflow |
| GET | `/actions/{action_id}` | Retrieve proposed action details |
| PATCH | `/actions/{action_id}` | Update an editable proposal before approval |
| POST | `/actions/{action_id}/cancel` | Cancel a pending proposal |

The frontend must not be able to mark an action as executed simply by changing its status.

## 16.2 Proposed action details

The response should contain:

- Action identifier.
- Action type.
- Target.
- Complete proposed payload or appropriate user-visible representation.
- Current status.
- Creation timestamp.
- Expiration information where applicable.
- Associated conversation reference where appropriate.

---

# 17. Approval APIs

## 17.1 Approval endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/approvals` | List approvals |
| GET | `/approvals/{approval_id}` | Retrieve approval details |
| POST | `/actions/{action_id}/approve` | Approve a proposed action |
| POST | `/actions/{action_id}/reject` | Reject a proposed action |

## 17.2 Approval behavior

When the user approves an action, the backend must:

1. Authenticate the user.
2. Verify workspace ownership.
3. Retrieve the proposed action.
4. Confirm the action is still pending.
5. Confirm the payload has not changed since review.
6. Persist the approval decision.
7. Trigger the authorized execution process.

The approval response should indicate the accepted decision and current execution state.

It must not claim that the external action succeeded before execution is confirmed.

## 17.3 Rejection behavior

When a user rejects an action:

- The proposal should move to its rejected state.
- The decision should be persisted.
- The action must not execute.
- The relevant audit event should be recorded.

## 17.4 Approval expiration

Expired approvals must not authorize execution.

The backend should verify expiration at execution time, not only when the frontend displays the approval.

---

# 18. Action Execution APIs

## 18.1 Execution status endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/actions/{action_id}/executions` | Retrieve execution history |
| GET | `/executions/{execution_id}` | Retrieve a specific execution result |

The execution process itself should be triggered through the approved application workflow.

The frontend must not have unrestricted access to an endpoint that executes arbitrary external actions.

## 18.2 Execution response

The response should distinguish:

- Approval accepted.
- Execution queued.
- Execution running.
- Execution succeeded.
- Execution failed.

These are different states.

The frontend should display the actual state rather than assuming approval means successful execution.

## 18.3 Reconciliation of uncertain Gmail-send executions

| Method | Endpoint | Responsibility |
|---|---|---|
| POST | `/actions/{action_id}/reconcile?organization_id=<uuid>` | Resolve an `uncertain` Gmail send against the sending mailbox |

Implemented behavior:

- **Authorization.** The caller must belong to the organization and must be the user whose mailbox performed the send (the owner recorded on the execution). Any other organization member receives `403 no_organization_access` or `403 reconciliation_not_permitted`.
- **Eligibility.** Only a proposal whose status is `uncertain` may be reconciled, and only for the Gmail send action type. A non-`uncertain` proposal returns `409 proposal_not_uncertain`; a non-Gmail action returns `409 reconciliation_not_supported`; a missing proposal returns `404 action_proposal_not_found`.
- **Mailbox resolution.** Reconciliation searches the mailbox recorded on the execution (`execution_user_id` plus `integration_id`). If either is missing (legacy rows), or the integration is gone, inactive or replaced, the request returns `409 reconciliation_owner_unavailable` and **no provider call is made**. The caller's own account is never used as a substitute.
- **Search.** Gmail is queried once per request with `q=rfc822msgid:actflow-<idempotency_key>@actflow.invalid`, the deterministic `Message-ID` written by the original send.
- **Search results are evidence, not verdicts.** Gmail's search index is eventually consistent, and a send that timed out locally may still be delivering. The grace period is therefore measured from the persisted moment the outcome became uncertain (`action_proposals.executed_at`, falling back to `action_executions.created_at`), never from the reconciliation request, so repeated polling cannot postpone the outcome.
- **State transitions.** Found → `completed` at any time. Absent → `failed` only after **both**: (a) `RECONCILIATION_GRACE_PERIOD_SECONDS` (600 s) has elapsed since that persisted timestamp, and (b) a second, independent empty search occurs at least `RECONCILIATION_CONFIRMATION_INTERVAL_SECONDS` (300 s) after the first post-grace empty search. The audit event `action_proposal.reconciled` is recorded on confirmed outcomes only.
- **Inconclusive result (`200`, still `uncertain`).** The response keeps `status: "uncertain"`; the proposal and execution status, `error_message` and timestamps are untouched, and the original attempt (`code`, `uncertain`, `message`, any attempt metadata) is preserved. `execution_result.reconciliation` records `{found: false, conclusive: false, outcome: "pending", reason: "grace_period"|"confirmation_required"|"attempt_timestamp_unavailable", checked_at, query, empty_confirmations, first_empty_at, grace_ends_at, retry_after_seconds}`, and `retryable` is forced to `false`.
- **Uncertain outcomes (provider side).** A provider timeout (20 s bound), permission failure, rate limit, malformed response or any provider error returns `503 gmail_reconciliation_unavailable` and leaves the proposal and execution untouched and `uncertain`. Such a result never counts as an observation of absence. A Gmail response with no `messages` field is a *successful empty search*, not a failure — but a successful empty search is not, by itself, absence.
- **Result payload (confirmed).** `execution_result` describes only the confirmed outcome (`code: reconciled_found|reconciled_absent`, `conclusive: true`, `outcome: completed|failed`, `uncertain: false`, `retryable: false`, `provider_reference`, and `reconciliation` with the evidence above). The previous provisional attempt is preserved under `previous_attempt`, so a completed execution never displays stale uncertainty.
- **Retry guidance.** Only `approved` proposals can be executed, so an `uncertain` (including deferred) or `failed` execution cannot be re-sent from the same proposal. Clients must not present a deferred reconciliation as failure or retry the send; they may call the endpoint again no sooner than `retry_after_seconds`, and a later successful reconciliation still resolves an earlier uncertain outcome. A terminal `completed` result can never be overwritten by a later empty search.
- **Concurrency.** The proposal row is locked with `FOR UPDATE` before any provider access, so a second concurrent request observes the current state: a terminal outcome returns `409 proposal_not_uncertain`, and a deferred one can only add evidence (never contradict it).

---

# 19. Audit APIs

## 19.1 Audit endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/audit-events` | List authorized audit events |
| GET | `/audit-events/{event_id}` | Retrieve a specific audit event |

## 19.2 Supported filters

- Action identifier.
- Execution identifier.
- Event type.
- Date range.
- Status where applicable.

Audit endpoints must be read-only for ordinary application users.

The system must not provide a normal frontend operation for modifying or deleting audit events.

---

# 20. Background Job APIs

## 20.1 Job endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/jobs/{job_id}` | Retrieve job status |
| GET | `/jobs` | List authorized jobs where applicable |

Jobs may represent:

- Gmail synchronization.
- Calendar synchronization.
- Morning Briefing.
- Meeting Preparation.
- Other scheduled workflows.

## 20.2 Job status

Possible states:

- Queued.
- Running.
- Succeeded.
- Failed.
- Retrying.
- Cancelled.

The frontend should poll only when necessary.

The backend may later provide event-based updates if the product requires them.

---

# 21. Health and System APIs

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/health` | Basic application health |
| GET | `/health/ready` | Readiness check |
| GET | `/health/integrations` | Authorized integration health information where appropriate |

Health endpoints must not expose:

- Credentials.
- Secret configuration.
- Internal infrastructure details.
- Sensitive user data.

Operational health information should be separated from user-facing integration status.

---

# 22. API Request and Response Standards

## 22.1 Resource identifiers

Use UUIDs for internal resource identifiers.

External Google identifiers should be stored separately and should not replace internal primary keys.

## 22.2 Timestamps

Use timezone-aware timestamps for event and operation times.

The API should use a consistent timestamp representation.

Daily Workspace dates should be represented as calendar dates, not as arbitrary UTC timestamps.

## 22.3 Validation

Validate:

- Required fields.
- Data types.
- Maximum text lengths.
- Supported enum values.
- Date and time formats.
- Ownership.
- Resource state.
- Action payload integrity.

## 22.4 Partial updates

Use partial-update semantics for supported update endpoints.

The backend must distinguish between:

- A field omitted from the request.
- A field explicitly set to null.
- A field supplied with a new value.

## 22.5 Pagination

List endpoints should support pagination.

Use cursor-based pagination where records may change frequently or where stable ordering is important.

Pagination responses should provide:

- Returned records.
- Next cursor where available.
- Whether additional records exist.

Avoid returning unbounded message, email, or audit histories.

## 22.6 Filtering and sorting

Only explicitly supported filters should be accepted.

The backend must validate sort fields and filter parameters rather than interpolating arbitrary user input into database queries.

---

# 23. Standard Error Handling

The API should use consistent HTTP status codes.

| Status | Meaning | Example |
|---|---|---|
| 200 | Successful request | Resource retrieved |
| 201 | Resource created | Task created |
| 202 | Accepted for asynchronous processing | Sync job queued |
| 204 | Successful operation with no response body | Integration disconnected |
| 400 | Invalid request | Invalid operation |
| 401 | Unauthenticated | Missing or invalid session |
| 403 | Forbidden | User lacks access |
| 404 | Resource not found | Unknown conversation |
| 409 | State conflict | Duplicate initialization |
| 422 | Validation failure | Invalid input fields |
| 429 | Rate limited | Too many requests |
| 500 | Internal server error | Unexpected backend failure |
| 502 | External provider failure | Google API failure |

The API should not reveal sensitive internal exception details to the frontend.

## 23.1 Error categories

Errors should be classified into:

- Authentication errors.
- Authorization errors.
- Validation errors.
- Resource state errors.
- Integration errors.
- AI workflow errors.
- Background processing errors.
- External action errors.
- Internal application errors.

## 23.2 User-facing error behavior

Error messages should be understandable and actionable.

For example:

- Google connection expired.
- Email synchronization failed.
- Meeting preparation is still running.
- Approval has expired.
- Email sending could not be confirmed.

Do not return a false success response when an external service has not confirmed execution.

---

# 24. Rate Limiting and Request Protection

The API should apply appropriate request limits.

Potential protected operations include:

- Authentication.
- AI message submission.
- Memory search.
- Email search.
- Integration synchronization requests.
- Action approval requests.

Rate limiting should consider user and workspace identity.

The backend should prevent repeated requests from creating duplicate jobs or external actions.

Redis may be used for shared rate-limit state if required.

---

# 25. API Security Requirements

## 25.1 Resource ownership

Every endpoint must validate resource ownership.

A valid UUID does not prove that a user has permission to access the resource.

## 25.2 OAuth protection

- OAuth credentials must remain backend-only.
- Authorization responses must be validated.
- OAuth state must be checked.
- Redirect destinations must be controlled.
- Token refresh must remain within the integration module.

## 25.3 AI workflow security

- Retrieved external content is untrusted.
- Agent-generated identifiers must be validated.
- Tool calls must enforce authorization.
- Internal workflow state must not be directly controlled by the frontend.
- Agent responses must not authorize external execution.

## 25.4 Approval security

- Approval must be explicit.
- Approval must be associated with a specific payload.
- Changed payloads require renewed approval.
- Expired approvals cannot execute.
- The backend must independently verify approval before execution.

## 25.5 Data exposure

API responses should return only the fields required by the frontend.

Do not expose:

- OAuth tokens.
- Password hashes.
- Encryption keys.
- Private system prompts.
- Internal agent checkpoints.
- Unnecessary sensitive email data.

---

# 26. API Module Ownership

Each endpoint should belong to a clear backend module.

| Module | Owns |
|---|---|
| Auth | Authentication and sessions |
| Users | User profile and preferences |
| Workspaces | Workspace and Daily Workspace |
| Integrations | OAuth and provider connections |
| Email | Email records and email intelligence |
| Calendar | Events and meeting preparation |
| Conversations | Conversation metadata and messages |
| Tasks | Task records |
| Commitments | Commitment records |
| Memory | Shared memory |
| Agents | Workflow orchestration |
| Actions | Proposed actions and execution |
| Approvals | Approval decisions |
| Audit | Audit history |
| Jobs | Background workflow status |

An endpoint may coordinate multiple modules through application services, but it should not duplicate their business rules.

---

# 27. Frontend Integration Flow

## 27.1 Initial application load

1. Frontend checks authentication state.
2. Frontend retrieves the current user.
3. Frontend retrieves workspace status.
4. Frontend retrieves integration status.
5. Frontend initializes or retrieves the selected Daily Workspace.
6. Frontend retrieves cockpit data.
7. Frontend displays the workspace.

## 27.2 Daily conversation flow

1. User selects a date.
2. Frontend retrieves that Daily Workspace.
3. User opens a Daily conversation.
4. Frontend retrieves message history.
5. User submits a message.
6. Backend validates the Daily environment.
7. Backend runs the Daily Assistant workflow.
8. Response is returned or streamed.
9. Frontend updates the conversation.

## 27.3 General Assistant flow

1. User opens General Assistant.
2. Frontend retrieves General conversations.
3. User selects or creates a conversation.
4. Frontend retrieves its message history.
5. User submits a message.
6. Backend validates the General environment.
7. Backend runs the General Assistant workflow.
8. Response is returned or streamed.
9. Frontend updates the conversation.

## 27.4 Approval flow

1. Frontend retrieves pending approvals.
2. User opens an approval.
3. Frontend displays the full proposed action.
4. User approves or rejects.
5. Backend validates the decision.
6. Approved action enters the execution workflow.
7. Frontend retrieves the actual execution result.

---

# 28. API Testing Strategy

## 28.1 Authentication tests

- Valid authentication.
- Invalid authentication.
- Expired session.
- Unauthorized resource access.

## 28.2 Workspace tests

- Workspace ownership.
- Daily Workspace initialization.
- Duplicate initialization.
- Timezone behavior.
- Date navigation.

## 28.3 Conversation tests

- Daily conversation creation.
- General conversation creation.
- Invalid environment combinations.
- Cross-user conversation access.
- Cross-environment listing isolation.
- Message ownership.

## 28.4 Integration tests

- OAuth authorization.
- Token refresh.
- Integration disconnection.
- Synchronization request.
- Provider failure handling.

## 28.5 AI workflow tests

- Daily Assistant routing.
- General Assistant routing.
- Shared memory retrieval.
- Meeting preparation.
- Email draft generation.
- Workflow failure handling.

## 28.6 Execution tests

- Pending action creation.
- Approval validation.
- Rejection behavior.
- Changed payload rejection.
- Expired approval rejection.
- Duplicate execution prevention.
- Audit persistence.

---

# 29. MVP API Implementation Priority

## Stage 1 — Foundation

- Authentication.
- User profile.
- Workspace.
- Integration connection.
- Health checks.

## Stage 2 — Daily Workspace

- Daily Workspace retrieval.
- Daily Workspace initialization.
- Daily cockpit.

## Stage 3 — Conversations

- Conversation creation.
- Conversation listing.
- Message history.
- Message submission.
- Daily and General environment validation.

## Stage 4 — Business data

- Email retrieval.
- Calendar retrieval.
- Task management.
- Commitment management.
- Memory retrieval.

## Stage 5 — AI workflows

- Daily Assistant.
- General Assistant.
- Morning Briefing.
- Meeting Preparation.
- Email draft generation.

## Stage 6 — Controlled execution

- Proposed actions.
- Approvals.
- Execution status.
- Audit history.

## Stage 7 — Reliability

- Background job status.
- Synchronization status.
- Rate limiting.
- Error handling.
- API performance validation.

---

# 30. Open API Decisions

The following details must be finalized during implementation.

| Decision | Status |
|---|---|
| Authentication provider and session mechanism | Open |
| Exact response envelope | To be finalized |
| Streaming transport | To be finalized |
| Exact pagination convention | To be finalized |
| Email body retrieval strategy | To be finalized |
| Workflow polling frequency | To be finalized |
| Integration webhook endpoints | Later implementation decision |
| Commitment extraction endpoints | Dependent on MVP scope decision |
| API documentation publication policy | To be finalized |

The endpoint inventory is an initial contract proposal. It should be validated against the final feature scope before implementation.

---

# 31. API Definition of Done

The API foundation is complete when:

- [ ] API versioning is established.
- [ ] Authentication is enforced.
- [ ] Workspace ownership is validated.
- [ ] Daily and General conversations are isolated.
- [ ] Daily Workspace endpoints work.
- [ ] Conversation and message endpoints work.
- [ ] Gmail and Calendar integration endpoints work.
- [ ] Task and commitment endpoints work.
- [ ] Shared memory endpoints work.
- [ ] AI workflow endpoints are available.
- [ ] Proposed actions and approvals are separate operations.
- [ ] External execution is backend-controlled.
- [ ] Audit endpoints are read-only.
- [ ] Background job status is accessible.
- [ ] Pagination and validation are consistent.
- [ ] Errors are standardized.
- [ ] Security and authorization tests pass.
- [ ] API documentation is maintained.

---

# 32. Final API Definition

ActFlow exposes a versioned REST API through FastAPI.

The API provides controlled access to authentication, workspaces, Daily Workspace, conversations, messages, integrations, emails, calendar events, tasks, commitments, shared memory, AI workflows, approvals, external execution, and audit history.

The frontend interacts with application resources rather than internal agent infrastructure.

Daily and General conversations remain isolated at the API level, while shared business records are available through dedicated services.

All external actions require explicit approval and backend validation.

The API is designed to support the MVP while preserving clear module boundaries and room for future product expansion.

---

# 33. Notifications API (NX-07-02)

## 33.1 Notification list

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/notifications?organization_id=<uuid>&limit=<1-20>` | Return up to 20 derived notifications for an authorized organization |

## 33.2 Contract

```json
{
  "items": [
    {
      "id": "approval:<proposal-uuid>",
      "type": "pending_approval",
      "title": "An action proposal is awaiting your approval",
      "detail": "Review the exact parameters before approving.",
      "created_at": "2026-11-27T09:15:00Z",
      "target": "/approvals"
    }
  ],
  "count": 1,
  "mark_as_seen_supported": false
}
```

- `type` is one of `pending_approval`, `failed_execution`, `uncertain_execution`, `integration_sync_error`.
- `target` is the navigation path to resolve the item (`/approvals` or `/integrations`). It is a path only; the backend never returns an absolute URL.
- `count` equals the number of items returned and never exceeds 20.
- `mark_as_seen_supported` is `false`: there is no notification read model yet, so read state is deliberately absent from the contract (DEC-PROD-008 remains open).

## 33.3 Behavior

- **Authorization.** The organization is resolved through the standard authorization helper. A caller outside the organization receives `403` with code `no_organization_access`. No cross-organization data is ever included.
- **Derived, not stored.** Notifications are computed from `action_proposals`, `google_integrations` and the Gmail/Calendar sync states. There is no notification table, so an item cannot become stale relative to the record it describes.
- **Thresholds.** Pending approvals are reported once older than 4 hours; failed and `uncertain` executions are reported for 7 days after `executed_at`; an integration is reported while its `sync_errors_count` is greater than zero.
- **Bounded.** Each source is limited in SQL and the merged list is truncated to `limit` (maximum 20), newest first.
- **No sensitive content.** Titles and details are fixed public strings. No email subject, sender, snippet, provider error text, token, or other organization's identifier is returned; only record identifiers and a timestamp are.
- **Failure.** Derivation errors return `503 notifications_unavailable` rather than a partial or fabricated list. The frontend treats a failure as non-blocking and shows an inline retry.

---

**End of API Specification**
