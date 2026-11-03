# MODEL ROUTING
## ActFlow — LLM Provider Abstraction, Model Selection & Routing Strategy

**Document Type:** AI Engineering Specification  
**Product:** ActFlow  
**Status:** Draft v1.0  
**Target Release:** MVP Q1 2027

---

# 1. Purpose

Model Routing defines how ActFlow selects, invokes, monitors, and manages the language models used across its AI agents and workflows.

ActFlow contains multiple AI capabilities:

- Daily Assistant.
- General Assistant.
- Email Intelligence.
- Meeting Intelligence.
- Task Management.
- Commitment Management.
- Memory Management.
- Action Planning.

These capabilities do not necessarily require the same model.

For example:

- Email classification may need a fast and inexpensive model.
- Meeting preparation may require stronger reasoning and context synthesis.
- General Assistant conversations may need a balanced model.
- Structured extraction may prioritize output consistency.
- Complex action planning may require stronger reasoning and validation.

Using one model for every operation can increase cost, latency, and unnecessary complexity.

ActFlow should therefore use a centralized model-routing layer that selects an appropriate model based on the operation's requirements.

The routing system must answer:

1. Which model should execute a particular AI task?
2. Which providers are available?
3. What happens when a provider fails?
4. When should a task use a stronger model?
5. How should cost and latency influence selection?
6. How should structured output requirements affect routing?
7. How can models be changed without modifying every agent?
8. How should model performance be evaluated?
9. How can the system prevent uncontrolled retries and routing loops?

# 2. Core Design Principles

## 2.1 Centralized Model Management

Agents should not independently manage provider credentials, model endpoints, fallback logic, or provider-specific configuration.

They should request model capabilities through a centralized abstraction.

This prevents provider-specific logic from spreading throughout the application.

## 2.2 Task-Based Routing

Model selection should depend on the task rather than simply selecting the most powerful available model.

The routing system should consider:

- Task complexity.
- Required reasoning capability.
- Structured output requirements.
- Context size.
- Latency requirements.
- Cost constraints.
- Provider availability.
- Task criticality.

## 2.3 Provider Independence

ActFlow should avoid tightly coupling agent implementations to a particular model provider.

A provider can be changed without requiring every agent to be rewritten.

Provider-specific capabilities and limitations must still be represented explicitly.

## 2.4 Reliability Before Optimization

A routing decision should not optimize cost at the expense of correctness or safety.

For example, an action-planning operation must satisfy its validation and reasoning requirements even if a cheaper model is available.

## 2.5 Observable Decisions

Every routing decision should be explainable through metadata.

The system should be able to determine:

- Why a model was selected.
- Which routing policy was applied.
- Which provider was invoked.
- Whether fallback occurred.
- Whether the request was retried.
- What the final result was.

# 3. Model Routing Architecture

## 3.1 High-Level Components

The proposed architecture contains six components.

**1. Agent Layer**

Agents request model execution for a specific operation.

Examples:

- Email classification.
- Meeting preparation.
- General conversation.
- Task extraction.

**2. Model Gateway**

Provides a consistent interface for model invocation.

Responsibilities:

- Accept model requests.
- Normalize provider interfaces.
- Manage provider configuration.
- Apply common invocation policies.
- Return normalized responses.

**3. Routing Engine**

Determines which model should execute a request.

Responsibilities:

- Read task requirements.
- Evaluate routing policies.
- Select an eligible model.
- Apply fallback rules.
- Enforce routing constraints.

**4. Provider Adapters**

Connect the model gateway to individual providers.

Responsibilities:

- Provider-specific request formatting.
- Authentication.
- Response normalization.
- Error normalization.
- Provider capability handling.

**5. Configuration Registry**

Stores:

- Available providers.
- Model identifiers.
- Task-to-model policies.
- Model capabilities.
- Fallback relationships.
- Cost configuration.
- Operational limits.

**6. Observability Layer**

Records:

- Routing decisions.
- Model invocations.
- Latency.
- Token usage.
- Cost.
- Provider failures.
- Fallback events.

## 3.2 Architecture Flow

A typical model request follows this sequence:

1. An agent requests model execution.
2. The Model Gateway receives the request.
3. The Routing Engine identifies the task type.
4. The routing policy evaluates the task requirements.
5. Eligible models are identified.
6. The selected provider adapter executes the request.
7. The provider response is normalized.
8. Output validation is performed by the appropriate application layer.
9. The response is returned to the agent.
10. Routing and execution metadata are recorded.

If the selected provider fails, the system applies the configured retry or fallback policy.

# 4. Model Gateway

## 4.1 Purpose

The Model Gateway is the centralized entry point for all model invocations.

Its purpose is to hide provider-specific implementation differences from agents.

Agents should describe what they need rather than how a particular provider works.

For example, an agent should request:

- A classification operation.
- A structured extraction operation.
- A conversational response.
- A reasoning-intensive operation.

The gateway determines the appropriate model and provider.

## 4.2 Responsibilities

The gateway should manage:

- Provider abstraction.
- Model invocation.
- Request normalization.
- Response normalization.
- Timeout policies.
- Retry coordination.
- Usage metadata.
- Error normalization.
- Routing metadata.
- Provider-specific capabilities.

It should not own business authorization or execute external business actions.

## 4.3 Separation From the API Gateway

The API Gateway and Model Gateway solve different problems.

| API Gateway | Model Gateway |
|---|---|
| Handles incoming application requests | Handles model invocation |
| Authentication and request-level controls | Provider and model selection |
| API rate limiting | Model usage limits |
| API routing | LLM routing |
| HTTP-level observability | LLM-level observability |

They should remain separate architectural responsibilities.

# 5. Provider Abstraction

## 5.1 Provider Adapter

Each supported provider should have an adapter responsible for translating between ActFlow's normalized model interface and the provider's API.

The adapter should handle:

- Authentication.
- Request conversion.
- Response conversion.
- Provider-specific error handling.
- Usage metadata extraction.
- Timeout behavior.
- Capability detection.

## 5.2 Provider Registry

The provider registry maintains the available providers and their supported models.

Each model entry should describe:

| Attribute | Description |
|---|---|
| Provider | Provider name |
| Model identifier | Exact provider model identifier |
| Status | Enabled, disabled, or unavailable |
| Capabilities | Supported task capabilities |
| Context capacity | Supported context size |
| Structured output | Supported output modes |
| Tool calling | Supported tool capabilities |
| Streaming | Whether streaming is supported |
| Input pricing | Configured input cost |
| Output pricing | Configured output cost |
| Timeout policy | Configured invocation timeout |

Capabilities and pricing should be based on provider documentation and periodically reviewed.

Do not assume all models from one provider support the same features.

## 5.3 Provider Configuration

Provider configuration should be separated from agent configuration.

Provider credentials should be managed through secure environment configuration or an appropriate secrets-management system.

Credentials must never be exposed to:

- Frontend applications.
- Agent prompts.
- User-visible responses.
- Ordinary logs.
- Trace attributes.

# 6. Task-Based Routing Strategy

## 6.1 Routing by Task Type

ActFlow should initially define routing policies by operation category.

| Task category | Main requirement | Routing priority |
|---|---|---|
| Simple classification | Fast, consistent output | Latency and cost |
| Structured extraction | Schema compliance | Reliability |
| General conversation | Balanced response quality | Quality and latency |
| Context synthesis | Understand multiple sources | Reasoning and context |
| Meeting preparation | Accurate synthesis | Quality and completeness |
| Complex action planning | Careful reasoning | Reliability and validation |
| Memory retrieval support | Query understanding | Relevance and latency |
| Memory consolidation | Conflict-aware summarization | Accuracy and consistency |

These are task requirements, not permanent assignments to specific models.

## 6.2 Task Profiles

Every model request should identify a task profile.

A task profile defines:

- Task category.
- Required capabilities.
- Output format.
- Maximum context requirements.
- Latency priority.
- Cost priority.
- Retry policy.
- Fallback eligibility.
- Validation requirements.

The profile allows the routing engine to make consistent decisions across agents.

## 6.3 Initial Routing Policy

A reasonable initial strategy is:

**Low-complexity operations**

Use a cost-efficient model when the task is straightforward and output requirements are well-defined.

Examples:

- Basic email classification.
- Simple extraction.
- Short summaries.

**Medium-complexity operations**

Use a balanced model for tasks involving multiple pieces of context or moderate reasoning.

Examples:

- General Assistant responses.
- Meeting summaries.
- Task interpretation.

**High-complexity operations**

Use a stronger reasoning-capable model when task quality depends on deeper synthesis or complex decision analysis.

Examples:

- Complex meeting preparation.
- Cross-source business analysis.
- Complex action planning.

This tiering is a policy abstraction. Exact model assignments should be established through evaluation and benchmarking.

# 7. Routing Decision Engine

## 7.1 Input Requirements

The routing engine should receive:

- Task profile.
- Required capabilities.
- Context requirements.
- Output format.
- Latency preference.
- Cost constraints.
- Eligible provider list.
- Provider health information.

It should not receive unrestricted authority to change application permissions or business-action approval requirements.

## 7.2 Model Eligibility

Before selection, a model must satisfy the minimum requirements.

For example:

A structured extraction task may require a model with an appropriate structured-output capability.

A streaming conversation may require streaming support.

A large-context synthesis operation may require sufficient context capacity.

Models that do not meet mandatory requirements should not be considered eligible.

## 7.3 Selection Criteria

Among eligible models, routing may consider:

1. Quality for the task.
2. Reliability.
3. Latency.
4. Cost.
5. Availability.
6. Context suitability.

The priority of these factors should vary by task profile.

## 7.4 Deterministic Routing First

The MVP should begin with explicit, deterministic routing policies.

For example:

- Email classification uses a configured classification model.
- Meeting preparation uses a configured synthesis model.
- General Assistant uses a configured conversational model.

Dynamic model selection based on live performance can be introduced later.

This reduces unpredictable behavior during early development.

# 8. Fallback and Provider Resilience

## 8.1 Purpose

A model provider may become temporarily unavailable.

Possible failures include:

- Request timeout.
- Provider outage.
- Rate limiting.
- Authentication failure.
- Invalid request.
- Model unavailable.
- Malformed provider response.

The routing system should distinguish recoverable failures from permanent failures.

## 8.2 Failure Classification

| Failure | Expected handling |
|---|---|
| Temporary network failure | Limited retry may be appropriate |
| Provider timeout | Retry or fallback according to policy |
| Rate limit | Respect provider retry guidance |
| Provider outage | Consider an eligible fallback |
| Invalid credentials | Report configuration failure; do not repeatedly retry |
| Invalid request | Correct or reject the request |
| Unsupported capability | Select another eligible model or fail clearly |
| Invalid model response | Validate, then apply a bounded recovery policy |

## 8.3 Fallback Rules

Fallback should follow explicit configuration.

A fallback model must satisfy the original task's minimum requirements.

For example, a fallback for structured extraction must still support the required output behavior.

A cheaper model should not automatically replace a stronger model if doing so violates the task's quality requirements.

## 8.4 Bounded Retries

Retries must be limited.

The routing system should define:

- Maximum attempts.
- Retryable error categories.
- Timeout behavior.
- Backoff strategy.
- Fallback eligibility.
- Final failure behavior.

Retries should not continue indefinitely.

## 8.5 Routing Loop Prevention

The same failed model should not repeatedly select itself as a fallback.

The system should track attempted providers and models within an invocation.

Once the permitted attempts are exhausted, the request should fail with a normalized error.

## 8.6 Idempotency Considerations

LLM calls may be repeated safely in some contexts, but their outputs may differ and their costs may accumulate.

External actions must not be retried merely because an LLM request was retried.

The Model Gateway must remain separate from the business-action execution layer.

# 9. Quality-Based Routing

## 9.1 Purpose

Cost and latency are not sufficient to select the best model.

A model may be inexpensive but produce unreliable classifications or incomplete meeting summaries.

Model quality should be measured for each task category.

## 9.2 Benchmarking

Before assigning a model to a production task, evaluate it against representative datasets.

Relevant measurements include:

- Accuracy.
- Groundedness.
- Completeness.
- Structured output validity.
- Tool-call correctness.
- Hallucination rate.
- Safety behavior.
- Latency.
- Cost.

The detailed evaluation methodology is defined in `EVALUATION.md`.

## 9.3 Model Selection Evidence

Model selection should be based on measured results.

A routing policy should record:

- Candidate models evaluated.
- Dataset or evaluation version.
- Evaluation results.
- Cost measurements.
- Latency measurements.
- Selected model.
- Reason for selection.

This makes model assignments reproducible and reviewable.

# 10. Context and Token Management

## 10.1 Context Assembly

The Model Gateway should not independently decide which business memories, emails, or meetings belong in a prompt.

Context selection belongs to the relevant agent, memory, and workflow components.

The gateway should receive an already assembled request and enforce model-specific context constraints.

## 10.2 Context Capacity

Before invocation, the system should verify that the request fits the selected model's supported context capacity.

If the request is too large, the application should use an explicit context-management strategy.

Possible strategies include:

- Removing irrelevant context.
- Summarizing long material.
- Retrieving only relevant memories.
- Splitting independent processing tasks.
- Selecting a model with sufficient context capacity.

Context reduction must not silently remove information essential to the task.

## 10.3 Token Budget

Task profiles should define token budgets where appropriate.

The system should monitor:

- Input tokens.
- Output tokens.
- Total tokens.
- Token-limit failures.
- Context reduction frequency.

Token limits should be selected based on task requirements and provider capabilities.

# 11. Cost Management

## 11.1 Cost Tracking

Every model invocation should capture usage metadata when available.

Track:

- Input tokens.
- Output tokens.
- Cached input tokens, if supported.
- Provider-reported usage.
- Estimated cost.
- Provider and model.
- Task category.
- Workspace identifier.

Cost calculations should use a versioned pricing configuration.

Do not assume provider pricing is permanent.

## 11.2 Cost Attribution

ActFlow should be able to understand cost at multiple levels:

- Per model.
- Per provider.
- Per agent.
- Per workflow.
- Per workspace.
- Per user.
- Per day or month.

This helps identify expensive workflows and unexpected usage patterns.

## 11.3 Cost Controls

Possible controls include:

- Maximum token budgets.
- Per-workflow usage limits.
- Per-workspace usage limits.
- Provider-level rate limits.
- Bounded retries.
- Low-cost models for suitable tasks.
- Caching for eligible operations.

Cost limits must not silently weaken safety or validation requirements.

# 12. Caching and Model Routing

Caching can reduce latency and repeated model costs, but it must be applied carefully.

## 12.1 Eligible Operations

Potential caching candidates:

- Reusable deterministic metadata.
- Stable classification results for unchanged inputs.
- Repeated read-only analysis where freshness requirements permit.
- Embedding generation for unchanged content.

## 12.2 Cache Restrictions

Do not blindly cache:

- Personalized conversational responses.
- Responses dependent on recent business events.
- Authorization-sensitive results.
- Time-sensitive meeting information.
- Outputs dependent on changing email or calendar state.

Cache keys must include all relevant input and configuration versions.

## 12.3 Cache Invalidation

Cached results should be invalidated or bypassed when relevant dependencies change.

Examples:

- Source email changes.
- Calendar event changes.
- Relevant memory is superseded.
- Prompt version changes.
- Model configuration changes.
- User permissions change.

Redis may support this caching layer, but PostgreSQL remains the authoritative source of application and business state.

# 13. Streaming Support

General Assistant and Daily Assistant interactions may require streaming responses.

The Model Gateway should normalize streaming behavior where providers support it.

Important requirements:

- Consistent stream lifecycle.
- Partial response handling.
- Client disconnection handling.
- Provider timeout handling.
- Cancellation propagation.
- Final response persistence.
- Token and usage accounting where available.

A partial response must not be treated as a completed and persisted conversation response.

The system should distinguish:

- Streaming started.
- First token received.
- Streaming completed.
- Streaming interrupted.
- Response persisted.

# 14. Structured Output and Tool Calling

## 14.1 Structured Output

Certain ActFlow operations require machine-readable results.

Examples:

- Email classification.
- Task extraction.
- Commitment extraction.
- Meeting preparation.
- Action proposals.

The selected model must satisfy the operation's output requirements.

## 14.2 Validation

Model output must be validated by the application before it is accepted.

Validation should include:

- Schema compliance.
- Required fields.
- Field types.
- Allowed enum values.
- Business rules.
- Reference validity.
- Output completeness.

A model returning syntactically valid structured data does not guarantee that the data is factually correct.

## 14.3 Tool Calling

Provider support for tool calling may differ.

The provider adapter should normalize supported tool-call representations.

However:

- Model tool proposals are not authorization.
- Tool arguments must be validated.
- Backend permissions must be checked independently.
- Consequential actions require the appropriate approval.
- Agents cannot bypass the owning backend domain service.

The rules in `GUARDRAILS.md` remain authoritative.

# 15. Prompt and Model Versioning

Model behavior can change when either the prompt or the model configuration changes.

ActFlow should track both.

Each invocation should be associated with:

- Agent name.
- Workflow name.
- Prompt identifier.
- Prompt version.
- Provider.
- Model identifier.
- Routing policy version.
- Relevant generation configuration.

This makes it possible to compare output quality across different configurations.

A model upgrade should not be treated as an isolated infrastructure change if it can affect user-visible behavior.

It should undergo relevant regression evaluation before production rollout.

# 16. Model Configuration Management

Model configuration should be centrally managed.

Recommended configuration categories:

**Provider configuration**

- Provider identity.
- Endpoint configuration.
- Authentication reference.
- Availability status.

**Model configuration**

- Provider model identifier.
- Capability metadata.
- Context capacity.
- Streaming support.
- Structured output support.
- Tool calling support.

**Routing configuration**

- Task profile.
- Primary model.
- Eligible fallback models.
- Latency constraints.
- Cost constraints.
- Retry policy.

**Operational configuration**

- Timeout.
- Maximum attempts.
- Usage limits.
- Enable/disable status.

Configuration changes should be versioned and auditable.

Production changes should not require editing every agent's implementation.

# 17. Security and Reliability Requirements

The model-routing layer must enforce the following principles:

1. Provider credentials remain server-side.
2. Agents cannot access provider secrets.
3. Users cannot select unauthorized internal provider configurations.
4. Model selection cannot bypass backend authorization.
5. Model output is treated as untrusted until validated.
6. Provider failures cannot cause uncontrolled retry loops.
7. Sensitive prompts and responses follow the observability privacy policy.
8. Routing decisions are recorded.
9. Provider-specific errors are normalized.
10. External business actions remain outside the Model Gateway.

# 18. Integration With Other ActFlow Components

| Component | Model-routing responsibility |
|---|---|
| Daily Assistant | Select conversational model |
| General Assistant | Select conversational and reasoning models |
| Email Intelligence | Select classification and extraction models |
| Meeting Intelligence | Select synthesis model |
| Task Management | Select structured extraction model |
| Commitment Management | Select extraction and reasoning model |
| Memory Management | Select summarization and consolidation model |
| Action Planning | Select reasoning-capable model |

An agent may invoke multiple model tasks in one workflow.

Each invocation should be routed according to its own task profile rather than assuming that the entire workflow must use one model.

# 19. Proposed Technology Stack

The following are candidates, not finalized choices.

| Concern | Proposed option | Responsibility |
|---|---|---|
| Model abstraction | LiteLLM | Unified provider interface |
| Agent orchestration | LangGraph | Stateful AI workflows |
| LLM observability | Langfuse | Model and workflow tracing |
| Distributed tracing | OpenTelemetry | End-to-end trace propagation |
| Caching | Redis | Eligible response and metadata caching |
| Evaluation | DeepEval | Model and workflow quality evaluation |
| Primary application state | PostgreSQL | Authoritative business and configuration state |

## 19.1 LiteLLM's Role

LiteLLM is a candidate for the provider abstraction and model gateway layer.

It may provide:

- Unified model invocation.
- Multiple provider integrations.
- Model aliases.
- Routing configuration.
- Fallback support.
- Usage tracking.
- Provider-level controls.

However, LiteLLM should not automatically be treated as the owner of every AI engineering capability.

The responsibilities remain separate:

- LangGraph manages agent workflows.
- Langfuse provides LLM observability.
- DeepEval supports evaluation.
- Redis supports caching and shared operational state.
- PostgreSQL stores authoritative application state.
- Backend domain services enforce business rules and permissions.

The exact division between LiteLLM's built-in features and custom ActFlow routing logic must be established during implementation.

# 20. MVP Implementation Scope

## P0 — Required for MVP

- Centralized model invocation interface.
- Provider abstraction.
- Secure provider configuration.
- Explicit task-based routing.
- Primary model configuration per task category.
- Basic fallback support.
- Bounded retry policies.
- Normalized provider errors.
- Token and usage metadata tracking where available.
- Model invocation observability.
- Structured output validation outside the provider adapter.

## P1 — Important Improvements

- Multiple provider support.
- Model benchmarking.
- Cost attribution by workflow.
- Provider health monitoring.
- Versioned routing policies.
- Advanced timeout configuration.
- Context-capacity-aware selection.
- Streaming normalization.
- Model regression evaluation.

## P2 — Advanced Capabilities

- Quality-aware dynamic routing.
- Adaptive routing based on provider health.
- Advanced budget allocation.
- Automated model benchmarking.
- Intelligent cost and latency optimization.
- Per-workspace model policies, subject to product requirements.

# 21. Acceptance Criteria

The Model Routing system is considered MVP-ready when:

1. Agents invoke models through a centralized interface.
2. Provider-specific configuration is isolated from agent logic.
3. Routing is based on explicit task profiles.
4. Models are checked for required capabilities.
5. Provider errors are normalized.
6. Retries are bounded.
7. Fallback models meet the original task's minimum requirements.
8. Model usage metadata is recorded where available.
9. Routing decisions are observable.
10. Structured outputs are validated by the application.
11. Provider credentials remain protected.
12. Model configuration can be changed without rewriting every agent.
13. External business actions remain under backend authorization and approval controls.

# 22. Open Technical Decisions

| Decision | Current status |
|---|---|
| LiteLLM adoption | Proposed |
| Initial LLM providers | Open |
| Primary model per task | Benchmark required |
| Fallback model assignments | Open |
| Provider health-check strategy | Open |
| Dynamic routing in MVP | Not required |
| Model pricing configuration source | Open |
| Token budget per task | Open |
| Retry and timeout values | Benchmark required |
| Model configuration storage | Open |
| Streaming abstraction | Open |
| Cache policy and TTL | Open |
| Model upgrade approval process | Open |

# 23. Relationship With Other Documents

| Document | Relationship |
|---|---|
| `ARCHITECTURE.md` | Overall application architecture |
| `AGENT_DESIGN.md` | Agent responsibilities |
| `AGENT_WORKFLOWS.md` | Workflow execution |
| `MEMORY_ARCHITECTURE.md` | Memory retrieval and consolidation |
| `PROMPT_SPECIFICATIONS.md` | Prompt construction and versioning |
| `GUARDRAILS.md` | Authorization and safe execution |
| `EVALUATION.md` | Model and workflow quality measurement |
| `OBSERVABILITY.md` | Model invocation and system monitoring |
| `MODEL_ROUTING.md` | Provider abstraction and model selection |

# 24. Final Engineering Principle

ActFlow should not select models based only on popularity, benchmark rankings, or lowest cost.

A model is appropriate when it satisfies the requirements of the task, performs reliably against representative evaluations, and operates within acceptable latency and cost constraints.

The Model Gateway should make model selection replaceable, observable, and measurable.

**Agents should focus on what needs to be accomplished. The routing system should determine which model is appropriate to accomplish it.**