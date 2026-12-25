# Multi-Agent Workflow & Orchestration Specification
## Multi-Agent AI Content Personalization Engine

| Field | Value |
| --- | --- |
| Document Version | 1.0.0-draft |
| Orchestrator | LangGraph (`backend/app/workflows/`) |
| Canonical Schemas | `contracts/agent-schemas/` (Phase 2) |
| Status | Awaiting Human Approval (`DEC-02`, `DEC-08`, `DEC-09`) |

---

## 1. End-to-End Shared Pipeline

Both **Mode A (Topic-Based)** and **Mode B (Document-Based)** execute the same personalization, validation, delivery, and feedback pipeline.

```mermaid
flowchart TD
    IN["User Input (Topic or Uploaded Document ID)"]
    PREF["Agent 1: Preference Agent (Structured Output)"]
    BASE_A["Mode A: Baseline Content Generator"]
    BASE_B["Mode B: Load Extracted document_sections"]
    ADAPT["Agent 2: Adaptation Agent (Source-Grounded)"]
    VAL["Agent 3: Validation Checklist Agent (Deterministic + Optional Rubric)"]
    CHK{"Validation Passed?"}
    REV{"revision_count < 1?"}
    DEL["Agent 4: Delivery Agent (Deterministic Formatter)"]
    SAVE["Persist Version, Validation & Agent Runs"]
    WARN["Persist with Warnings / Fail Safely"]
    FBK["Learner Feedback Submission"]
    FBA["Agent 5: Feedback Agent"]
    REC["Store Recommendation (pending_review)"]
    CONF{"User Explicitly Accepts?"}
    PROF["Update learner_profiles"]

    IN --> PREF
    PREF -->|"Mode A"| BASE_A
    PREF -->|"Mode B"| BASE_B
    BASE_A --> ADAPT
    BASE_B --> ADAPT
    ADAPT --> VAL
    VAL --> CHK
    CHK -->|"Yes"| DEL
    CHK -->|"No"| REV
    REV -->|"Yes (increment revision_count)"| ADAPT
    REV -->|"No (max retries reached)"| WARN
    DEL --> SAVE
    WARN --> SAVE
    SAVE --> FBK
    FBK --> FBA
    FBA --> REC
    REC --> CONF
    CONF -->|"Accept"| PROF
    CONF -->|"Dismiss"| REC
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
  - `objective_coverage_score`, `source_consistency_score`, `difficulty_alignment_score` (`0.0`–`1.0`)
  - `checks[]`: `{ check_name, kind: "deterministic"|"ai_assisted", passed, severity: "info"|"warning"|"error", message }`
  - `unsupported_claims[]`: `{ section_index, excerpt, reason }`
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
| Max validation-driven revision retries | `1` | Stop retrying; persist best validated draft as `passed_with_warnings` or mark workflow `failed` |
| Max transient LLM API retries | `2` (exponential backoff, jitter) | Abort node cleanly; record `agent_runs.status = 'failed'` |
| Per-LLM-call timeout | `45 seconds` | Cancel call; record `timed_out` |
| Total workflow timeout | `120 seconds` | Transition `lessons.workflow_status = 'timed_out'` |
| Max input tokens per document personalization | `24,000 tokens` (chunk/reject oversized sections safely) | Reject or require section subset selection (`422`) |
| Max output tokens per Adaptation call | `4,000 tokens` (scaled by `content_length`) | Enforce in provider call config |
| Per-user daily generation quota | `20` lessons / 24h | Return `429 QUOTA_EXCEEDED` |
| Prompt exposure | Strict prohibition | Never log or return system prompts; API exposes only safe status/error codes |

---

## 4. Provider-Agnostic AI Adapter (`backend/app/ai/`)

- Define `LLMClient` protocol with `generate_structured(prompt_bundle, response_model, timeout_s, max_output_tokens) -> StructuredLLMResult`.
- `StructuredLLMResult` returns: `parsed_output`, `provider`, `model_id`, `input_tokens`, `output_tokens`, `latency_ms`, `estimated_cost_usd`.
- Implementations:
  - `MockLLMClient`: Deterministic offline client for unit/integration/E2E tests (zero external cost or flakiness).
  - Vendor adapter(s) added **only after `DEC-02` human approval** (e.g., Gemini, OpenAI, Anthropic).
- Pricing table stored in versioned config (not hardcoded secrets) for `estimated_cost_usd` tracking.

---

## 5. Known Limitations (Must Remain Visible in Product & Docs)
1. Automated validation (deterministic or LLM-assisted) **does not guarantee factual accuracy**.
2. Subtle hallucinations or paraphrasing drift can still occur in AI-generated or adapted text.
3. Prompt-injection defenses significantly reduce risk, but no probabilistic LLM can guarantee 100% immunity to novel adversarial phrasing; blast radius is minimized by withholding tools, secrets, and DB access from content agents.
4. Non-English personalization quality depends on the selected LLM (`DEC-08`) and requires targeted evaluation before claiming parity with English.
