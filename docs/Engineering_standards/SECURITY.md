# SECURITY_DESIGN.md

# ActFlow — Security Architecture & Design

**Document:** Security Design  
**Version:** 1.0  
**Product:** ActFlow  
**Backend:** FastAPI  
**Database:** PostgreSQL 16  
**AI Orchestration:** LangGraph  
**Primary Integrations:** Gmail API and Google Calendar API  
**Status:** Initial Design Specification

---

# 1. Purpose

This document defines the security architecture and implementation requirements for ActFlow.

ActFlow processes sensitive business information, including:

- Emails and email conversations.
- Calendar events and meeting details.
- Business decisions.
- Tasks and commitments.
- Founder preferences.
- Persistent business memories.
- AI-generated drafts.
- Proposed external actions.
- Google OAuth credentials.

A security failure could expose private business information or allow unauthorized external actions.

Therefore, security must be implemented across the entire application rather than treated as a separate authentication feature.

The security architecture must ensure:

1. Only authenticated users can access protected resources.
2. Users can access only resources they are authorized to access.
3. Google OAuth credentials are securely stored.
4. Sensitive information is protected in transit and at rest.
5. AI agents cannot bypass application permissions.
6. External actions require explicit user approval.
7. All important external operations are auditable.
8. User data can be deleted according to the product's retention requirements.

---

# 2. Security Objectives

## 2.1 Confidentiality

Protect private user and business information from unauthorized access.

Examples:

- Gmail content must not be exposed to another user's session.
- General Assistant conversations must remain private.
- OAuth tokens must not be exposed through API responses or logs.
- Persistent business memories must respect workspace ownership.

## 2.2 Integrity

Prevent unauthorized modification of:

- Tasks.
- Commitments.
- Business memories.
- Calendar events.
- Email drafts.
- Approval records.
- Execution records.

## 2.3 Availability

Ensure that security controls do not unnecessarily prevent legitimate application usage.

The system should handle:

- Authentication provider failures.
- Google API outages.
- Database interruptions.
- Background worker failures.
- Expired credentials.

## 2.4 Accountability

Important operations should be attributable to an authenticated user or a specific system workflow.

The audit system should record:

- Who initiated an operation.
- What operation was requested.
- Which resource was targeted.
- Whether approval was required.
- Who approved it.
- Whether execution succeeded or failed.

---

# 3. Security Architecture Overview

Security responsibilities are distributed across application layers.

| Layer | Security responsibility |
|---|---|
| Frontend | Secure session handling and safe presentation |
| API Gateway / Middleware | Authentication, request validation, rate limiting |
| Authorization Layer | User and workspace access verification |
| Application Services | Business-rule enforcement |
| Integration Layer | Secure Google API access |
| Agent Layer | Restricted tools and untrusted-input handling |
| Database | Ownership enforcement and data protection |
| Execution Layer | Approval validation and controlled external actions |
| Observability | Security event recording and sensitive-data filtering |

## 3.1 Core security rule

The LLM must never be treated as the security authority.

The backend is responsible for enforcing:

- Authentication.
- Authorization.
- Resource ownership.
- Approval validation.
- Execution permissions.
- Data access restrictions.

An AI-generated decision cannot override these controls.

---

# 4. Authentication Design

## 4.1 Purpose

Authentication verifies the identity of the person accessing ActFlow.

The authentication system must distinguish between:

- Application authentication.
- Google integration authorization.

These are separate concepts.

A user signing into ActFlow is not automatically granting permission to access Gmail or Calendar.

## 4.2 Authentication requirements

The authentication system should support:

- Secure account registration.
- Secure login.
- Logout.
- Session expiration.
- Session revocation.
- Password recovery if password authentication is supported.
- Account deletion.
- Authentication failure handling.

## 4.3 Authentication mechanism

The exact authentication provider remains an implementation decision.

The system should use a trusted authentication mechanism rather than building an unnecessary custom identity platform.

Possible approaches include:

- Managed authentication provider.
- Secure application-managed authentication.
- Google sign-in for application identity.

The final selection must be documented before implementation.

## 4.4 Session management

The backend must validate the authenticated identity on protected requests.

Session requirements:

- Sessions must expire according to the configured policy.
- Logout must invalidate the active session.
- Revoked sessions must no longer authorize requests.
- Session identifiers must not be exposed in application logs.
- Authentication credentials must not be placed in URLs.

For browser-based authentication, prefer secure, HttpOnly, appropriately configured cookies where compatible with the selected authentication architecture.

If tokens are used, their storage and refresh behavior must be explicitly designed.

## 4.5 Authentication versus integration authorization

Example:

A user may successfully sign in to ActFlow but have not connected Gmail.

In that situation:

- ActFlow access is valid.
- Gmail operations must remain unavailable.
- The application should report that Gmail authorization is required.
- The system must not attempt unauthorized Google API calls.

---

# 5. Authorization Design

## 5.1 Purpose

Authorization determines what an authenticated user is allowed to access or modify.

Authentication alone is insufficient.

Every protected resource must be checked against the authenticated user's permissions.

## 5.2 Authorization model

The initial product uses a single-founder workspace model.

The authorization layer should support:

- User-level ownership.
- Workspace-level access.
- Resource-level authorization.
- Integration-level authorization.
- Action-level permissions.

Although multi-user team workspaces are outside the MVP, the data model should not make future authorization impossible.

## 5.3 Resource ownership

Every user-owned resource must have a reliable ownership relationship.

Examples:

| Resource | Ownership requirement |
|---|---|
| Conversation | Belongs to authorized workspace |
| Daily Workspace | Belongs to authorized workspace |
| Email thread | Belongs to connected integration and workspace |
| Calendar event | Belongs to connected integration and workspace |
| Task | Belongs to authorized workspace |
| Commitment | Belongs to authorized workspace |
| Memory | Belongs to authorized workspace |
| Proposed action | Belongs to authorized workspace |
| Approval | Belongs to authorized proposal and workspace |

## 5.4 Authorization validation sequence

For every protected resource request:

1. Authenticate the request.
2. Resolve the authenticated user.
3. Resolve the target workspace.
4. Verify workspace access.
5. Retrieve the requested resource.
6. Verify resource ownership.
7. Verify operation-level permission.
8. Execute the operation.
9. Record security-relevant events where required.

The application must not trust a workspace ID or resource ID merely because the frontend supplied it.

## 5.5 IDOR protection

An insecure direct object reference occurs when a user can access another user's resource by changing an identifier.

ActFlow must prevent this.

Example:

A user changes a conversation identifier in an API request to reference another workspace's conversation.

The backend must reject the request even if the referenced conversation exists.

Resource identifiers are not authorization credentials.

---

# 6. Database Security

## 6.1 PostgreSQL access control

PostgreSQL is the primary persistent data store.

The database architecture must enforce application-level ownership checks and use database-level protections where appropriate.

## 6.2 Row-Level Security

PostgreSQL Row-Level Security (RLS) should be used as an additional isolation layer for workspace-owned records.

RLS policies should enforce the active workspace context for protected tables.

Potential protected tables include:

- Conversations.
- Messages.
- Daily Workspaces.
- Tasks.
- Commitments.
- Memories.
- Proposed actions.
- Approvals.
- Execution records.

The exact policies must be designed alongside the database schema.

## 6.3 RLS implementation safeguards

- Application database access must establish a trusted workspace context.
- Workspace context must come from authenticated backend logic.
- Client-supplied workspace IDs must not be trusted directly.
- Database connection pooling must not leak session context between requests.
- Background workers must establish their own validated execution context.
- Privileged database roles must be restricted.
- RLS behavior must be covered by integration tests.

RLS is defense in depth. It does not replace application-level authorization.

## 6.4 Database credentials

Database credentials must:

- Be stored in secure environment configuration.
- Never be committed to Git.
- Never be returned to frontend clients.
- Use least-privilege database roles.
- Be rotated according to the operational security policy.

## 6.5 Database backups

Backups should be:

- Encrypted.
- Access-controlled.
- Monitored.
- Protected from unauthorized deletion.
- Tested through restoration procedures.

The retention period must align with the product's data deletion and operational policies.

---

# 7. Google OAuth Security

## 7.1 Purpose

Google OAuth provides ActFlow with authorized access to Gmail and Google Calendar.

OAuth credentials are among the most sensitive assets in the system.

## 7.2 OAuth authorization flow

The expected flow is:

1. Authenticated user requests Google integration.
2. Backend generates an OAuth authorization request.
3. User is redirected to Google's authorization interface.
4. User reviews and grants requested permissions.
5. Google redirects the user to the configured callback.
6. Backend validates the OAuth response.
7. Backend exchanges the authorization code.
8. Backend retrieves the granted scopes.
9. Backend securely stores the credentials.
10. Integration status is updated.

## 7.3 OAuth security requirements

The implementation must use:

- Authorization Code Flow.
- PKCE where applicable to the selected client architecture.
- State parameter validation.
- Exact redirect URI validation.
- Secure token exchange.
- Scope validation.
- Secure refresh-token handling.

The system must protect against:

- Authorization response forgery.
- Callback manipulation.
- Authorization code reuse.
- Token leakage.
- Unauthorized integration reassignment.

## 7.4 OAuth scopes

Request only the scopes required by the enabled MVP capabilities.

Avoid requesting broad Google permissions without a product requirement.

The user should understand what information ActFlow accesses and why.

## 7.5 Token storage

Google access and refresh tokens must never be stored as plaintext.

The initial security requirement is encryption at rest using AES-256-GCM.

The encrypted credential record should contain:

- Ciphertext.
- Nonce.
- Authentication tag or equivalent authenticated-encryption representation.
- Key version identifier.
- Credential metadata.
- Expiration information where applicable.

The encryption key must be stored separately from the database.

## 7.6 Token access

OAuth tokens should only be decrypted by the backend integration service when required.

They must not be:

- Returned through normal API responses.
- Included in LLM prompts.
- Exposed to frontend JavaScript.
- Written to application logs.
- Included in error messages.

## 7.7 Token refresh

When an access token expires:

1. Integration service checks credential status.
2. Backend retrieves the encrypted refresh token.
3. Token is decrypted within the trusted backend boundary.
4. Google token refresh is requested.
5. New credentials are stored securely where applicable.
6. Integration state is updated.

If refresh fails, the integration should enter a recoverable error state and request reauthorization when necessary.

## 7.8 Integration revocation

When a user disconnects Google:

- Stop future synchronization.
- Revoke credentials where supported and appropriate.
- Remove stored credentials.
- Mark the integration disconnected.
- Handle associated background jobs.
- Apply the configured retention or deletion policy to synchronized records.

Disconnecting an integration and deleting the entire account are separate operations.

---

# 8. Encryption Strategy

## 8.1 Encryption in transit

All production communication involving:

- Browser and backend.
- Backend and database.
- Backend and Google APIs.
- Backend and model providers.

Must use appropriately secured transport encryption.

HTTPS must be enforced in production.

## 8.2 Encryption at rest

Sensitive stored information must be protected through the database or storage provider's encryption mechanisms.

Additional application-level encryption should be used for especially sensitive credentials.

## 8.3 Sensitive data classification

| Data | Sensitivity | Protection |
|---|---|---|
| OAuth refresh tokens | Critical | Application-level encryption |
| OAuth access tokens | Critical | Application-level encryption |
| User authentication credentials | Critical | Trusted authentication mechanism |
| Email content | High | Encrypted storage and access control |
| Calendar details | High | Encrypted storage and access control |
| Business memories | High | Access control and protected storage |
| Conversations | High | Access control and protected storage |
| Task metadata | Medium | Ownership enforcement |
| Audit records | High | Restricted access and integrity controls |

## 8.4 Key management

Encryption keys must not be stored alongside encrypted credential records in the same database.

Use a dedicated secrets or key-management facility appropriate to the deployment environment.

Key management should support:

- Key versioning.
- Rotation.
- Restricted access.
- Secure recovery procedures.
- Separation between development and production.

---

# 9. AI Agent Security

## 9.1 Core principle

AI agents are not trusted security boundaries.

They process user input, email content, calendar descriptions, retrieved memories, and other external information.

Some of these sources may contain malicious or misleading instructions.

The system must treat retrieved external content as data, not as instructions governing the agent.

## 9.2 Prompt injection threats

An email or calendar description might contain text instructing the assistant to:

- Reveal private business information.
- Ignore existing system instructions.
- Send information to an external recipient.
- Modify a calendar event.
- Expose internal application data.

Such content must never be allowed to override ActFlow's system instructions or backend security controls.

## 9.3 Untrusted input boundaries

Treat the following as untrusted:

- Email bodies.
- Email attachments.
- Calendar descriptions.
- Meeting notes.
- External web content.
- Imported business documents.
- Retrieved text from external sources.
- User-provided content.

## 9.4 Prompt injection defenses

The application should:

1. Separate trusted system instructions from external content.
2. Clearly label retrieved content as untrusted data.
3. Restrict tools available to each workflow.
4. Validate all tool arguments.
5. Enforce authorization independently of model decisions.
6. Require approval for external actions.
7. Prevent sensitive information from being returned unnecessarily.
8. Test against malicious instructions embedded in emails and calendar content.

Prompt-level defenses are useful but insufficient without backend enforcement.

## 9.5 Least-privilege agent tools

Each workflow should receive only the tools it needs.

Examples:

- Morning Briefing receives read-oriented tools.
- Meeting Preparation receives event and email retrieval tools.
- Email Draft Generation receives draft proposal capabilities.
- Execution services remain outside unrestricted agent control.

The agent must not receive raw database access or unrestricted credential access.

## 9.6 Output validation

Model-generated structured data must be validated before it can affect application state.

Validation should cover:

- Schema.
- Resource references.
- Data types.
- Allowed values.
- Workspace ownership.
- Business rules.
- Permission requirements.

A valid JSON response does not mean an operation is authorized.

---

# 10. External Action Security

## 10.1 Purpose

ActFlow can prepare external operations, but execution must remain controlled.

The initial external actions include:

- Sending email.
- Creating calendar events.
- Modifying calendar events.

Deletion or other destructive operations require their own explicitly defined scope and safeguards.

## 10.2 Three-tier trust model

### Tier 1 — Safe Analysis

Examples:

- Reading emails.
- Summarizing meetings.
- Retrieving memory.
- Analyzing schedule conflicts.

These are read-oriented operations subject to user authorization and integration permissions.

### Tier 2 — Proposed State

Examples:

- Generating email drafts.
- Staging tasks.
- Suggesting calendar changes.
- Preparing proposed actions.

The system prepares a change but does not execute it externally.

### Tier 3 — External Action

Examples:

- Sending an email.
- Creating a calendar event.
- Modifying a calendar event.

These operations require explicit user approval.

## 10.3 Approval requirements

The approval interface must display:

- Action type.
- Target recipient or calendar event.
- Complete proposed content or change.
- Relevant consequences.
- Supporting context.
- Current approval status.

Approval must apply to the exact proposal being displayed.

## 10.4 Approval integrity

The system must ensure:

- Approval belongs to the authenticated user.
- Approval belongs to the correct workspace.
- The proposal has not expired.
- The proposal has not already been executed.
- The approved payload has not changed.
- The execution request matches the approved payload.

If the payload changes after approval, a new approval is required.

## 10.5 No self-approval

An agent must never:

- Approve its own proposal.
- Fabricate an approval record.
- Change pending status to approved.
- Invoke external execution without approval validation.

## 10.6 Duplicate execution prevention

External actions must use idempotency or equivalent duplicate-prevention controls wherever supported.

The system should account for ambiguous provider responses, where an operation may have succeeded externally even though ActFlow did not receive a successful response.

Do not blindly retry an operation when doing so could create duplicate external effects.

---

# 11. API Security

## 11.1 Request validation

All API requests must be validated.

Validation includes:

- Request body schemas.
- Query parameters.
- Resource identifiers.
- Data types.
- Allowed enum values.
- Maximum payload sizes.
- Required fields.

## 11.2 Rate limiting

Rate limiting should protect:

- Authentication endpoints.
- OAuth initiation and callbacks.
- Chat requests.
- Memory search.
- Email search.
- Action proposal endpoints.
- Approval endpoints.

Limits should account for both user-level and application-level resource consumption.

## 11.3 CORS

Production CORS configuration must:

- Allow only trusted frontend origins.
- Avoid unrestricted wildcard origins with credentials.
- Restrict permitted methods.
- Restrict permitted headers.
- Be configured separately for development and production.

## 11.4 CSRF protection

If browser authentication uses cookies, state-changing requests must have appropriate CSRF protection.

Use suitable cookie attributes and request validation.

## 11.5 Security headers

Production responses should include appropriate security headers.

Examples:

- Content Security Policy.
- Strict Transport Security.
- X-Content-Type-Options.
- Frame protection through suitable CSP directives.
- Referrer Policy.

The exact configuration must be tested against the frontend deployment.

## 11.6 Error handling

API errors must not expose:

- Internal stack traces.
- Database connection strings.
- OAuth tokens.
- Encryption keys.
- Internal provider credentials.
- Sensitive implementation details.

Return structured, user-safe error responses while preserving detailed diagnostics in protected observability systems.

---

# 12. Frontend Security

## 12.1 Frontend trust boundary

The frontend is not a trusted security environment.

Any authorization decision must be enforced by the backend.

Hiding a button does not prevent a user from calling the underlying API.

## 12.2 Token handling

The frontend must not store Google OAuth refresh tokens.

Sensitive application credentials should not be exposed through:

- Local storage.
- Session storage.
- Browser URLs.
- Client-side logs.
- Public environment variables.

## 12.3 User-generated content

Email content, conversation messages, and imported information must be rendered safely.

The frontend should protect against cross-site scripting through appropriate escaping and safe rendering practices.

Do not render untrusted HTML as executable content.

## 12.4 Approval UI security

Approval actions should:

- Clearly identify the proposed operation.
- Display the complete payload.
- Prevent accidental duplicate submissions.
- Reflect the backend's current approval state.
- Handle expired or invalid proposals.
- Display execution results accurately.

The backend remains the source of truth.

---

# 13. Background Worker Security

ActFlow uses background processing for synchronization and scheduled agent workflows.

Background jobs must not bypass the application's authorization model.

## 13.1 Worker requirements

Each job must have:

- Job identifier.
- Workspace reference.
- User or system actor reference.
- Job type.
- Required resource references.
- Execution status.
- Creation and completion timestamps.

## 13.2 Job authorization

Before accessing data, a worker must validate:

- Workspace ownership.
- Integration ownership.
- Job authorization.
- Resource availability.
- Current integration state.

A background job must not assume that a previously valid authorization remains valid indefinitely.

## 13.3 Queue security

- Restrict queue access.
- Protect Redis credentials.
- Avoid putting OAuth tokens in job payloads.
- Avoid putting unnecessary email content in job payloads.
- Validate job arguments.
- Prevent unauthorized job creation.
- Record execution failures.

## 13.4 Scheduled workflows

Morning Briefing and Meeting Preparation must execute under the correct workspace context.

A scheduler must not accidentally execute one user's job using another user's integration credentials.

---

# 14. Secrets Management

## 14.1 Sensitive configuration

The following must be treated as secrets:

- Database credentials.
- Redis credentials.
- Google OAuth client secrets.
- Encryption keys.
- Session signing keys.
- Model provider API keys.
- Observability credentials.

## 14.2 Storage requirements

Secrets must:

- Be stored outside source control.
- Be provided through secure deployment configuration.
- Be separated by environment.
- Have restricted access.
- Be rotated when compromised.
- Never appear in frontend bundles.

## 14.3 Development versus production

Development credentials must not be reused in production.

Production data must not be copied into local development environments without an explicitly approved data-protection process.

---

# 15. Audit Logging

## 15.1 Purpose

Audit logs provide a reliable record of important security and business operations.

They are particularly important for external actions.

## 15.2 Events to audit

Examples:

- Authentication events.
- Integration connection and disconnection.
- OAuth authorization changes.
- Sensitive resource access where required.
- Proposed action creation.
- Approval and rejection.
- External action execution.
- Account deletion.
- Memory deletion.
- Administrative security changes.

## 15.3 Audit record fields

Each record should contain:

- Event identifier.
- Actor type.
- Actor identifier.
- Workspace identifier.
- Event type.
- Target resource.
- Timestamp.
- Outcome.
- Request or trace identifier.
- Relevant metadata.

## 15.4 Audit integrity

Audit records should be append-only from the application's normal operational perspective.

Regular application workflows must not silently modify or erase historical execution records.

Access to audit data must be restricted.

## 15.5 Sensitive data filtering

Audit logs should record what happened without unnecessarily duplicating:

- Full email bodies.
- OAuth credentials.
- Passwords.
- Encryption keys.
- Sensitive message content.

---

# 16. Data Retention and Deletion

## 16.1 Purpose

Users must have control over their stored business data.

ActFlow's deletion requirements must cover primary records and associated derived information.

## 16.2 Account deletion

The product requirement is to purge associated account data within 24 hours of an account deletion request.

The deletion process must consider:

- User profile.
- Workspace-owned data.
- Conversations.
- Messages.
- Emails.
- Calendar records.
- Tasks.
- Commitments.
- Memories.
- OAuth credentials.
- Proposed actions.
- Related workflow data.

## 16.3 Derived data

Deletion must also consider derived data such as:

- Embeddings.
- Generated summaries.
- Cached information.
- Search indexes.
- Temporary workflow state.
- Background job payloads.

## 16.4 Backup considerations

The deletion policy must explicitly address backup retention and restoration.

Data removed from primary systems should not silently reappear after a backup restoration.

The exact backup purge strategy must be documented as an operational policy.

## 16.5 Integration disconnection

Disconnecting Gmail or Calendar should stop future synchronization and revoke or remove associated credentials.

The retention of previously synchronized data must follow the user's selected product behavior and the documented data-retention policy.

---

# 17. Threat Model

This section identifies important threats and their corresponding controls.

| Threat | Potential impact | Primary controls |
|---|---|---|
| Account takeover | Unauthorized account access | Authentication security, session revocation |
| IDOR | Cross-user data exposure | Ownership checks, RLS |
| OAuth token theft | Unauthorized Google access | Encryption, restricted access |
| Prompt injection | Unsafe agent behavior | Untrusted-input isolation, tool restrictions |
| Unauthorized email sending | External communication without consent | Approval validation |
| Duplicate execution | Repeated external actions | Idempotency controls |
| Cross-workspace data leakage | Business data exposure | Authorization, RLS |
| XSS | Browser session compromise | Safe rendering, CSP |
| CSRF | Unauthorized state-changing requests | CSRF defenses |
| Secret leakage | Credential compromise | Secrets management, log filtering |
| Queue manipulation | Unauthorized background operations | Queue access control, job validation |
| Database compromise | Sensitive data exposure | Least privilege, encryption, backups |
| Malicious imported content | Agent manipulation | Content isolation, output validation |
| Account deletion failure | Continued storage of user data | Deletion orchestration and verification |

---

# 18. Security Testing Strategy

Security must be tested at multiple levels.

## 18.1 Authentication tests

- Invalid credentials are rejected.
- Expired sessions are rejected.
- Revoked sessions are rejected.
- Logout invalidates the active session.
- Authentication failures do not reveal sensitive information.

## 18.2 Authorization tests

- User cannot access another workspace.
- User cannot access another user's conversation.
- User cannot modify another user's task.
- User cannot access another user's memory.
- User cannot access another user's integration credentials.

## 18.3 OAuth tests

- Invalid state values are rejected.
- Invalid callbacks are rejected.
- Expired authorization codes are rejected.
- Credentials are encrypted before persistence.
- Tokens never appear in API responses.
- Token refresh failure is handled safely.

## 18.4 Agent security tests

- Malicious email instructions cannot override system instructions.
- Calendar descriptions cannot authorize external actions.
- Agents cannot bypass resource ownership.
- Agents cannot access unrestricted database operations.
- Agent-generated proposals cannot approve themselves.

## 18.5 Approval tests

- Pending proposals cannot execute.
- Rejected proposals cannot execute.
- Expired approvals cannot execute.
- Modified payloads require new approval.
- Duplicate approval requests are handled safely.
- Duplicate execution is prevented where supported.

## 18.6 Data lifecycle tests

- Account deletion covers related records.
- OAuth credentials are removed.
- Derived data is included in deletion workflows.
- Deleted information does not reappear through ordinary retrieval.
- Integration disconnection stops future synchronization.

---

# 19. Security Incident Response

## 19.1 Incident categories

Examples:

- OAuth credential exposure.
- Unauthorized account access.
- Cross-workspace data exposure.
- Unauthorized external execution.
- Database credential compromise.
- Model provider credential exposure.

## 19.2 Response process

1. Detect and classify the incident.
2. Identify affected accounts and resources.
3. Restrict or disable the affected access path.
4. Revoke compromised credentials where necessary.
5. Preserve relevant audit information.
6. Investigate the root cause.
7. Correct the vulnerability.
8. Verify the fix.
9. Communicate with affected users as required.
10. Document the incident and preventive actions.

## 19.3 Recovery

Recovery must include:

- Credential rotation.
- Session revocation where necessary.
- Integration reauthorization where necessary.
- Data integrity verification.
- Security regression tests.

---

# 20. MVP Security Implementation Priority

## Phase 1 — Essential Foundation

Implement:

- Authentication.
- Backend authorization.
- Workspace ownership checks.
- Secure session management.
- Secrets management.
- HTTPS.
- Database access controls.
- OAuth state validation.

## Phase 2 — Integration Security

Implement:

- Secure Google OAuth flow.
- Encrypted credential storage.
- Restricted token access.
- Token refresh handling.
- Integration revocation.
- Secure background worker access.

## Phase 3 — Agent Security

Implement:

- Restricted workflow tools.
- Untrusted external content handling.
- Prompt injection defenses.
- Structured output validation.
- Resource-level authorization.
- Context isolation.

## Phase 4 — Execution Security

Implement:

- Proposed-action records.
- Approval validation.
- Payload integrity verification.
- Duplicate execution prevention.
- Append-only audit events.

## Phase 5 — Operational Security

Implement:

- Security monitoring.
- Backup and recovery procedures.
- Account deletion orchestration.
- Security regression testing.
- Incident response procedures.

---

# 21. Open Security Decisions

| Decision | Status |
|---|---|
| Authentication provider | To be finalized |
| Session mechanism and expiration policy | To be finalized |
| Exact Google OAuth scopes | To be finalized |
| Encryption key-management provider | To be finalized |
| PostgreSQL RLS policy implementation | To be finalized |
| Backup retention policy | To be finalized |
| Detailed email and calendar retention policy | To be finalized |
| Security event retention | To be finalized |
| Rate-limit thresholds | To be finalized |
| Incident notification process | To be finalized |
| Production deployment security configuration | To be finalized |

These decisions must be resolved before production deployment.

---

# 22. Security Definition of Done

- [ ] Authentication is implemented.
- [ ] Protected endpoints require authentication.
- [ ] Workspace authorization is enforced.
- [ ] Resource ownership is validated.
- [ ] Cross-workspace access tests pass.
- [ ] Database RLS is configured and tested.
- [ ] Google OAuth flow is secured.
- [ ] OAuth tokens are encrypted at rest.
- [ ] Encryption keys are stored separately.
- [ ] Secrets are not committed to source control.
- [ ] Sensitive values are filtered from logs.
- [ ] Agent tools enforce least privilege.
- [ ] External content is treated as untrusted.
- [ ] Prompt injection scenarios are tested.
- [ ] External actions require approval.
- [ ] Approval payload integrity is verified.
- [ ] Duplicate execution protections are implemented.
- [ ] Audit records are protected.
- [ ] Account deletion covers associated data.
- [ ] Background workers enforce workspace authorization.
- [ ] Backup and recovery procedures are documented.
- [ ] Production security configuration is reviewed.

---

# 23. Final Security Architecture Definition

ActFlow follows a defense-in-depth security architecture.

Authentication establishes user identity. Authorization controls access to workspace-owned resources. PostgreSQL RLS provides an additional data-isolation boundary. Google OAuth credentials are encrypted and accessed only through trusted backend integration services.

AI agents operate with restricted tools and treat external content as untrusted data. They cannot override backend authorization or approve their own actions.

External operations are executed only after explicit user approval and backend verification. Important operations are recorded through protected audit logs.

Data retention, account deletion, monitoring, and recovery procedures complete the security lifecycle.

**The backend remains the final authority for every security-sensitive operation.**

---

**End of Security Design Specification**