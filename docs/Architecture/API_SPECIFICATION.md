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

The initial authentication mechanism must be finalized during implementation.

The API should support secure session or token-based authentication appropriate to the selected identity provider.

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
| GET | `/workspaces/current` | Retrieve current workspace |
| PATCH | `/workspaces/current` | Update workspace settings |
| GET | `/workspaces/current/status` | Retrieve workspace setup status |

The MVP uses a single-founder workspace model.

The API should not expose unnecessary team administration endpoints.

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

The API must never return a Daily conversation in the General Assistant history simply because it has recent activity.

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
| GET | `/emails` | List synchronized emails |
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

The backend must enforce workspace ownership before applying filters.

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
| POST | `/emails/drafts/generate` | Generate an email draft |
| GET | `/emails/drafts/{draft_id}` | Retrieve a stored draft |
| PATCH | `/emails/drafts/{draft_id}` | Update supported draft content |

Draft generation must not send the email.

If the generated draft is intended for external execution, it should be associated with a proposed action and approval lifecycle.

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

## 12.1 Task endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/tasks` | List tasks |
| POST | `/tasks` | Create a task |
| GET | `/tasks/{task_id}` | Retrieve a task |
| PATCH | `/tasks/{task_id}` | Update a task |
| DELETE | `/tasks/{task_id}` | Delete or archive a task according to policy |

## 12.2 Task filters

Support relevant filters:

- Status.
- Priority.
- Due date.
- Daily Workspace.
- Commitment relationship.

## 12.3 Task operations

The backend should validate:

- Task ownership.
- Valid status transitions.
- Due dates.
- Priority values.
- Related commitment ownership.

A task completion must not automatically mark an associated commitment fulfilled unless the business rules explicitly establish that relationship.

---

# 13. Commitment APIs

## 13.1 Commitment endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/commitments` | List commitments |
| POST | `/commitments` | Create a commitment |
| GET | `/commitments/{commitment_id}` | Retrieve a commitment |
| PATCH | `/commitments/{commitment_id}` | Update a commitment |
| DELETE | `/commitments/{commitment_id}` | Delete or archive according to policy |

## 13.2 Commitment filters

Support:

- Status.
- Due date.
- Person or organization.
- Related task.
- Source type.

## 13.3 Task relationships

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/commitments/{commitment_id}/tasks` | Retrieve linked tasks |
| POST | `/commitments/{commitment_id}/tasks` | Associate a task with a commitment |
| DELETE | `/commitments/{commitment_id}/tasks/{task_id}` | Remove a task relationship |

## 13.4 Commitment extraction

Automated extraction endpoints should not be introduced until the product scope decision is finalized.

Manual commitment creation and management are separate capabilities from automated extraction.

---

# 14. Shared Memory APIs

## 14.1 Memory endpoints

| Method | Endpoint | Responsibility |
|---|---|---|
| GET | `/memories` | List accessible memory records |
| POST | `/memories` | Create a memory record |
| GET | `/memories/{memory_id}` | Retrieve a memory |
| PATCH | `/memories/{memory_id}` | Update supported memory information |
| DELETE | `/memories/{memory_id}` | Exclude, archive, or delete according to lifecycle rules |
| POST | `/memories/search` | Search relevant shared memory |

## 14.2 Memory categories

The API should support the four product-defined categories:

1. Founder Profile.
2. Business Knowledge.
3. Recent Operations.
4. Ephemeral Context.

## 14.3 Memory search

Memory search should accept:

- Search query.
- Optional category filter.
- Optional source filter.
- Optional recency filter.
- Result limit.

The backend should combine relevant structured filtering and semantic retrieval where appropriate.

## 14.4 Memory source information

Memory retrieval should preserve source references where available.

The frontend may display a source or provenance indicator without needing access to internal embedding data.

## 14.5 Environment access

Memory APIs should operate on shared workspace business context.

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

**End of API Specification**