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

## 2.6 Memory Must Respect Authorization Boundaries

Memory retrieval must respect:

- User identity.
- Workspace ownership.
- Conversation environment.
- Resource permissions.
- Data retention policies.

# 3. MEMORY ARCHITECTURE OVERVIEW

ActFlow uses a hierarchical memory architecture consisting of four primary layers.

<escape>```mermaid
flowchart TB
    A["ActFlow Memory System"]

    A --> B["1. Founder Profile"]
    A --> C["2. Business Knowledge"]
    A --> D["3. Recent Operations"]
    A --> E["4. Ephemeral Context"]

    B --> B1["Preferences"]
    B --> B2["Working Patterns"]
    B --> B3["Communication Preferences"]

    C --> C1["Business Information"]
    C --> C2["Initiatives"]
    C --> C3["Relationships"]
    C --> C4["Strategic Decisions"]

    D --> D1["Recent Decisions"]
    D --> D2["Operational Activity"]
    D --> D3["Pending Work"]
    D --> D4["Recent Events"]

    E --> E1["Active Workflow State"]
    E --> E2["Temporary Tool Results"]
    E --> E3["Meeting Scratchpad"]

    B --> F["Context Retrieval"]
    C --> F
    D --> F
    E --> F

    F --> G["Daily Assistant"]
    F --> H["General Assistant"]
    F --> I["Scheduled Workflows"]
    F --> J["Action Workflows"]
```</escape>

## 3.1 Layer 1 — Founder Profile

**Purpose:** Preserve relatively stable information about how the founder works and communicates.

Examples:

- Preferred timezone.
- Working hours.
- Communication preferences.
- Important contacts.
- Preferred meeting arrangements.
- Decision-making preferences.
- Explicitly stated working preferences.

Characteristics:

- Long-lived.
- Relatively low update frequency.
- High reuse across workflows.
- Strong preference for user-confirmed information.

Example:

The founder prefers concise email drafts with a professional but natural tone.

This preference may influence email drafting across multiple conversations.

## 3.2 Layer 2 — Business Knowledge

**Purpose:** Preserve information about the user's business and strategic environment.

Examples:

- Business description.
- Product definitions.
- Active initiatives.
- Business objectives.
- Important partners.
- Customer relationships.
- Ongoing deals.
- Strategic decisions.
- Business constraints.

Characteristics:

- Long-lived but changeable.
- May be updated as business circumstances evolve.
- Requires source references.
- Should support relationships between related records.

Example:

An initiative is currently focused on launching a new product in a particular market.

The memory record should be updated when the user confirms a change in its status or direction.

## 3.3 Layer 3 — Recent Operations

**Purpose:** Preserve recent operational context that may be useful across conversations.

Typical retention window: 7–14 days, subject to the applicable data retention policy.

Examples:

- Recent emails.
- Daily activity summaries.
- Recent business decisions.
- Pending work.
- Current operational states.
- Recent meeting outcomes.
- Important communication updates.

Characteristics:

- Frequently changing.
- Time-sensitive.
- Associated with operational records.
- Often retrieved using recency and relevance together.

Recent Operations should not become an uncontrolled duplicate of Gmail, Calendar, Tasks, or Commitments.

The underlying domain records remain authoritative.

## 3.4 Layer 4 — Ephemeral Context

**Purpose:** Hold temporary information required during an active interaction or workflow.

Examples:

- Active meeting scratchpad.
- Temporary tool responses.
- Intermediate reasoning results.
- Current workflow context.
- Temporary retrieval results.

Characteristics:

- Short-lived.
- Workflow-specific.
- Not automatically promoted to persistent memory.
- Governed by workflow retention and security requirements.

Ephemeral context should be discarded when it is no longer needed, subject to execution and audit requirements.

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
- User and workspace identity.
- Conversation environment.
- Current workflow.
- Relevant entities.
- Time constraints.
- Required memory categories.

## 7.3 Retrieval Lifecycle

1. Receive context retrieval request.
2. Validate user and workspace authorization.
3. Identify relevant memory categories.
4. Extract important query concepts and entities.
5. Apply structured filters.
6. Retrieve candidate records.
7. Perform semantic retrieval where useful.
8. Apply recency and relevance considerations.
9. Resolve duplicates and superseded records.
10. Check source availability and validity.
11. Rank relevant memories.
12. Assemble context.
13. Return memory records with source references.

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

# 11. DAILY AND GENERAL ASSISTANT MEMORY ACCESS

## 11.1 Shared Memory

Both conversational environments can retrieve authorized shared business memory.

This allows the founder to discuss business context in either environment without repeatedly explaining it.

## 11.2 Independent Conversation History

The following must remain separate:

- Daily Workspace conversation history.
- General Assistant conversation history.

Memory retrieval does not merge the histories.

## 11.3 Daily Assistant

The Daily Assistant prioritizes:

- Recent Operations.
- Today's calendar.
- Pending tasks.
- Outstanding commitments.
- Relevant Founder Profile information.
- Relevant Business Knowledge.

## 11.4 General Assistant

The General Assistant prioritizes:

- Founder Profile.
- Business Knowledge.
- Relevant long-term decisions.
- Relevant Recent Operations.
- Its own conversation history.

## 11.5 Environment Boundary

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

## 19.1 Included

The MVP should support:

- Founder Profile memory.
- Business Knowledge memory.
- Recent Operations context.
- Ephemeral workflow context.
- Persistent memory records.
- Source references.
- Structured retrieval.
- Semantic retrieval using pgvector.
- Shared memory access across both assistants.
- Controlled memory updates.
- Memory correction and supersession.
- Basic memory inspection.
- Authorization-aware retrieval.

## 19.2 Deferred or Unresolved

The following require further product and implementation decisions:

- Advanced automatic memory consolidation.
- Sophisticated relationship graph traversal.
- User-configurable retention policies.
- Automated memory importance scoring.
- Advanced memory conflict resolution.
- Cross-workspace memory sharing.
- Automated extraction from every conversation.
- Advanced memory analytics.

These capabilities should not be assumed to be part of the MVP merely because they are included in the broader architecture.

# 20. ACCEPTANCE CRITERIA

The memory subsystem is considered ready when:

1. The four memory layers are represented appropriately.
2. Persistent business memory is separated from conversation history.
3. PostgreSQL remains authoritative for memory records.
4. pgvector supports semantic retrieval.
5. Memory records retain source references where available.
6. Retrieval respects user and workspace authorization.
7. Daily and General Assistants can access shared authorized memory.
8. Their conversation histories remain independent.
9. Memory ingestion follows eligibility rules.
10. AI-inferred information is distinguishable from confirmed information.
11. Updates support correction and supersession.
12. Conflicts are not silently resolved without sufficient evidence.
13. Recent Operations follows an explicit freshness policy.
14. Ephemeral context is not automatically promoted to persistent memory.
15. Users can inspect and correct retained information.
16. Important memory operations are observable.
17. Memory deletion and retention follow defined governance policies.
18. Retrieval and update quality can be evaluated independently.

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