# TEAM_INTERFACES.md — contracts all four members must agree on

**Status:** v0.1 **draft for team approval** (handoff package v0.2, 7 Nov 2026). `schema_version: "0.1"`. Member A owns the data-side contracts (§4–§7, §14).
**Why this file exists:** four people write four parts of one program. Each part receives data in an agreed shape and returns data in an agreed shape. If the shapes drift, integration fails. Nothing below is code yet; it is the agreement the code must follow.

**How the schemas are enforced:** one Python file, `src/echo_iov/schemas.py`, will contain Pydantic models (Pydantic = a library that checks data has the right fields and types and raises an error if not). The JSON examples below are the reference. The Python file is created in milestone M1 by the schema owner (Member D, integrator) after the team approves this file.

**Change rule (section 15):** nobody edits a schema alone.

---

## 1. Naming rules
- Machine labels are **exact** lowercase strings from the enums in §2. No synonyms ("malicious" alone is wrong; use `malicious_consistent`).
- All IDs are strings. All timestamps are ISO 8601 UTC strings. All durations are seconds (float).
- Unknown/missing is `null` **plus** an `availability` field. Never `0`, `false`, or `""` for missing.
- JSON keys are `snake_case`.

## 2. Enumerations (single source of truth)

| Enum | Values |
|---|---|
| `Diagnosis` | `malicious_consistent`, `benign`, `inconclusive` |
| `ExecStatus` | `completed`, `execution_failed` |
| `Group` | `WD_DIRECT`, `EXT_COUNTERS`, `EXT_WATCHDOGS`, `QUEUE`, `LINK`, `MOBILITY`, `HISTORY`, `DERIVED` |
| `Family` | `overheard_forwarding`, `end_to_end_delivery`, `reported_conditions`, `history` |
| `Provenance` | `direct`, `counter`, `independent`, `reported`, `chain`, `derived` |
| `Availability` | `present`, `missing` |
| `Strength` | `weak`, `moderate`, `strong` |
| `RuleStatus` | `holds`, `does_not_hold`, `not_evaluable` |
| `AgentId` | `FAA`, `BNCA`, `MFAA`, `SINGLE` |
| `ClaimType` | `observation`, `benign_explanation`, `malicious_pattern`, `evidence_gap` |
| `Hypothesis` | `benign`, `malicious_consistent`, `none` |
| `Cause` | `normal_operation`, `link_degradation`, `queue_congestion`, `mobility_route_instability`, `blackhole_pattern`, `unexplained_partial_loss`, `adverse_history`, `none` |
| `Basis` | `observed`, `inferred` |
| `ActionType` | `no_action`, `request_evidence`, `challenge` |
| `DisputeType` | `rule_condition_false`, `omitted_evidence`, `missing_required_evidence`, `source_reliability` |
| `VerifierStatus` | `accepted`, `accepted_downgraded`, `rejected`, `unevaluable` |
| `ChallengeOutcome` | `confirmed_reject`, `confirmed_downgrade`, `not_confirmed`, `invalid` |
| `UncertaintyReason` | `none`, `missing_evidence`, `conflicting_verified_claims`, `weak_support`, `observer_disagreement` |
| `ErrorCode` | `model_unavailable`, `timeout`, `invalid_json`, `schema_violation`, `tool_error`, `tool_denied`, `budget_exceeded`, `verifier_error` |
| `Config` | `B0`, `B0b`, `B1`, `B2`, `FULL`, `A1` |

## 3. Identifiers
- **case_id** = `"c_" + first 10 hex chars of sha256(f"{split_file}|{sample_id}")`. Opaque; reveals nothing. The map `case_id → (split_file, sample_id)` lives **only** in the scoring side.
- **evidence_id** = `"{case_id}:{GROUP}.{field}"`, e.g. `c_7f3a9b21c4:QUEUE.queue_drop_pct`. Series fields use the same ID for the whole series.
- **claim_id** = `"{case_id}:{AGENT}:{n}"` (n counts from 1). **challenge_id** = `"{case_id}:{AGENT}:ch{n}"`.
- **trace_id** = `"{case_id}:{config}:r{repetition}"`.

## 4. AgentCase (the only case data an agent-side component may hold) — producer A, consumer all

```json
{
  "schema_version": "0.1",
  "case_id": "c_7f3a9b21c4",
  "window_duration_s": 12,
  "manifest": {
    "WD_DIRECT": "present", "EXT_COUNTERS": "present", "EXT_WATCHDOGS": "missing",
    "QUEUE": "present", "LINK": "present", "MOBILITY": "present", "HISTORY": "present"
  },
  "evidence": [ /* EvidenceRecord, see §6 — only records visible in the requested view */ ]
}
```
It **never** contains: raw `sample_id`, `metadata`, `ground_truth`, assistant message, `session_id`, `monitored_node`, `payment_status`, or willingness (see §14).

## 5. ScoringRecord (scorer only) — producer A, consumer D

```json
{
  "case_id": "c_7f3a9b21c4",
  "split_file": "medium_validation_sft.jsonl",
  "sample_id": "MEDIUM_01992",
  "true_behavior": "honest_link_degradation",
  "diagnosis_label": "benign",
  "generation_case": "weak_downstream_link",
  "difficulty": "medium",
  "session_id": "S12345",
  "monitored_node": "N44"
}
```
Stored in a separate file (`data/processed/scoring_<split>.jsonl`, git-ignored). **No agent-side module may import or open it** (tested, §14).

## 6. EvidenceRecord — producer A (evidence store)

```json
{
  "evidence_id": "c_7f3a9b21c4:DERIVED.wd_loss_ratio",
  "case_id": "c_7f3a9b21c4",
  "group": "DERIVED",
  "field": "wd_loss_ratio",
  "kind": "derived",
  "provenance": "derived",
  "family": "overheard_forwarding",
  "value": 0.19,
  "unit": "ratio",
  "availability": "present",
  "missing_reason": null,
  "derived_from": ["c_7f3a9b21c4:WD_DIRECT.packets_overheard_received",
                   "c_7f3a9b21c4:WD_DIRECT.packets_overheard_forwarded"]
}
```
- `kind`: `observed` (copied from the data) or `derived` (computed by Python).
- A missing item: `value: null`, `availability: "missing"`, `missing_reason` ∈ `field_absent | null_value | empty_list | zero_denominator | input_missing`.
- Series: `value` is a list of numbers (time offsets dropped), `unit: "dBm"` etc.
- `family` follows `FINAL_ARCHITECTURE.md` §5.2.

## 7. Tool contract — producer A (backend) / B (agent side), consumer all

**Request** (the agent never chooses function names outside this list):
```json
{ "tool": "get_evidence_group",
  "args": { "group": "QUEUE", "detail": "summary" },
  "agent": "MFAA", "case_id": "c_7f3a9b21c4",
  "reason": "Need to know whether queue drops could explain the loss." }
```
Allowed tools: `list_evidence` (no args), `get_evidence_group(group: Group, detail: "summary"|"series")`, `evaluate_rule(rule_id: str)`.

**Response**
```json
{ "status": "ok",
  "tool": "get_evidence_group",
  "case_id": "c_7f3a9b21c4",
  "evidence": [ /* EvidenceRecord ... */ ],
  "rule_result": null,
  "error": null }
```
`status` ∈ `ok | denied | error`. A denied/errored call has `error: {"code": "tool_denied", "message": "..."}` and is logged, not retried silently. The tool layer enforces: allowlist per agent, group visibility per agent, case scope, per-agent call budget.

## 8. RuleResult — producer C (rule engine)

```json
{
  "rule_id": "R-B3",
  "case_id": "c_7f3a9b21c4",
  "status": "holds",
  "supports": "queue_congestion",
  "value_summary": {"queue_drop_pct": 78.8, "wd_loss_ratio": 0.63},
  "required_evidence": ["c_7f3a9b21c4:QUEUE.queue_drop_pct", "c_7f3a9b21c4:DERIVED.wd_loss_ratio"],
  "missing_inputs": [],
  "strength_cap": "moderate",
  "families": ["reported_conditions", "overheard_forwarding"],
  "explanation": "Reported queue drop (78.8%) is at least theta_expl times the observed loss (63%)."
}
```
The explanation text is generated by Python from a template, never by an LLM.

## 9. Agent outputs — producer B, consumers C and D

### 9.1 Phase A turn output (one JSON object per call)
```json
{
  "agent": "BNCA",
  "case_id": "c_7f3a9b21c4",
  "evidence_requests": [
    {"tool": "get_evidence_group", "args": {"group": "MOBILITY", "detail": "series"},
     "reason": "Link looks weak; check whether movement explains it."}
  ],
  "claims": [ /* Claim; may be empty. Ignored by the pipeline if evidence_requests is non-empty (a revised turn follows) */ ]
}
```

### 9.2 Claim
```json
{
  "claim_id": "c_7f3a9b21c4:BNCA:1",
  "case_id": "c_7f3a9b21c4",
  "agent": "BNCA",
  "claim_type": "benign_explanation",
  "hypothesis": "benign",
  "cause": "link_degradation",
  "basis": "inferred",
  "rule_id": "R-B1",
  "strength": "moderate",
  "evidence_ids": ["c_7f3a9b21c4:DERIVED.rssi_down_mean"],
  "statement": "Downstream link RSSI is weak, a plausible cause of the observed loss.",
  "unevaluable_rules": [{"rule_id": "R-B2", "missing_inputs": []}]
}
```
`statement` ≤ 300 characters; it is never used by the decision logic. `strength` is a request, not a fact: the verifier may downgrade it.

### 9.3 Phase B turn output
```json
{ "agent": "MFAA", "case_id": "c_7f3a9b21c4", "action": "challenge",
  "challenge": {
    "challenge_id": "c_7f3a9b21c4:MFAA:ch1",
    "target_claim_id": "c_7f3a9b21c4:BNCA:2",
    "dispute_type": "rule_condition_false",
    "disputed_rule": "R-B3",
    "evidence_ids": ["c_7f3a9b21c4:DERIVED.queue_drop_pct", "c_7f3a9b21c4:DERIVED.wd_loss_ratio"],
    "rationale": "Queue drop is only a small share of the observed loss."
  } }
```
`action: "no_action"` has `challenge: null` and an optional `reason`.

### 9.4 SINGLE (B1) output
```json
{ "agent": "SINGLE", "case_id": "...", "diagnosis": "benign",
  "evidence_ids": ["..."], "justification": "≤ 400 characters" }
```

## 10. Verifier and coordinator outputs — producer C, consumers B (logging), D

### 10.1 VerifierResult (one per claim or challenge)
```json
{
  "target_id": "c_7f3a9b21c4:BNCA:1",
  "target_type": "claim",
  "status": "accepted_downgraded",
  "reasons": ["strength_capped_moderate_reported_only"],
  "checks_failed": [],
  "validated_evidence_ids": ["c_7f3a9b21c4:DERIVED.rssi_down_mean"],
  "effective_strength": "moderate",
  "duplicate_of": null,
  "overlap_families": ["reported_conditions"],
  "challenge_outcome": null
}
```
For challenges `target_type: "challenge"` and `challenge_outcome` ∈ `ChallengeOutcome`.

### 10.2 CoordinatorResult
```json
{
  "case_id": "c_7f3a9b21c4",
  "status": "completed",
  "diagnosis": "benign",
  "decision_row": "D4",
  "decision_basis": ["c_7f3a9b21c4:BNCA:1"],
  "evidence_ids": ["c_7f3a9b21c4:DERIVED.rssi_down_mean"],
  "justification": "Weak downstream link supports link degradation; no accepted malicious claim.",
  "strongest_alternative": {"hypothesis": "malicious_consistent", "best_claim_id": null,
                            "note": "No accepted malicious claim."},
  "uncertainty_reason": "none",
  "benign_untested": ["queue_congestion"],
  "agent_disagreement": false,
  "error": null,
  "trace_id": "c_7f3a9b21c4:FULL:r1"
}
```
If `status = execution_failed`: `diagnosis: null`, `decision_row: "D0"`, `error: {"code": "...", "message": "..."}`.

## 11. ExecutionTrace — producer D (pipeline, with B and C logging into it)

One JSONL file per run; one object per case:
```json
{
  "trace_id": "c_7f3a9b21c4:FULL:r1",
  "config": "FULL", "repetition": 1, "seed": 1,
  "model": {"name": "<ollama model tag>", "digest": "<if available>", "temperature": 0.2},
  "config_version": "git:<short hash>", "protocol_hash": "<sha of protocol.yaml>",
  "started_at": "2026-11-17T10:00:00Z", "runtime_s": 14.2,
  "events": [
    {"t": 0.0, "type": "llm_call", "agent": "FAA", "phase": "A", "attempt": 1,
     "duration_s": 2.1, "prompt_tokens": 900, "completion_tokens": 210, "status": "ok"},
    {"t": 2.2, "type": "tool_call", "agent": "MFAA", "tool": "get_evidence_group",
     "args": {"group": "QUEUE", "detail": "summary"}, "reason": "...", "status": "ok"},
    {"t": 5.0, "type": "verifier", "target_id": "c_...:BNCA:1", "status": "accepted_downgraded"},
    {"t": 9.7, "type": "challenge", "challenge_id": "c_...:MFAA:ch1", "outcome": "not_confirmed"},
    {"t": 14.1, "type": "coordinator", "decision_row": "D4", "diagnosis": "benign"}
  ],
  "counts": {"llm_calls": 7, "tool_calls": 1, "retries": 0, "challenges": 1},
  "result": { /* CoordinatorResult */ }
}
```
Token counts are recorded only when Ollama returns them (Member B confirms the field names in the model test). Hidden model reasoning is not logged; only structured outputs and concise statements.

## 12. PredictionRecord (flat, for evaluation) — producer D

```json
{"case_id":"c_7f3a9b21c4","config":"FULL","repetition":1,"status":"completed",
 "diagnosis":"benign","decision_row":"D4","runtime_s":14.2,
 "llm_calls":7,"tool_calls":1,"retries":0,"prompt_tokens":6100,"completion_tokens":1500,
 "error_code":null}
```
The evaluator joins this with the ScoringRecord on `case_id`. B0/B0b/B2 use the same format (LLM counts = 0).

## 13. Configuration files (formats)

- `config/protocol.yaml` — split files, label mapping, subsample file names and seed, metrics list, config list. **Frozen** before test runs.
- `config/thresholds.yaml` — every θ with its value, the data file used (train only), and the script/date that produced it.
- `config/budgets.yaml` — `max_llm_calls_per_case: 9`, `max_tool_calls_per_agent: 2`, `max_retries_per_call: 1`, `challenge_rounds: 1`, `llm_timeout_s: <set after pilot>`.
- `config/model.yaml` — Ollama model tag, temperature, seeds, `format` (JSON schema) on/off.
- `config/rules.yaml` — rule IDs, owner agent, supports, strength cap, required groups.

## 14. Leakage guard contract (tested; part of M1)

`FORBIDDEN_KEYS` (case-insensitive, matched at any depth in any agent-visible object, prompt text, tool output and agent-visible trace event):
`ground_truth, true_behavior, behavior_class, generation_case, difficulty, metadata, sample_id, confidence_level, action_tier, recommended_action, actual_packets_received, actual_packets_forwarded, local_watchdog_rx_observation_probability, local_watchdog_tx_observation_probability, node_self_report_truthful, actual_current_availability, session_id, monitored_node, payment_status, willingness_samples, malicious_severity_score`

Also forbidden as **values**: the six `true_behavior` strings and the `generation_case` strings, anywhere in agent-visible text.

Required tests (`tests/test_leakage.py`): (1) build AgentCase for 50 random train cases → no forbidden key/value anywhere; (2) every prompt string rendered for those cases passes; (3) tool outputs pass; (4) importing the scoring file from `agents/`, `rules/`, `verifier`, `coordinator` fails a static check (grep-style test on imports); (5) deliberately injecting a forbidden key makes the guard raise.

## 15. Who produces / consumes what

| Contract | Producer | Consumers |
|---|---|---|
| AgentCase, EvidenceRecord, tool backend | A | B, C, D |
| ScoringRecord | A | D only |
| RuleResult | C | B (tool), C (verifier), D |
| Phase A/B outputs, Claim, Challenge | B | C, D |
| VerifierResult, CoordinatorResult | C | D |
| ExecutionTrace, PredictionRecord | D (B and C add events) | D (metrics), report |
| `schemas.py` | D (with all reviewing) | everyone |

## 16. Change process
1. Open a GitHub issue "Interface change: <name>" describing the change and why.
2. The change is a pull request that edits **both** this file and `schemas.py` and bumps `schema_version` (0.1 → 0.2).
3. All four members approve (or one member from each producer/consumer pair, if the others are unavailable for 24 h).
4. Merge, then each member pulls main before continuing.
Until M1 is merged, this file is the contract and any disagreement is discussed in the team chat, not coded around.

## 17. Open contract questions (need team decision)
- Whether `evaluate_rule` results are visible to all agents or only the calling agent (default proposed: only the caller, plus the verifier).
- Whether to store per-sample time offsets (default: dropped).
- Max length limits of `statement` and `justification` (defaults above).
