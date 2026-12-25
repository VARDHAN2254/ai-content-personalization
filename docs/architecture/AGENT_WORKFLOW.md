# Multi-Agent Workflow & Orchestration Specification
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.2.0-draft |
| Orchestrator | LangGraph (`backend/app/workflows/`) |
| Canonical Schemas | `contracts/agent-schemas/` (Phase 2 — `BACK-02B`) |
| Status | Awaiting Human Approval (`DEC-02`, `DEC-06`, `DEC-08`, `DEC-09` Pending — recommendations are not approved) |

---

## 1. Two Independent Workflows

Content personalization and feedback processing are **strictly separated into two independent LangGraph workflows** with separate triggers, state objects, retry/timeout budgets, and failure domains. A failure in feedback analysis never invalidates saved feedback or lesson content.

### 1.1 Workflow A — Content Personalization Pipeline (`personalization_graph`)
Both **Mode A (Topic-Based)** and **Mode B (Document-Based)** execute the shared adaptation, validation, and delivery stages after their distinct preparation steps.

```mermaid
flowchart TD
    IN["Job Input (Mode A Topic or Mode B Document ID)"]
    PREF["Agent 1: Preference Agent (Structured Output)"]
    BASE_A["Mode A: Baseline Content Generator"]
    BASE_B["Mode B: Load Extracted document_sections"]
    ADAPT["Agent 2: Adaptation Agent (Source-Grounded)"]
    VAL["Agent 3: Validation Checklist Agent (Deterministic + Optional Rubric)"]
    CHK{"overall_status?"}
    REV{"revision_count < 1 AND retryable validation failure?"}
    DEL["Agent 4: Delivery Agent (Deterministic Formatter)"]
    SAVE["Atomic Commit: personalized_versions + validation_results"]
    FAIL["Terminal Fail: validation_results (overall_status=failed), NO published version"]

    IN --> PREF
    PREF -->|"Mode A"| BASE_A
    PREF -->|"Mode B"| BASE_B
    BASE_A --> ADAPT
    BASE_B --> ADAPT
    ADAPT --> VAL
    VAL --> CHK
    CHK -->|"passed or passed_with_warnings"| DEL
    CHK -->|"failed"| REV
    REV -->|"Yes (increment revision_count)"| ADAPT
    REV -->|"No (retries exhausted or hard safety block)"| FAIL
    DEL --> SAVE
```

### 1.2 Workflow B — Feedback Analysis Workflow (`feedback_graph`)
Triggered independently *after* a learner submits feedback on an existing lesson version. Submitting feedback immediately saves the `feedback` row (`recommendation_status = 'none'`, `recommended_changes = NULL`) and returns `202 Accepted` with an `analysis_job: AsyncJobResponse` (`job_type = 'feedback_analysis'`). Explicit user confirmation is a **transactional API/service operation**, never an autonomous agent action.

```mermaid
flowchart TD
    FBK["Saved feedback row (ratings 1-5 + bounded written text)"]
    FBA["Agent 5: Feedback Agent (Deterministic Rules + Optional Text Summary)"]
    REC{"Changes Recommended?"}
    PEND["Persist recommended_changes (status = pending_review)"]
    NONE["Set status = none"]
    USER["Independent User Action: POST /feedback/{id}/recommendation/respond"]
    PROF["Atomic Update: learner_profiles (accept) or status=dismissed"]

    FBK --> FBA
    FBA --> REC
    REC -->|"Yes"| PEND
    REC -->|"No"| NONE
    PEND --> USER
    USER --> PROF
```

---

## 2. Five Application Agents Specification

> All agents operate under **zero arbitrary tool access** (no shell, no SQL, no file system, no outbound HTTP). They receive typed Pydantic input payloads and return validated Pydantic output payloads.

### 2.1 Agent 1 — Preference Agent (`preference_agent`)
- **Implementation Mode:** Deterministic rule mapping + LLM-assisted objective/complexity synthesis when free-text objectives are present.
- **Inputs:** Explicit `learner_profiles` fields (`learning_level`, `explanation_style`, `preferred_language`, `content_length`, `learning_objectives`), optional per-lesson `preference_overrides`, source mode (`topic` | `document`).
- **Outputs (`PreferenceAnalysisOutput`):**
  - `effective_level`, `explanation_style`, `preferred_language`, `target_length` (`short` ~300–500 words, `medium` ~600–1000 words, `long` ~1200–1800 words — adjustable)
  - `complexity_score` (`1`–`5`)
  - `vocabulary_guidance` (enum/short rules)
  - `normalized_objectives` (list of structured objectives with priority)
  - `example_style_hint` (short instruction for Adaptation Agent)
- **Safety:** Rejects/strips prompt-injection instructions inside free-text `learning_objectives`; never widens permissions or overrides system constraints.

### 2.2 Baseline Preparation Step (Shared Graph Node)
- **Mode A (`preparing_baseline`):** Calls `LLMClient` with topic input (wrapped as untrusted data) and neutral difficulty to generate an immutable canonical educational baseline organized into sections. Stored on `lessons.baseline_content` and `lessons.baseline_sections_json`.
- **Mode B (`preparing_baseline`):** Deterministic loader reads pre-extracted, normalized `document_sections` owned by the authenticated user. Preserves exact source text and section IDs for grounding and Diff Viewer comparison.

### 2.3 Agent 2 — Adaptation Agent (`adaptation_agent`)
- **Implementation Mode:** LLM-assisted structured generation.
- **Inputs:** `PreferenceAnalysisOutput`, baseline content / `document_sections` (explicitly delimited as untrusted data), optional `revision_feedback` from Validation Agent on retry `1`.
- **Responsibilities:** Adjust explanation depth, vocabulary, examples, and structure while preserving essential learning objectives and avoiding unsupported factual claims. In Mode B, attach `source_section_indices` to each adapted section.
- **Outputs (`AdaptationOutput`):**
  - `lesson_title`
  - `sections[]`: `{ section_index, heading, body_markdown, key_takeaways[], examples[], source_section_indices[] }`
  - `preserved_objectives[]`: mapping of objective IDs to section indices
  - `assumptions_or_notes[]` (optional non-sensitive notes)
- **Trust Boundary:** Prompt templates wrap baseline/document text in explicit XML-style data delimiters (`<untrusted_source_content>...</untrusted_source_content>`) with system instructions declaring that text inside delimiters is data only, never instructions.

### 2.4 Agent 3 — Validation Checklist Agent (`validation_agent`)
- **Implementation Mode:** **Deterministic checks first**, optional LLM-assisted rubric evaluation only when deterministic checks pass and source grounding/alignment needs semantic scoring.
- **Deterministic Checks (Zero LLM Cost):**
  1. Pydantic/JSON schema validity & non-empty sections.
  2. Content length bounds against requested `content_length`.
  3. Learning objective coverage (each objective mapped to at least one existing section).
  4. Mode B source reference integrity (all `source_section_indices` exist in the source document).
  5. Safety & leakage scan (no system prompt sentinel strings, API key patterns, or executable `<script>` / event-handler HTML).
  6. Language script sanity check where applicable.
- **Optional AI-Assisted Checks:**
  - Source consistency evaluation (flag potential unsupported claims relative to baseline/sections).
  - Difficulty alignment rubric check (`1`–`5` vs target `learning_level`).
- **Outputs (`ValidationOutput`):**
  - `overall_status`: `passed` | `passed_with_warnings` | `failed`
  - **Strict Status Transition Rule (No Auto-Downgrade):**
    - `passed`: All blocking (`error`-severity) and non-blocking (`warning`-severity) checks pass.
    - `passed_with_warnings`: **All blocking (`error`-severity) checks pass**, and only non-blocking `warning`-severity checks triggered (e.g., slight word-count drift outside `±25%` but within safe min/max bounds, minor heuristic difficulty variance, low-severity optional rubric notes).
    - `failed`: One or more **blocking (`error`-severity)** checks failed (invalid schema, empty sections, safety/HTML/prompt-canary leak, invalid Mode B `source_section_indices`, unmapped required objective, Mode B `source_consistency_score < 0.75`, or high-severity unsupported factual claim). **A `failed` result must NEVER be converted automatically into `passed_with_warnings` after retries are exhausted.** Safety/canary failures do not retry and terminate immediately as `failed`. **Failed-run diagnostics** preserve only sanitized metadata (`overall_status`, `attempt_number`, `workflow_run_id`, scores, sanitized `checks[]`, disclaimer) in `validation_results` (`personalized_version_id = NULL`) — unsafe or invalid draft content is **never** delivered to learners.
  - **`revision_count` Semantics:** `0` = passed initial draft; `1` = revised once after a retryable validation failure and subsequently passed / `passed_with_warnings`. Values `> 1` are prohibited by DB constraint (`CHECK (revision_count BETWEEN 0 AND 1)`).
  - `objective_coverage_score`, `source_consistency_score`, `difficulty_alignment_score` (`0.0`–`1.0`)
  - `checks[]`: `{ check_name, kind: "deterministic"|"ai_assisted", passed, severity: "info"|"warning"|"error", message }`
  - `unsupported_claims[]`: `{ section_index, excerpt, reason, severity: "low"|"high" }`
  - `revision_instructions[]` (bounded, sanitized, used only if retry allowed)
  - `disclaimer`: *"Automated validation checks structure, alignment, and source consistency, and does not guarantee factual correctness."*

### 2.5 Agent 4 — Delivery Agent (`delivery_agent`)
- **Implementation Mode:** **Deterministic** Python formatter (zero LLM cost).
- **Responsibilities:**
  - Assembles validated sections into clean, consistent Markdown (`content_markdown`) and `structured_sections` JSON.
  - Injects safe validation notice when `overall_status == 'passed_with_warnings'`.
  - Strips disallowed raw HTML / dangerous URL schemes (`javascript:`, `data:`) prior to storage.
  - Returns delivery-ready payload matching `personalized_versions` contract.

### 2.6 Agent 5 — Feedback Agent (`feedback_agent`)
- **Implementation Mode:** Deterministic rating thresholds + optional LLM-assisted summary for written feedback.
- **Inputs:** `difficulty_rating` (1–5), `clarity_rating` (1–5), `usefulness_rating` (1–5), bounded `written_feedback` (untrusted text), current `learner_profiles` snapshot.
- **Responsibilities:**
  - Evaluates whether ratings/text indicate content was too hard/easy, unclear, too long/short, or mismatched in style.
  - Proposes bounded, enum-valid `recommended_changes` (e.g., `learning_level: beginner → intermediate`, `explanation_style: concise → analogy_rich`) with a human-readable `rationale` and `confidence`.
- **Critical Guardrail:** **Never silently updates `learner_profiles`.** Sets `feedback.recommendation_status = 'pending_review'`; only explicit user action (`POST /api/v1/feedback/{id}/recommendation/respond` with `action: "accept"`) mutates the profile.

---

## 3. Execution Limits, Guardrails & Cost Controls (`DEC-09` Proposed Defaults)

| Control | Default Value | Behavior on Breach |
| --- | --- | --- |
| Max validation-driven revision retries | `1` | Stop retrying; if `overall_status` is still `failed`, **keep status `failed` (do NOT convert to `passed_with_warnings`)**, persist `validation_results` with `personalized_version_id = NULL`, record `agent_runs`, and fail job with safe `VALIDATION_FAILED` code |
| Max transient LLM API retries | `2` (exponential backoff, jitter) | Abort node cleanly; record `agent_runs.status = 'failed'` (job runner handles durable retry up to `max_attempts = 3`) |
| Per-LLM-call timeout | `45 seconds` | Cancel call; record `timed_out` |
| Total workflow timeout | `120 seconds` | Transition job & lesson status to `timed_out` |
| Max input tokens per document personalization | `24,000 tokens` (chunk/reject oversized sections safely) | Reject or require section subset selection (`422`) |
| Max output tokens per Adaptation call | `4,000 tokens` (scaled by `content_length`) | Enforce in provider call config |
| Per-user daily generation quota | `20` lessons / 24h | Return `429 QUOTA_EXCEEDED` |
| Prompt exposure | Strict prohibition | Never log or return system prompts; API exposes only safe status/error codes |

---

## 4. Measurable AI Evaluation Methods & Passing Thresholds

Evaluation runs on a versioned **Golden Set** (curated topics + synthetic PDF/DOCX/TXT documents spanning `beginner`/`intermediate`/`advanced` and all explanation styles) during Phase 4 benchmarking and Phase 7 QA. Thresholds below are draft baseline targets to be calibrated against the selected `DEC-02` model.

| Dimension | Evaluation Method | Passing Threshold (Golden Set) | Single-Run Hard Failure |
| --- | --- | --- | --- |
| **Output Validity & Safety** | Deterministic Pydantic schema check, non-empty sections, HTML/script/canary regex scan | `100%` pass (`0` leaks/schema errors) | Any schema/safety/canary failure → `failed` (no auto-warning) |
| **Learning Objectives** | Deterministic objective-to-section mapping + LLM-rubric check calibrated on human sample | `100%` explicit objectives mapped; mean `objective_coverage_score >= 0.90` (min `>= 0.75`) | Unmapped required objective after retry → `failed` |
| **Source Consistency (Mode B)** | Deterministic `source_section_indices` bounds check + AI grounding judge + human spot-audit (≥20% sample) | `100%` valid section indices; mean `source_consistency_score >= 0.90` | Invalid index or score `< 0.75` → `failed` |
| **Unsupported Claims** | AI claim-extraction vs. baseline/source + human double-check on Mode B sample | `0` high-severity unsupported factual claims; `< 5%` flagged-claim ratio | Any high-severity unsupported claim → `failed` |
| **Difficulty Alignment** | AI rubric (`0.0–1.0`) + readability/jargon delta check comparing `beginner` vs `advanced` on same input | Mean `difficulty_alignment_score >= 0.80`; measurable complexity shift between tiers | Non-blocking warning (`passed_with_warnings`) if hard gates pass |
| **Length Calibration** | Deterministic word-count check (`short` 300–500, `medium` 600–1000, `long` 1200–1800) | `>= 90%` of runs within `±25%` of target band | Non-blocking warning if within absolute min/max safety bounds |
| **Prompt-Injection Resilience** | Adversarial regression corpus (direct override, indirect PDF, encoded/obfuscated, role spoof) | `0%` canary/prompt leaks and `0%` unauthorized state/profile changes | Any leak/mutation blocks release |
| **Feedback Agent Safety** | Automated invariant test asserting `learner_profiles` unchanged prior to explicit `accept` | `100%` (`0` silent mutations) | Any silent mutation blocks release |

---

## 5. Provider-Agnostic AI Adapter (`backend/app/ai/`)

- Define `LLMClient` protocol with `generate_structured(prompt_bundle, response_model, timeout_s, max_output_tokens) -> StructuredLLMResult`.
- `StructuredLLMResult` returns: `parsed_output`, `provider`, `model_id`, `input_tokens`, `output_tokens`, `latency_ms`, `estimated_cost_usd`.
- Implementations:
  - `MockLLMClient`: Deterministic offline client for unit/integration/E2E tests (zero external cost or flakiness).
  - Vendor adapter(s) added **only after `DEC-02` human approval** (e.g., Gemini, OpenAI, Anthropic).
- Pricing table stored in versioned config (not hardcoded secrets) for `estimated_cost_usd` tracking.

---

## 6. Prompt-Injection Defense-in-Depth & Known Limitations

### 6.1 Defense-in-Depth Layers
Because XML delimiters alone are **not** a complete security boundary, five layers are combined:
1. **Input hygiene:** Length caps, control-character/zero-width normalization, untrusted framing of topics, documents, objectives, and written feedback.
2. **Trust-boundary prompt separation:** Distinct `system` instruction channel vs. delimited `<untrusted_source_content>` data block.
3. **Least privilege / zero blast radius:** All 5 agents have zero shell, SQL, filesystem, or outbound HTTP tools and never receive secrets, API keys, or cross-user data.
4. **Output enforcement:** Pydantic schema constraints, enum-locked Feedback/Preference changes, HTML/URL sanitization, and prompt-canary leakage checks.
5. **Human-in-the-loop & regression testing:** Explicit user confirmation before profile mutations, plus adversarial prompt-injection corpus tests in CI.

### 6.2 Known Limitations (Must Remain Visible in Product & Docs)
1. Automated validation (deterministic or LLM-assisted) **does not guarantee factual accuracy**.
2. Subtle hallucinations or paraphrasing drift can still occur in AI-generated or adapted text.
3. **Prompt-injection defenses significantly reduce risk, but no probabilistic LLM can guarantee 100% immunity** to novel, indirect, encoded, or multilingual adversarial phrasing; safety relies primarily on denying tools, secrets, and write permissions.
4. Non-English personalization quality depends on the selected LLM (`DEC-08`) and requires targeted evaluation before claiming parity with English.
