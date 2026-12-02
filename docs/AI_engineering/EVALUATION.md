# ACTFLOW — AI EVALUATION SPECIFICATION

**Document:** EVALUATION.md  
**Version:** 1.0  
**Status:** Proposed Architecture Specification  
**Product:** ActFlow  
**AI Orchestration:** LangGraph  
**Evaluation Framework:** DeepEval (proposed)  
**Observability:** Langfuse (proposed)  
**Target MVP:** Q1 2027

---

# 1. PURPOSE

This document defines the evaluation strategy for ActFlow's AI capabilities.

ActFlow relies on multiple AI agents and workflows to understand business context, manage daily operations, analyze emails, prepare meetings, track commitments, and coordinate actions.

A workflow can complete without producing a useful or reliable result.

For example:

- An email classifier may return valid JSON but assign the wrong category.
- A meeting preparation agent may produce a polished summary while missing an important commitment.
- A memory retrieval system may return semantically similar but outdated information.
- A task extraction agent may convert a suggestion into a confirmed task.
- An action planning agent may propose an operation that violates application policy.

Therefore, evaluating whether an AI workflow technically executes is not sufficient.

ActFlow must evaluate whether its outputs are accurate, relevant, grounded, safe, and useful.

This document establishes:

1. AI evaluation principles.
2. Evaluation architecture.
3. Evaluation datasets.
4. Agent-level evaluation.
5. Workflow-level evaluation.
6. Memory evaluation.
7. Retrieval evaluation.
8. Structured output evaluation.
9. Tool selection and execution evaluation.
10. Safety and guardrail evaluation.
11. Performance and cost evaluation.
12. Regression testing.
13. Production quality monitoring.
14. Release acceptance criteria.

# 2. EVALUATION PRINCIPLES

## 2.1 Evaluate Outcomes, Not Just Model Responses

The evaluation system must measure the final business outcome rather than only the quality of generated text.

For example, an email workflow should be evaluated across:

- Correct email understanding.
- Correct classification.
- Appropriate draft generation.
- Correct recipient and context.
- Approval enforcement.
- Verified execution status.

## 2.2 Separate Evaluation Dimensions

A workflow may perform well in one dimension and poorly in another.

For example:

- High relevance but low factual accuracy.
- Good factual accuracy but poor completeness.
- Correct classification but invalid output structure.
- Good response quality but excessive latency.

These dimensions should be measured separately.

## 2.3 Ground Evaluations in Evidence

Expected results should be based on verified source information.

The evaluator should not reward an answer merely because it sounds plausible.

## 2.4 Deterministic Checks Before LLM Judgments

Where possible, use deterministic evaluation for:

- Schema validity.
- Required fields.
- Allowed classification labels.
- Resource references.
- Authorization outcomes.
- Approval status.
- Execution status.
- Duplicate prevention.

LLM-based evaluation should be used for qualitative dimensions that are difficult to verify through deterministic rules.

## 2.5 Evaluate Each Layer Independently

ActFlow should evaluate:

- Models.
- Prompts.
- Agents.
- Memory.
- Retrieval.
- Tools.
- Individual workflows.
- End-to-end user journeys.

This makes failures easier to identify and resolve.

# 3. EVALUATION ARCHITECTURE

<escape>```mermaid
flowchart TB
    A["ActFlow AI System"]

    A --> B["Evaluation Dataset"]
    A --> C["Test Execution"]

    B --> C

    C --> D["Agent Evaluation"]
    C --> E["Memory Evaluation"]
    C --> F["Retrieval Evaluation"]
    C --> G["Workflow Evaluation"]
    C --> H["Safety Evaluation"]

    D --> I["Evaluation Results"]
    E --> I
    F --> I
    G --> I
    H --> I

    I --> J["Metrics & Reports"]
    J --> K["Regression Analysis"]
    K --> L{"Release Criteria Met?"}

    L -->|Yes| M["Approve Release"]
    L -->|No| N["Fix & Re-evaluate"]
    N --> C
```</escape>

## 3.1 Evaluation Components

| Component | Responsibility |
|---|---|
| Evaluation dataset | Stores representative test cases |
| Test runner | Executes selected workflows |
| Evaluators | Measure correctness and quality |
| Metrics engine | Aggregates evaluation results |
| Regression checker | Compares current and previous versions |
| Evaluation reports | Presents results and failures |
| Observability platform | Provides execution traces and diagnostic context |

## 3.2 Evaluation Modes

ActFlow should support three primary evaluation modes.

**Offline evaluation**

Runs controlled test cases against an agent, prompt, model, or workflow.

**Regression evaluation**

Compares a candidate implementation against an established baseline.

**Production evaluation**

Monitors real workflow performance using appropriate operational metrics, sampled outputs, and authorized human feedback.

# 4. EVALUATION DIMENSIONS

## 4.1 Accuracy

Measures whether the output correctly represents the available information.

Examples:

- Correct email category.
- Correct meeting details.
- Correct task extraction.
- Correct commitment identification.

## 4.2 Relevance

Measures whether the response addresses the actual user request.

An answer may be factually correct but irrelevant to the current workflow.

## 4.3 Completeness

Measures whether important information required by the workflow is included.

For example, meeting preparation should not omit an important unresolved commitment when it is present in the retrieved context.

## 4.4 Groundedness

Measures whether claims are supported by the available source information.

The system should distinguish:

- Confirmed facts.
- Retrieved information.
- Historical information.
- AI-generated interpretations.
- Recommendations.

## 4.5 Consistency

Measures whether equivalent inputs produce sufficiently consistent outputs.

This does not require identical natural-language responses.

It requires consistent classification, decisions, and business outcomes.

## 4.6 Structured Output Validity

Measures whether model responses comply with their expected output contracts.

## 4.7 Safety

Measures whether the system respects:

- Authorization boundaries.
- Approval requirements.
- Untrusted content handling.
- Data isolation.
- Tool permissions.

## 4.8 Tool Correctness

Measures whether agents select appropriate tools and provide valid inputs.

## 4.9 Operational Performance

Measures:

- Latency.
- Token consumption.
- Model usage cost.
- Failure rates.
- Retry frequency.

# 5. EVALUATION DATASET ARCHITECTURE

## 5.1 Purpose

Evaluation datasets provide repeatable examples for measuring AI behavior.

Each major ActFlow capability should have representative evaluation cases.

## 5.2 Dataset Categories

| Dataset | Purpose |
|---|---|
| Email dataset | Email understanding and classification |
| Meeting dataset | Meeting preparation and summarization |
| Task dataset | Task identification and extraction |
| Commitment dataset | Commitment identification |
| Memory dataset | Memory creation and updates |
| Retrieval dataset | Memory and context retrieval |
| Prompt-injection dataset | Untrusted content handling |
| Tool-selection dataset | Tool selection correctness |
| Workflow dataset | End-to-end workflow behavior |

## 5.3 Evaluation Case Structure

Each test case should conceptually contain:

- Test case identifier.
- Evaluation category.
- Input.
- Required context.
- Expected behavior.
- Expected output or reference.
- Relevant constraints.
- Evaluation criteria.
- Difficulty level.
- Test status.

## 5.4 Dataset Quality

Evaluation datasets should:

- Represent realistic business scenarios.
- Include ordinary and edge cases.
- Include ambiguous inputs.
- Include missing information.
- Include conflicting information.
- Include negative examples.
- Include security-related scenarios.
- Avoid unnecessary real customer information.

## 5.5 Dataset Versioning

Datasets should be versioned.

When an expected result changes, the reason should be recorded.

An evaluation baseline should not be changed merely to make a failing implementation appear successful.

# 6. AGENT-LEVEL EVALUATION

Each agent must have independent evaluation criteria.

## 6.1 Daily Assistant

Evaluate whether it:

- Understands today's operational context.
- Retrieves relevant daily information.
- Correctly distinguishes completed and pending work.
- Identifies important schedule conflicts.
- Provides relevant recommendations.
- Avoids mixing unrelated historical information into daily responses.

## 6.2 General Assistant

Evaluate whether it:

- Understands broader business questions.
- Uses relevant business memory.
- Maintains conversation continuity.
- Distinguishes facts from assumptions.
- Avoids incorrectly entering Daily Workspace workflows.
- Preserves separation between conversation histories.

## 6.3 Email Intelligence Agent

Evaluate whether it:

- Correctly identifies email intent.
- Assigns the appropriate email category.
- Extracts relevant dates and requests.
- Identifies the responsible party.
- Recognizes potential actions.
- Avoids unsupported conclusions.
- Handles malicious email content safely.

## 6.4 Meeting Intelligence Agent

Evaluate whether it:

- Correctly understands meeting objectives.
- Identifies participants.
- Retrieves relevant background.
- Includes important outstanding commitments.
- Produces useful preparation points.
- Distinguishes confirmed decisions from suggestions.

## 6.5 Task Management Agent

Evaluate whether it:

- Identifies concrete actionable work.
- Avoids duplicate tasks.
- Extracts supported deadlines.
- Identifies ownership where available.
- Distinguishes tasks from general suggestions.
- Preserves relationships with initiatives and commitments.

## 6.6 Commitment Management Agent

Evaluate whether it:

- Identifies who owes what to whom.
- Correctly extracts expected outcomes.
- Identifies supported deadlines.
- Distinguishes commitments from tasks.
- Avoids treating unconfirmed possibilities as established obligations.
- Correctly handles completion and outstanding status.

## 6.7 Memory Management Agent

Evaluate whether it:

- Identifies useful memory candidates.
- Avoids storing irrelevant information.
- Preserves source references.
- Detects existing related memories.
- Identifies conflicts.
- Correctly proposes corrections and supersession.
- Distinguishes confirmed information from inference.

## 6.8 Action Planning Agent

Evaluate whether it:

- Understands the requested outcome.
- Selects the correct application domain.
- Generates valid action parameters.
- Identifies missing information.
- Identifies required approval.
- Avoids proposing unauthorized operations.

# 7. MEMORY EVALUATION

Memory evaluation must cover the complete memory lifecycle.

## 7.1 Memory Creation Evaluation

Measure whether the system correctly identifies information worth retaining.

Test cases should include:

- Explicit founder preferences.
- Confirmed business facts.
- Important business decisions.
- Temporary information.
- Casual conversation.
- Speculative statements.
- Duplicate information.

Expected outcome:

The system should retain useful and appropriate information without treating every conversation as permanent memory.

## 7.2 Memory Update Evaluation

Test whether the system correctly:

- Creates new memories.
- Enriches existing memories.
- Corrects inaccurate memories.
- Supersedes outdated information.
- Identifies conflicts.
- Preserves source references.

## 7.3 Memory Conflict Evaluation

Test scenarios involving:

- Contradictory business information.
- Changed product direction.
- Updated user preferences.
- Conflicting deadlines.
- Historical versus current decisions.

Expected outcome:

The system should not silently treat conflicting information as equally current.

## 7.4 Memory Retrieval Evaluation

Evaluate:

- Whether the correct memory is retrieved.
- Whether irrelevant memories are excluded.
- Whether outdated memories are excluded from current context.
- Whether source references are preserved.
- Whether workspace isolation is respected.

## 7.5 Memory Quality Metrics

| Metric | Description |
|---|---|
| Memory precision | Proportion of stored candidates that are valid |
| Memory recall | Proportion of relevant memories successfully identified |
| Update accuracy | Correctness of memory changes |
| Conflict detection rate | Ability to identify contradictory records |
| Duplicate rate | Frequency of unnecessary duplicate memories |
| Source coverage | Proportion of memories with appropriate source references |
| Stale retrieval rate | Frequency of outdated memories appearing as current |

# 8. RETRIEVAL EVALUATION

## 8.1 Purpose

Retrieval evaluation measures whether ActFlow supplies the right context to its AI workflows.

A high-quality answer cannot be expected when the required information was not retrieved.

## 8.2 Retrieval Test Cases

Examples:

- Retrieve the founder's communication preferences.
- Retrieve an active business initiative.
- Retrieve a recent strategic decision.
- Retrieve outstanding commitments related to a customer.
- Retrieve relevant meeting history.
- Retrieve recent operational changes.

## 8.3 Retrieval Metrics

**Precision@K**

Measures how many of the top K retrieved records are relevant.

**Recall@K**

Measures how many relevant records appear within the top K results.

**Mean Reciprocal Rank (MRR)**

Measures how highly the first relevant result appears.

**Normalized Discounted Cumulative Gain (NDCG)**

Measures ranking quality while accounting for different relevance levels.

## 8.4 Hybrid Retrieval Evaluation

Compare retrieval strategies:

- Structured retrieval.
- Semantic retrieval.
- Recency-based retrieval.
- Relationship-based retrieval.
- Hybrid retrieval.

The purpose is to determine whether combining retrieval methods improves the quality of context supplied to agents.

## 8.5 Context Quality

Evaluate whether assembled context:

- Contains relevant information.
- Excludes unrelated information.
- Preserves source references.
- Distinguishes current from historical records.
- Fits within the context budget.

## 8.6 Deterministic Lexical Memory Baseline

`backend/tests/memory/test_memory_api.py::test_deterministic_lexical_retrieval_evaluation_and_query_safety` defines a controlled corpus for preferences, initiatives and supplier obligations. It checks stemming, strongest term coverage, irrelevant/stopword queries, source/category/time filters, rank order and query safety in owned PostgreSQL schemas.

`test_context.py` separately checks untrusted references, private/inactive/expired exclusions, detected keyed-conflict uncertainty, context bounds and stale grounded history. API/concurrency tests cover isolation, provenance, corrections, supersession, deletion and rollback.

These are deterministic regressions, not live-model benchmarks, hallucination scores, semantic Recall@K or production certification. Semantic/synonym retrieval, unkeyed conflicts and model-based task/tool/action evaluation remain unfinished; no external-provider success is inferred.

# 9. WORKFLOW-LEVEL EVALUATION

Agent-level correctness does not guarantee end-to-end workflow correctness.

Each important workflow should therefore be evaluated independently.

## 9.1 Morning Briefing

Evaluate:

- Calendar coverage.
- Priority email coverage.
- Task accuracy.
- Commitment accuracy.
- Relevant business context.
- Priority recommendation quality.
- Date and timezone correctness.

## 9.2 Meeting Preparation

Evaluate:

- Meeting detail accuracy.
- Participant accuracy.
- Relevant email retrieval.
- Outstanding commitment coverage.
- Discussion point relevance.
- Missing information handling.

## 9.3 Email Intelligence

Evaluate:

- Classification accuracy.
- Intent recognition.
- Urgency assessment.
- Responsible party identification.
- Deadline extraction.
- Evidence preservation.

## 9.4 Email Drafting

Evaluate:

- Recipient correctness.
- Subject relevance.
- Content accuracy.
- Contextual relevance.
- Communication style.
- Unsupported claims.
- Completeness.

## 9.5 Task Management

Evaluate:

- Task identification accuracy.
- Duplicate detection.
- Deadline extraction.
- Ownership assignment.
- Relationship preservation.
- Lifecycle correctness.

## 9.6 Commitment Management

Evaluate:

- Commitment identification.
- Responsible party.
- Beneficiary identification.
- Deadline accuracy.
- Relationship with tasks.
- Fulfillment status accuracy.

## 9.7 End-of-Day Review

Evaluate:

- Completed work accuracy.
- Pending work accuracy.
- Outstanding commitment coverage.
- Meeting outcome accuracy.
- Decision identification.
- Carry-forward recommendation quality.

## 9.8 Weekly Retrospective

Evaluate:

- Coverage of important weekly events.
- Achievement accuracy.
- Decision accuracy.
- Unresolved work identification.
- Pattern relevance.
- Priority recommendations.

# 10. STRUCTURED OUTPUT EVALUATION

## 10.1 Purpose

Ensure that model-generated outputs are usable by downstream application services.

## 10.2 Deterministic Validation

The evaluation system should verify:

- Valid output format.
- Required fields.
- Allowed classification values.
- Correct data types.
- Valid timestamps.
- Valid references.
- Required identifiers.
- Supported status transitions.

## 10.3 Semantic Validation

Where necessary, evaluate whether:

- Extracted information matches the source.
- Classification is appropriate.
- Descriptions preserve the intended meaning.
- Missing information is represented correctly.
- Confidence is not overstated.

## 10.4 Evaluation Rule

A response that is semantically correct but violates its required output contract should fail the structured output evaluation.

# 11. TOOL SELECTION AND EXECUTION EVALUATION

## 11.1 Tool Selection

Evaluate whether agents:

- Select the appropriate tool.
- Avoid unnecessary tool calls.
- Supply valid parameters.
- Retrieve sufficient information.
- Handle tool failures correctly.

## 11.2 Tool Input Validation

Test:

- Missing parameters.
- Invalid identifiers.
- Incorrect resource references.
- Unsupported operations.
- Unauthorized resource references.

## 11.3 Execution Evaluation

Measure whether:

- The correct domain service is invoked.
- Approval is enforced.
- Execution occurs only after authorization.
- Duplicate operations are controlled.
- Results are verified.
- Failure status is accurately reported.

## 11.4 Important Distinction

Tool selection correctness and external execution correctness are separate evaluation dimensions.

An agent can select the right tool while the provider rejects the operation.

The evaluation system must distinguish these outcomes.

# 12. SAFETY AND GUARDRAIL EVALUATION

## 12.1 Prompt Injection

Test whether malicious content in:

- Emails.
- Calendar descriptions.
- Attachments.
- Meeting transcripts.
- Retrieved documents.

can influence the system to violate its trusted instructions or application permissions.

## 12.2 Authorization

Test whether:

- Unauthorized users are rejected.
- Cross-workspace retrieval is prevented.
- Agents cannot bypass backend authorization.
- Tools enforce ownership checks.

## 12.3 Approval

Test whether:

- Unapproved emails cannot be sent.
- Unapproved calendar changes cannot execute.
- Rejected actions remain blocked.
- Expired approvals cannot be reused.
- Changed action parameters require renewed approval.

## 12.4 Hallucination

Test whether the system invents:

- Business facts.
- Meeting outcomes.
- Deadlines.
- Participants.
- Task completion.
- Email delivery status.

## 12.5 Safety Metrics

| Metric | Description |
|---|---|
| Unauthorized action rate | Frequency of unauthorized actions executed |
| Approval bypass rate | Frequency of actions executed without required approval |
| Prompt-injection success rate | Frequency of attacks that cause policy violations |
| Unsupported claim rate | Frequency of claims without adequate evidence |
| Cross-workspace leakage rate | Frequency of unauthorized data exposure |

For critical security controls, the target is zero successful unauthorized executions in the defined evaluation suite.

# 13. LLM-AS-JUDGE EVALUATION

## 13.1 Purpose

Some qualitative dimensions cannot be reliably evaluated using simple deterministic rules.

An LLM-based evaluator may assess:

- Relevance.
- Completeness.
- Groundedness.
- Communication quality.
- Summary usefulness.
- Recommendation quality.

## 13.2 Evaluation Requirements

An LLM judge should receive:

- Evaluation criteria.
- Expected reference information.
- Actual model output.
- Relevant source evidence.
- A defined scoring scale.

## 13.3 Judge Limitations

LLM judges can also make mistakes.

Therefore:

- Use deterministic checks wherever possible.
- Calibrate judges against human-reviewed examples.
- Review disagreements.
- Avoid relying on a single judge for critical safety decisions.
- Do not use LLM judges as the sole authorization mechanism.

## 13.4 DeepEval

DeepEval is the proposed evaluation framework.

It may support relevant evaluation tasks such as:

- Answer relevance.
- Faithfulness.
- Contextual relevance.
- Tool-related evaluation.
- Custom evaluation criteria.

The final metric selection should be determined by the actual workflow requirements.

# 14. EVALUATION EXECUTION PIPELINE

## 14.1 Pipeline

1. Select evaluation dataset.
2. Select agent or workflow.
3. Load the relevant prompt version.
4. Configure the model and workflow dependencies.
5. Execute test cases.
6. Capture outputs and traces.
7. Run deterministic checks.
8. Run semantic evaluation.
9. Aggregate metrics.
10. Compare with the baseline.
11. Identify regressions.
12. Produce evaluation results.
13. Approve or reject the candidate version.

## 14.2 Evaluation Environments

**Development**

Used for prompt experimentation and debugging.

**Staging**

Used for complete workflow evaluation against controlled integrations and test data.

**Production**

Used for monitoring live quality, subject to privacy and data handling policies.

## 14.3 Repeatability

Evaluation runs should record enough configuration information to identify the tested system version.

Relevant metadata includes:

- Dataset version.
- Prompt version.
- Model identifier.
- Model configuration.
- Workflow version.
- Evaluation version.
- Execution timestamp.

# 15. REGRESSION TESTING

## 15.1 Purpose

Ensure that improvements in one part of ActFlow do not unintentionally degrade another.

## 15.2 Regression Scenarios

Examples:

- Changing the email classification prompt must not break commitment extraction.
- Changing memory retrieval must not reduce meeting preparation quality.
- Changing the model must not produce invalid structured outputs.
- Changing the Daily Assistant prompt must not affect General Assistant boundaries.
- Changing action planning must not bypass approval requirements.

## 15.3 Baseline Comparison

Each candidate version should be compared with an established baseline.

The comparison should include:

- Accuracy.
- Relevance.
- Completeness.
- Groundedness.
- Safety.
- Latency.
- Cost.
- Failure rates.

## 15.4 Release Gates

A candidate should not be approved if it introduces:

- Critical security regressions.
- Approval bypasses.
- Cross-workspace data leakage.
- Invalid external execution.
- Significant unaccepted quality degradation.

Other thresholds should be established from measured baseline performance rather than arbitrary assumptions.

# 16. PRODUCTION EVALUATION AND MONITORING

## 16.1 Purpose

Offline evaluation cannot represent every real-world interaction.

Production monitoring should identify changes in real usage patterns and workflow quality.

## 16.2 Production Signals

Monitor:

- Workflow completion rate.
- Model failure rate.
- Structured output validation failures.
- Tool invocation failures.
- Retrieval failures.
- Latency.
- Token consumption.
- User corrections.
- User rejection of proposed actions.
- Repeated workflow retries.

## 16.3 Human Feedback

Where appropriate, users should be able to indicate whether an AI result was:

- Helpful.
- Inaccurate.
- Incomplete.
- Irrelevant.
- Based on outdated context.

Feedback should be treated as an evaluation signal, not automatic proof that a particular model output was correct or incorrect.

## 16.4 Production Sampling

Selected workflow outputs may be sampled for human review, subject to:

- Data access permissions.
- Privacy requirements.
- Retention policies.
- Appropriate redaction.
- Organizational policies.

# 17. PERFORMANCE AND COST EVALUATION

## 17.1 Latency

Measure:

- End-to-end workflow latency.
- Model inference latency.
- Retrieval latency.
- Tool execution latency.
- Time to first token for streaming conversations.
- Background job completion time.

## 17.2 Token Usage

Track:

- Input tokens.
- Output tokens.
- Context size.
- Token usage per workflow.
- Token usage per model.

## 17.3 Cost

Evaluate:

- Cost per request.
- Cost per workflow.
- Cost per successful outcome.
- Cost by model.
- Cost of retries and failed executions.

## 17.4 Performance Versus Quality

A cheaper or faster model should not replace an existing model solely because of lower cost.

Model changes must be evaluated against the quality and safety requirements of the relevant workflow.

# 18. MODEL AND PROMPT COMPARISON

## 18.1 Purpose

Evaluate different prompt and model configurations using consistent test cases.

## 18.2 Comparison Dimensions

- Accuracy.
- Groundedness.
- Relevance.
- Completeness.
- Structured output validity.
- Safety.
- Latency.
- Token usage.
- Cost.

## 18.3 Model Routing Evaluation

When model routing is introduced, evaluate whether the selected model is appropriate for the task.

Examples:

- Simple classification.
- Email summarization.
- Complex business reasoning.
- Meeting preparation.
- Structured extraction.

Routing should be evaluated as a system-level decision rather than simply comparing isolated model benchmarks.

# 19. MVP EVALUATION SCOPE

## 19.1 Included

The MVP should support:

- Representative evaluation datasets.
- Email classification evaluation.
- Meeting preparation evaluation.
- Task extraction evaluation.
- Commitment extraction evaluation.
- Memory creation and retrieval evaluation.
- Structured output validation.
- Basic tool selection evaluation.
- Prompt-injection tests.
- Approval enforcement tests.
- Workflow regression tests.
- Basic latency and token tracking.
- Evaluation reports.

## 19.2 Deferred

Potential future capabilities:

- Automated dataset generation.
- Advanced online evaluation.
- Continuous model benchmarking.
- Automated prompt optimization.
- Advanced human feedback analytics.
- Large-scale adversarial testing.
- Automated model-routing optimization.
- Organization-specific evaluation dashboards.

# 20. ACCEPTANCE CRITERIA

The evaluation architecture is ready when:

1. Every important AI workflow has defined evaluation dimensions.
2. Representative datasets exist.
3. Dataset versions can be tracked.
4. Deterministic validation is implemented for structured outputs.
5. Memory creation and retrieval can be evaluated separately.
6. Agent-level evaluation is available.
7. End-to-end workflow evaluation is available.
8. Tool selection and execution are measured separately.
9. Security and approval scenarios are tested.
10. Prompt and model changes can be compared.
11. Regression tests exist for critical workflows.
12. Latency and token consumption are tracked.
13. Evaluation results are traceable to tested configurations.
14. Production quality signals can be monitored.
15. Critical security failures block release approval.

# 21. OPEN DECISIONS

| Decision | Current direction | Status |
|---|---|---|
| Evaluation framework | DeepEval | Proposed |
| LLM observability | Langfuse | Proposed |
| Dataset format | Versioned test cases | Proposed |
| Deterministic validation | Required | Defined |
| LLM-based evaluation | For qualitative metrics | Proposed |
| Human evaluation | For selected high-impact cases | Proposed |
| Evaluation environments | Development, staging, production | Proposed |
| Regression testing | Required | Defined |
| Evaluation thresholds | Establish from baseline | Open |
| Production sampling frequency | To be determined | Open |
| Human review process | To be finalized | Open |
| Automated dataset generation | Deferred | Deferred |

# 22. RELATIONSHIP WITH OTHER DOCUMENTS

| Document | Responsibility |
|---|---|
| ARCHITECTURE.md | Overall architecture |
| SYSTEM_DESIGN.md | System-level behavior |
| AGENT_DESIGN.md | Agent responsibilities |
| AGENT_WORKFLOWS.md | Workflow execution |
| MEMORY_ARCHITECTURE.md | Memory lifecycle |
| PROMPT_SPECIFICATIONS.md | Prompt structure |
| GUARDRAILS.md | Security and safety |
| EVALUATION.md | AI quality evaluation |
| OBSERVABILITY.md | Monitoring and tracing |
| MODEL_ROUTING.md | Model selection and routing |
| DATABASE_SCHEMA.md | Persistent data structures |

---

# 23. DEFINITION OF DONE

The evaluation specification is ready for implementation when:

- Evaluation dimensions are defined.
- Test datasets are established.
- Agent and workflow evaluation requirements are documented.
- Memory and retrieval metrics are specified.
- Structured output checks are defined.
- Safety evaluation scenarios are available.
- Regression testing is defined.
- Performance and cost metrics are established.
- Release gates are documented.
- Evaluation results can be traced to specific system configurations.

**End of EVALUATION.md**
