# ACTFLOW — MEMORY ARCHITECTURE

**Document:** MEMORY_ARCHITECTURE.md  
**Version:** 1.0  
**Status:** Proposed Architecture Specification  
**Product:** ActFlow  
**Primary Database:** PostgreSQL 16  
**Vector Retrieval:** pgvector  
**AI Orchestration:** LangGraph  
**Target MVP:** Q1 2027

---

# 1. PURPOSE

This document defines the memory architecture of ActFlow.

ActFlow must maintain useful business context across conversations, operational activities, and different calendar days.

The memory system must support four explicitly defined access scopes:

| Scope | Owner | Read Access | Write Access |
|---|---|---|---|
| Admin Private | Specific Admin identity and organization | That same current Admin in that organization | That same current Admin in that organization |
| Employee Private | Individual employee | Individual employee only | Individual employee only |
| Workspace-Shared | Workspace | Authorized workspace employees | Organization Admin only |
| Organization-Shared | Organization | Authorized organization members | Authorized creation; creator controls mutations |

Workspace-shared writes, including delete, exclude/restore, and supersede, are Admin-only. Organization-shared creation and creator mutation permissions remain as accepted in ADR-013; no Admin-only restriction is added. The confirmed distinction supersedes contradictory draft statements elsewhere in this specification (ADR-015).

Implemented API scope values are `private` (employee-private), `admin_private`, `workspace`, and `organization`. Admin-private and organization-shared Admin requests can use organization context without an employee workspace. Admin workspace-shared operations require explicit matching organization/workspace context. Employee requests require their authorized assigned workspace. Admin-private ownership includes both `owner_user_id` and `organization_id` in every visibility/mutation path; another Admin or another organization is not an ownership override.

Legacy records are not relabeled or backfilled. Shared assistant context excludes both private scopes and rejects missing/malformed grounding dependencies. Source/index persistence and PostgreSQL search execution remain subject to live database validation; current offline tests do not establish semantic-vector retrieval or external extraction readiness.

A founder should not need to repeatedly explain:

- Their business.
- Their communication preferences.
- Their ongoing initiatives.
- Important business relationships.
- Previous decisions.
- Outstanding obligations.
- Relevant operational history.

The memory system provides a structured way to preserve, retrieve, update, and manage this information.

It is designed to make ActFlow context-aware without turning every conversation or user statement into permanent memory.

The architecture prioritizes:

1. Persistent business context.
2. Context-aware retrieval.
3. Inspectable memory records.
4. Source traceability.
5. Controlled memory updates.
6. Correction and supersession.
7. Separation between conversation history and business memory.
8. User control over retained information.
9. Backend-enforced memory isolation between scopes.

# 2. CORE MEMORY PRINCIPLES

## 2.1 Memory Is Not Conversation History

Conversation history stores what was discussed.

Business memory stores information that may be useful across multiple conversations and workflows.

For example:

A conversation may contain a discussion about a potential product launch.

The conversation history preserves the discussion.

If the user confirms that the product launch is an active business initiative, the memory system may create or update an appropriate business memory record.

The two records serve different purposes.

## 2.2 Memory Must Be Inspectable

Users should be able to understand:

- What ActFlow remembers.
- Why it remembers something.
- Where the information originated.
- When it was recorded.
- Whether it is still considered current.
- Whether it has been corrected or superseded.

## 2.3 Memory Must Be Source-Traceable

Memory records should retain references to their supporting sources wherever available.

Possible sources include:

- User-confirmed statements.
- Conversations.
- Emails.
- Calendar events.
- Tasks.
- Commitments.
- Explicit user-provided business information.

An AI-generated interpretation must not be presented as a directly verified fact.

## 2.4 Memory Updates Must Be Controlled

The system must not automatically convert every sentence into persistent memory.

Memory creation and modification should follow defined rules based on information type, confidence, source, and user confirmation requirements.

## 2.5 Retrieval Must Be Relevant

The system should retrieve only information relevant to the current request.

A question about today's meetings should not require loading the complete history of the user's business.

## 2.6 Memory Scope Enforcement

Memory scope must be enforced through backend authorization and retrieval filtering.

Never rely on system prompts or frontend visibility to enforce memory privacy.

The following must be impossible through normal application APIs and assistant retrieval:

1. Employee A retrieving Employee B's private memory.
2. An admin retrieving an employee's private memory without an explicitly authorized access mechanism.
3. One admin retrieving another admin's private memory.
4. Employee assistants retrieving Admin Private Memory.
5. Admin assistants automatically retrieving employee private memories.
6. Employees accessing another workspace's private or workspace-shared memory.
7. Employees modifying Organization-Shared Memory.

Do not introduce an admin override that silently bypasses private-memory isolation.

# 3. MEMORY ARCHITECTURE OVERVIEW

ActFlow supports four explicitly defined memory access scopes.

## 3.1 Admin Private Memory

**Purpose:** Each organization's Administrator has their own private memory within that specific organization.

There is exactly ONE Admin per organization/company.

- Admin Private Memory belongs to that organization's Admin within that specific organization.
- Accessible only to that Admin through that organization's Admin Portal assistant.
- It is NOT globally personal across organizations.
- If the same individual administers multiple organizations, each organization has separate Admin Private Memory.
- Employees cannot access it.
- Other organization members cannot access it.
- An assistant operating in another organization must never retrieve it.

## 3.2 Employee Private Memory

**Purpose:** Each employee has their own private memory.

- Employees can create, read, update and delete their own private memories.
- Accessible only through that employee's assistant.
- Other employees cannot access it.
- Organization Owners and Admins cannot automatically access it.
- Admin assistants must never retrieve it.

## 3.3 Workspace-Shared Memory

**Purpose:** Shared within a specific workspace.

- Accessible to authorized members of that workspace (read-only).
- Not automatically accessible to other workspaces.
- Access permissions follow the workspace authorization policy.
- **Write permissions: Organization Admin only.** Organization Admin can create, read, update, supersede and delete workspace-shared memories.
- Authorized employees who belong to that workspace can read workspace-shared memories.
- Employees CANNOT create, edit, update, supersede or delete workspace-shared memories.
- Employees must never gain write permissions through workspace membership or designation.

## 3.4 Organization-Shared Memory

**Purpose:** Contains official company-wide knowledge, such as:

- Company rules.
- Organizational policies.
- General operating procedures.
- Company-wide guidelines.
- Organizational decisions.
- Shared business context.

**Permissions:**

- Available across authorized workspaces.
- Employees can read authorized organization-shared memory.
- Employees cannot create, edit, supersede or delete official organization-shared memory.
- **Only the Organization Admin can create, update, supersede or delete it.**
- All modifications must be auditable.

## 3.5 Memory Scope Matrix

| Scope | Owner | Read Access | Write Access | Modify Authority |
|---|---|---|---|---|
| Admin Private | Organization Admin | Organization Admin only | Organization Admin only | Organization Admin only |
| Employee Private | Individual employee | Individual employee only | Individual employee only | Individual employee only |
| Workspace-Shared | Workspace | Authorized workspace employees | Organization Admin only | Organization Admin only |
| Organization-Shared | Organization | Authorized organization members | Organization Admin only | Organization Admin only |

Only the Organization Admin can manage shared organizational knowledge.

# 4. MEMORY AND APPLICATION DATA BOUNDARIES

The memory system must not become a second authoritative database for all business information.

## 4.1 Authoritative Data Ownership

| Information | Authoritative owner |
|---|---|
| Founder preferences | Founder Profile / Memory |
| Business knowledge | Business Memory |
| Email messages | Gmail Integration |
| Calendar events | Calendar Module |
| Tasks | Task Management |
| Commitments | Commitment Management |
| Conversations | Conversation Management |
| Approval records | Approval Management |
| External execution records | Action Execution / Audit |

Memory may contain summaries, extracted references, and retrieval representations of these records.

It must not replace their owning modules.

## 4.2 Memory as a Context Layer

Memory provides a context layer over application data.

For example:

A meeting preparation workflow may retrieve:

- The calendar event from Calendar Management.
- Relevant email threads from Gmail.
- Related tasks from Task Management.
- Related commitments from Commitment Management.
- Relevant long-term business knowledge from Memory.

The workflow assembles these records into a useful context without transferring ownership of the underlying data.

# 5. MEMORY DATA MODEL CONCEPTS

The implementation should support the following logical entities.

## 5.1 Memory Record

Represents a persistent piece of business or founder context.

Conceptual attributes:

- Memory identifier.
- Owner or workspace reference.
- Memory category.
- Memory content.
- Structured attributes.
- Source references.
- Confidence or verification status.
- Creation timestamp.
- Last updated timestamp.
- Validity status.
- Retention information.

## 5.2 Memory Source

Represents the origin of a memory record.

Possible source types:

- User statement.
- Conversation.
- Email.
- Calendar event.
- Task.
- Commitment.
- User-provided business information.

A memory may have multiple supporting sources.

## 5.3 Memory Relationship

Represents a relationship between memory records.

Examples:

- Initiative belongs to a business.
- Contact is associated with a customer.
- Decision affects an initiative.
- Commitment relates to a business relationship.

Relationships should be explicit where they materially improve retrieval and interpretation.

## 5.4 Memory Version

Represents a previous version of a memory record.

Versioning supports:

- Corrections.
- Supersession.
- Historical inspection.
- Change traceability.

The system should not silently overwrite important memory changes when historical context matters.

## 5.5 Memory Embedding

Represents the vector representation used for semantic retrieval.

Embeddings support similarity-based discovery.

They are retrieval aids, not authoritative representations of the original information.

# 6. MEMORY INGESTION WORKFLOW

## 6.1 Objective

Convert eligible information from application sources into useful memory records.

## 6.2 Potential Inputs

- User statements.
- Conversations.
- Emails.
- Meeting information.
- Tasks.
- Commitments.
- Explicit business profile information.

Not every input is eligible for persistent memory.

## 6.3 Ingestion Lifecycle

1. Receive an eligible source record.
2. Identify its source type.
3. Validate source ownership and permissions.
4. Analyze whether the information has long-term or operational value.
5. Identify potential memory category.
6. Extract candidate information.
7. Identify entities and relationships.
8. Associate source references.
9. Check for existing related memories.
10. Identify possible duplicates or conflicts.
11. Determine whether confirmation is required.
12. Validate the candidate.
13. Create, update, or reject the memory proposal.
14. Record the resulting memory state.

## 6.4 Memory Eligibility

Potentially useful information includes:

- Stable preferences.
- Explicit business facts.
- Important strategic decisions.
- Active initiatives.
- Confirmed relationships.
- Significant operational changes.
- Repeatedly relevant business context.

Information that should not automatically become persistent memory includes:

- Casual conversation.
- Temporary speculation.
- Unconfirmed assumptions.
- Irrelevant personal details.
- Transient tool output.
- One-time questions with no future relevance.

### Scope Assignment

When creating a memory record, the system must assign the correct scope:

- **Admin Private:** For administrative context accessible only to the organization's Admin within that organization.
- **Employee Private:** For employee-specific context accessible only to the employee owner.
- **Workspace-Shared:** For context shared within a specific workspace — readable by authorized workspace employees, writable only by Organization Admin.
- **Organization-Shared:** For official company-wide knowledge — readable by authorized organization members, writable only by Organization Admin.

Scope assignment must be validated by the backend. Users cannot elevate their own memory access scope. Employees cannot gain write access to Workspace-Shared or Organization-Shared memory through workspace membership or designation.

## 6.5 Confirmation Requirements

The system should distinguish:

**Directly confirmed information**

Information explicitly provided or confirmed by the user.

**Source-derived information**

Information extracted from an email, meeting, task, or other application record.

**AI-inferred information**

A conclusion generated from available evidence.

AI-inferred information must not be represented as user-confirmed fact.

Important or ambiguous memory updates should be presented for confirmation when necessary.

# 7. MEMORY RETRIEVAL WORKFLOW

## 7.1 Objective

Retrieve the smallest useful set of memory records needed to answer a request or execute a workflow.

## 7.2 Retrieval Inputs

- User request.
- User identity.
- User's organization membership.
- User's workspace membership.
- User's role within the organization.
- Conversation environment.
- Current workflow.
- Relevant entities.
- Time constraints.
- Required memory scope access.

## 7.3 Retrieval Lifecycle

1. Receive context retrieval request.
2. Validate user identity and organization membership.
3. Validate user's workspace membership for the requested workspace.
4. Identify the user's authorized memory scopes:
   - Employee Private (user's own private memories).
   - Workspace-Shared (memories in user's assigned workspace).
   - Organization-Shared (authorized organization-wide knowledge).
   - Admin Private (never for employee assistants; admin's own private memories only).
5. Identify relevant memory categories within authorized scopes.
6. Extract important query concepts and entities.
7. Apply structured filters including scope-based authorization.
8. Retrieve candidate records.
9. Perform semantic retrieval where useful.
10. Apply recency and relevance considerations.
11. Resolve duplicates and superseded records.
12. Check source availability and validity.
13. Rank relevant memories.
14. Assemble context.
15. Return memory records with source references.

## 7.4 Retrieval Strategies

### A. Structured Retrieval

Used when information is known and can be queried through metadata.

Examples:

- Current timezone.
- Active initiatives.
- Pending commitments.
- Important contacts.

### B. Semantic Retrieval

Used when the user asks a natural-language question that may not match the exact wording of stored information.

Example:

"What was the product direction we discussed earlier?"

Semantic retrieval may identify relevant memories even when the original wording differs.

### C. Relationship-Based Retrieval

Used when context depends on relationships between entities.

Example:

"Show me the outstanding work related to this customer."

The retrieval process may connect customer information with related initiatives, tasks, commitments, and emails.

### D. Recency-Based Retrieval

Used when recent operational information is important.

Example:

"What changed since yesterday?"

The retrieval process should prioritize recent records while preserving source references.

## 7.5 Hybrid Retrieval

The preferred retrieval approach combines:

- Structured filtering.
- Semantic similarity.
- Recency.
- Entity relationships.
- Memory validity.
- Source relevance.

The final ranking strategy should be evaluated using representative ActFlow queries.

# 8. MEMORY CONTEXT ASSEMBLY

Retrieval results must be converted into a usable context package for the relevant AI workflow.

## 8.1 Assembly Process

1. Receive retrieved memory records.
2. Remove duplicate information.
3. Exclude invalid or superseded records.
4. Identify conflicting information.
5. Group records by category.
6. Preserve relevant source references.
7. Prioritize information by relevance.
8. Apply context-size constraints.
9. Produce a structured context package.

## 8.2 Context Package

The context package should conceptually contain:

- Relevant founder profile information.
- Relevant business knowledge.
- Relevant recent operations.
- Relevant source references.
- Related business entities.
- Data freshness information.
- Known uncertainty or missing information.

## 8.3 Context Selection

The system should not load all four memory layers for every request.

Examples:

| Request | Relevant context |
|---|---|
| Draft an email | Communication preferences, recipient and email context |
| Prepare for a meeting | Calendar, related emails, tasks and commitments |
| Discuss product strategy | Business Knowledge and relevant conversation history |
| Plan today's priorities | Recent Operations, calendar, tasks and commitments |
| Ask about working preferences | Founder Profile |

# 9. MEMORY UPDATE WORKFLOW

## 9.1 Objective

Keep persistent memory accurate as business circumstances and user preferences evolve.

## 9.2 Update Lifecycle

1. Identify new information.
2. Retrieve related existing memories.
3. Compare the new information with existing records.
4. Determine whether it adds, corrects, or conflicts with existing information.
5. Assess source quality.
6. Determine whether confirmation is required.
7. Prepare an update proposal.
8. Validate the proposed change.
9. Apply the update through Memory Management.
10. Preserve historical traceability where appropriate.
11. Update retrieval representations.
12. Record the update event.

## 9.3 Update Types

**Create**

No suitable existing memory exists.

**Enrich**

New information adds detail without changing the existing meaning.

**Correct**

An existing memory contains inaccurate information.

**Supersede**

A previously valid fact or decision is no longer current.

**Expire**

Information is no longer relevant under its retention policy.

**Delete**

Information must be removed under an authorized deletion request or applicable policy.

## 9.4 Example

Existing memory:

"The product is being developed for small agencies."

New user-confirmed information:

"The target market has changed to mid-market B2B companies."

The memory system should not simply append both statements as equally current facts.

It should preserve the historical record where appropriate and mark the new target market as current.

# 10. MEMORY CONFLICT RESOLUTION

## 10.1 Objective

Prevent contradictory memories from being used as if they were simultaneously true.

## 10.2 Potential Conflicts

- Different business descriptions.
- Changed product direction.
- Updated working preferences.
- Conflicting deadlines.
- Different versions of a strategic decision.
- Outdated contact information.

## 10.3 Resolution Principles

The system should consider:

1. Source authority.
2. Explicit user confirmation.
3. Source timestamp.
4. Record validity.
5. Whether the information describes a change over time.
6. Whether the conflict can be resolved safely.

A newer statement should not automatically override every older statement.

For example, a recent speculative discussion should not automatically replace an explicitly confirmed business decision.

## 10.4 Unresolved Conflicts

If the available evidence is insufficient:

- Preserve both source references.
- Mark the conflict.
- Avoid presenting either as definitively current.
- Request user clarification when the distinction materially affects the answer or an action.

# 11. Admin and Employee Assistant Memory Access

ActFlow supports separate admin and employee assistant contexts.

## 11.1 Admin Assistant Context

May contain:

- Organization Admin's own organization-scoped private memories.
- Authorized organization-shared memories (read-only unless creating or modifying).
- Authorized workspace information.
- Organization overview.
- Employee and workspace information permitted by admin role.
- Organization-level decisions and policies.
- Authorized operational information.

Must never automatically include another person's private memories.

## 11.2 Employee Assistant Context

May contain:

- Employee's own private memories.
- Employee's assigned workspace-shared memories (read-only).
- Authorized organization-shared memories (read-only).
- Employee's own tasks and commitments.
- Relevant workspace context.
- Authorized organizational context.

Must never include:

- Organization Admin Private Memory.
- Other employees' private memories.
- Unauthorized workspace information.
- Restricted administrative information.

## 11.3 Organization-Wide Rules

Organization-shared rules and policies should be available to employee assistants across authorized workspaces.

The system must not create separate copies of the same official company rule for every workspace.

A shared organizational knowledge source with permission-aware retrieval is used instead.

## 11.4 Independent Conversation Environments

Daily Workspace and General Assistant conversations remain independent environments.

Memory retrieval does not merge conversation histories.

A memory record can be available to both environments without exposing the full conversation in which it originated.

Access to a source record must still follow its own authorization rules.

# 12. MEMORY AND CONVERSATION LIFECYCLE

Conversation persistence and memory persistence are independent processes.

## 12.1 Conversation History

Conversation Management owns:

- Messages.
- Conversation identifiers.
- Environment association.
- Message ordering.
- Conversation lifecycle.

## 12.2 Memory Lifecycle

Memory Management owns:

- Memory records.
- Memory categories.
- Source references.
- Memory versions.
- Retrieval representations.
- Memory validity.
- Memory updates.

## 12.3 Relationship Between Them

A conversation may be used as a source for memory ingestion.

However:

- Not every message becomes memory.
- Memory can exist without a conversation.
- Deleting a conversation does not automatically define the retention policy for every derived memory.
- Deleting a memory must not silently rewrite the original conversation history.

Where deletion or retention requirements apply to derived information, the system must follow an explicit data governance policy.

# 13. MEMORY STORAGE ARCHITECTURE

## 13.1 PostgreSQL

PostgreSQL is the authoritative persistence layer for memory records and metadata.

It should support:

- Memory record storage.
- Ownership and workspace relationships.
- Category metadata.
- Source references.
- Version history.
- Validity status.
- Retention information.
- Relationships between memories.

## 13.2 pgvector

pgvector provides vector similarity retrieval.

It should support:

- Memory embeddings.
- Semantic search.
- Similarity-based candidate retrieval.
- Hybrid retrieval with relational filters.

Vector data must remain associated with its underlying memory record.

## 13.3 Redis

Redis may support:

- Temporary retrieval caching.
- Short-lived workflow context.
- Background processing coordination.
- Frequently accessed derived context.

Redis must not become the authoritative store for persistent business memory.

## 13.4 Storage Responsibility

| Technology | Responsibility |
|---|---|
| PostgreSQL | Authoritative memory records |
| pgvector | Semantic retrieval |
| Redis | Temporary caching and coordination |
| LangGraph | Workflow-level context and execution state |
| Langfuse | LLM execution traces and observability |

# 14. MEMORY FRESHNESS AND RETENTION

## 14.1 Freshness

Different memory categories require different freshness policies.

| Layer | Freshness expectation |
|---|---|
| Founder Profile | Updated when confirmed changes occur |
| Business Knowledge | Updated when business information changes |
| Recent Operations | Frequently refreshed |
| Ephemeral Context | Limited to active workflow needs |

## 14.2 Recent Operations Retention

The expected Recent Operations window is typically 7–14 days.

This is a proposed operating window, not a replacement for domain-specific retention rules.

For example, a task or commitment may remain active after its original operational context becomes old.

The authoritative task or commitment record must remain available according to its own lifecycle.

## 14.3 Expiration

When information expires:

- It should no longer appear as current context.
- Its validity state should be updated.
- Related retrieval representations should be refreshed or invalidated.
- Historical records should be retained or removed according to the applicable policy.

## 14.4 Retention Configuration

Exact retention periods for individual memory categories, conversation-derived memory, embeddings, and audit-related information remain implementation decisions.

They must be defined consistently with the security and data deletion requirements.

# 15. MEMORY INSPECTION AND USER CONTROL

## 15.1 Objective

Give users visibility and control over the information ActFlow retains.

## 15.2 Expected Capabilities

Users should be able to:

- View stored memories.
- Browse by category.
- Inspect source references.
- Understand when a memory was created.
- Identify outdated information.
- Correct inaccurate information.
- Confirm proposed updates.
- Remove eligible memory records.
- Review important memory changes.

## 15.3 Memory Inspection

A memory detail view should conceptually expose:

- Memory content.
- Memory category.
- Current status.
- Source information.
- Creation date.
- Last updated date.
- Relevant relationships.
- Version history where applicable.

## 15.4 User Corrections

When a user corrects a memory, the system should:

1. Identify the target memory.
2. Validate ownership.
3. Record the correction request.
4. Apply the authorized change.
5. Preserve appropriate version history.
6. Refresh retrieval representations.
7. Confirm the resulting state.

# 16. MEMORY SECURITY AND PRIVACY

Memory can contain sensitive business information and must follow the application's security architecture.

Requirements:

1. Enforce user and workspace ownership.
2. Apply authorization before retrieval.
3. Prevent cross-workspace memory access.
4. Protect stored data.
5. Encrypt data in transit and at rest.
6. Restrict memory-management tools.
7. Avoid exposing unrelated memories in prompts.
8. Treat retrieved external content as untrusted.
9. Prevent prompt injection from changing memory authorization.
10. Record important memory modifications.
11. Support account deletion and associated data removal.

Memory retrieval must never grant permission to execute an external action.

# 17. MEMORY OBSERVABILITY

Memory operations should be observable independently from ordinary LLM generation.

## 17.1 Important Events

Record relevant events such as:

- Memory ingestion started.
- Candidate memory extracted.
- Memory proposal created.
- Memory confirmed.
- Memory updated.
- Memory superseded.
- Memory expired.
- Memory deleted.
- Retrieval completed.
- Retrieval returned no results.
- Retrieval failed.
- Memory conflict detected.

## 17.2 Retrieval Metrics

Potential metrics:

- Retrieval latency.
- Candidate count.
- Final result count.
- Semantic similarity distribution.
- Cache hit rate.
- Retrieval failure rate.
- Source coverage.
- Context size.

## 17.3 Memory Quality Metrics

Potential evaluation dimensions:

- Retrieval relevance.
- Memory accuracy.
- Duplicate memory rate.
- Conflict detection quality.
- Update correctness.
- Source traceability.
- Stale memory usage.
- User correction frequency.

## 17.4 Observability Boundary

Langfuse may record relevant LLM traces and workflow metadata.

Sensitive memory content should not be indiscriminately copied into observability systems.

Detailed instrumentation and retention requirements belong in OBSERVABILITY.md.

# 18. MEMORY EVALUATION

Memory quality should be tested using representative business scenarios.

## 18.1 Retrieval Evaluation

Test whether ActFlow retrieves the correct information for:

- Founder preferences.
- Business descriptions.
- Active initiatives.
- Historical decisions.
- Recent operational changes.
- Related customer information.

## 18.2 Update Evaluation

Test whether the system correctly:

- Creates a new memory.
- Enriches existing information.
- Corrects inaccurate information.
- Supersedes outdated information.
- Detects conflicts.
- Avoids unnecessary memory creation.

## 18.3 Isolation Evaluation

Test whether:

- Daily Assistant retrieves only authorized context.
- General Assistant retrieves only authorized context.
- Shared memory remains accessible to both environments.
- Conversation histories remain independent.
- Unauthorized workspace records cannot be retrieved.

## 18.4 Evaluation Principle

Memory quality must be evaluated independently from response fluency.

A well-written answer based on stale or incorrect memory is still a memory-system failure.

# 19. MVP MEMORY SCOPE

## Current Implementation (2026-11-07)

ADR-013 establishes an explicit-user slice: PostgreSQL records/version history, private/workspace/explicit organization scopes, reviewed conversation provenance, corrections, supersession, exclusion/restoration and hard deletion. Recent Operations has user-selected validity; Ephemeral Context is never automatically promoted.

Lexical retrieval uses English terms, strongest distinct term coverage and rank/recency. Generation receives at most five complete shared records and 6,000 characters of untrusted reference data. Private records never enter workspace-visible replies. IDs/versions, not content, accompany generation metadata; stale grounded replies are omitted from future model context without rewriting transcripts.

Dependencies propagate from retained grounded assistant history into later reply metadata even when a follow-up retrieves no new memory. Deletion/exclusion/correction/supersession therefore invalidates repeated/transitive answers as well as directly grounded ones. This is conservative dependency tracking, not a claim that model-generated statements are factually verified.

This is not semantic retrieval/automatic extraction. No embedding provider/dimension or vector table/index was introduced. Semantic/unkeyed conflict discovery and automatic retention/purge remain unfinished. Private-memory assistance requires an owner-only response boundary.

## 19.1 Included

The MVP should support:

- Admin Private Memory (organization-scoped, Admin-only read/write).
- Employee Private Memory (employee-only read/write).
- Workspace-Shared Memory (authorized workspace employees read; Organization Admin only write).
- Organization-Shared Memory (authorized organization members read; Organization Admin only write).
- Persistent memory records.
- Source references.
- Structured retrieval.
- Semantic retrieval using pgvector.
- Shared memory access across both assistants (read-only for shared scopes).
- Controlled memory updates.
- Memory correction and supersession.
- Basic memory inspection.
- Authorization-aware retrieval across four scopes.
- Memory retrieval enforcement independent of system prompts or frontend visibility.

## 19.2 Deferred or Unresolved

The following require further product and implementation decisions:

- Advanced automatic memory consolidation.
- Sophisticated relationship graph traversal.
- User-configurable retention policies.
- Automated memory importance scoring.
- Advanced memory conflict resolution.
- Cross-workspace memory sharing beyond organization-shared scope.
- Automated extraction from every conversation.
- Advanced memory analytics.
- Owner automatic employee workspace assignment (explicitly deferred — Owner does not receive automatic assignment).

These capabilities should not be assumed to be part of the MVP merely because they are included in the broader architecture.

# 20. ACCEPTANCE CRITERIA

The memory subsystem is considered ready when:

1. Four memory scopes are implemented and enforced (Admin Private, Employee Private, Workspace-Shared, Organization-Shared).
2. Persistent business memory is separated from conversation history.
3. PostgreSQL remains authoritative for memory records.
4. pgvector supports semantic retrieval.
5. Memory records retain source references where available.
6. Retrieval respects user, workspace, and organization authorization.
7. Admin and Employee Assistants can access only their authorized memory scopes.
8. Daily and General Assistant conversation histories remain independent.
9. Memory ingestion follows eligibility rules and correct scope assignment.
10. AI-inferred information is distinguishable from confirmed information.
11. Updates support correction and supersession.
12. Conflicts are not silently resolved without sufficient evidence.
13. Organization-Shared Memory writes are restricted to Organization Admin only.
14. Employees cannot modify Organization-Shared Memory.
15. Private memory isolation is enforced by backend authorization, not frontend visibility.
16. Users can inspect and correct retained information within their access scope.
17. Important memory operations are observable.
18. Memory deletion and retention follow defined governance policies.
19. Retrieval and update quality can be evaluated independently.

# 21. OPEN ARCHITECTURE DECISIONS

The following decisions must be finalized before implementation.

| Decision | Current direction | Status |
|---|---|---|
| Primary memory database | PostgreSQL | Proposed |
| Semantic retrieval | pgvector | Proposed |
| Temporary cache | Redis | Proposed |
| Memory hierarchy | Four layers | Defined |
| Recent Operations window | 7–14 days | Proposed |
| Automatic memory extraction | Selective, not universal | Defined principle |
| User confirmation | Required for important ambiguous updates | Proposed |
| Memory versioning | Preserve meaningful changes | Proposed |
| Memory inspection UI | Basic MVP capability | Proposed |
| Advanced consolidation | Deferred | Deferred |
| Exact retention periods | To be defined | Open |
| Embedding model | To be selected | Open |
| Retrieval ranking strategy | Hybrid retrieval | Proposed |
| Memory schema details | Database design | To be finalized |
| Workspace-Shared write permissions | Organization Admin only | **Finalized** |
| Admin Private memory scope | Organization-scoped (one Admin per organization) | **Finalized** |

# 22. RELATIONSHIP WITH OTHER DOCUMENTS

| Document | Responsibility |
|---|---|
| ARCHITECTURE.md | Overall system architecture |
| SYSTEM_DESIGN.md | Operational system behavior |
| AGENT_DESIGN.md | Agent responsibilities and boundaries |
| AGENT_WORKFLOWS.md | Agent workflow execution |
| MEMORY_ARCHITECTURE.md | Memory storage, retrieval and lifecycle |
| DATABASE_SCHEMA.md | Physical data structures |
| API_SPECIFICATION.md | Application API contracts |
| GUARDRAILS.md | AI safety and authorization constraints |
| EVALUATION.md | Evaluation methodology |
| OBSERVABILITY.md | Monitoring and tracing |

---

# 23. DEFINITION OF DONE

The memory architecture is ready for implementation when:

- Memory ownership is clearly defined.
- Memory categories and lifecycles are documented.
- Application data ownership is preserved.
- Ingestion and retrieval workflows are specified.
- Update and conflict-handling rules are defined.
- User inspection and correction are supported by the product design.
- Security boundaries are documented.
- Retention policies are finalized.
- Database and API designs can implement the architecture without ambiguous ownership.

**End of MEMORY_ARCHITECTURE.md**
