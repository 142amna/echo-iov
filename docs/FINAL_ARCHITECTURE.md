# FINAL_ARCHITECTURE.md — ECHO-IoV recommended architecture

**Status:** v0.2, 7 Nov 2026. Items marked **[A]** were proposals; their current status (working default or waiting on the instructor) is in `PROJECT_STATUS.md` §4. **Deadline: Sun 22 Nov 2026.**
**Authority order:** final assignment > supplied dataset > Master Plan V2 (+ this document's changes) > Assignment 2.
**Legend:** **[V]** verified from dataset · **[ASG]** assignment requirement · **[PLAN]** already agreed in Master Plan V2 · **[R]** recommendation · **[A]** needs approval.

---

## 1. What we are building (plain language)

A program that reads one **monitoring case** (what a watchdog vehicle saw about one relay vehicle during a ~10–20 s window) and answers: *is the packet loss consistent with malicious forwarding, explained by ordinary network trouble, or is the evidence not good enough to say?*

Three LLM "agents" look at the case from different angles. They do **not** decide. They write short structured **claims** ("I think link degradation explains the loss, because of these evidence items"). Ordinary Python code then **checks** every claim against the real numbers and a **coordinator** (a written decision table) produces the final answer. The point is that a persuasive-sounding but unsupported claim can never create an accusation. [PLAN, ASG]

Scope limits [PLAN]: not a live IoV system, blockchain, payment/reputation system, or simulator. `malicious_consistent` means "evidence is consistent with a malicious pattern", not proof of intent.

### Glossary

| Term | Meaning here |
|---|---|
| Case | One JSONL record: one node, one window. |
| Evidence group | A bundle of related fields (e.g. QUEUE). Seven groups. |
| Evidence ID | Unique name of one evidence item, e.g. `c_7f3a9b21c4:QUEUE.queue_drop_pct`. Claims must cite these. |
| Rule | A small deterministic Python test, e.g. "queue drop ≥ θ". Rules decide what is true; agents choose which are relevant. |
| θ (theta) | A numeric threshold chosen from **train** data. |
| Claim | A structured statement by an agent, citing evidence IDs and a rule. |
| Verifier | Python code that accepts/downgrades/rejects claims. No LLM. |
| Coordinator | Python decision table that turns verified claims into one diagnosis. No LLM. |
| Challenge | A bounded, structured objection by one agent to another's claim. |
| Ollama | Program that runs an open-weight LLM on your own computer. |

---

## 2. Architecture overview

```
 JSONL line (raw)
      │
 [1 Loader + Leakage guard]  ──────────────►  Scoring record (labels; never leaves scorer)
      │  agent-safe case
 [2 Evidence store]   evidence IDs, groups, derived features, "missing" kept as missing
      │               (optional: RDF export for provenance/report)
 [3 Rule engine]      deterministic rules → RuleResult (holds / does_not_hold / not_evaluable)
      │
 [4 Agent workflow]   FAA · BNCA · MFAA (same Ollama model, different roles/views)
      │     Phase A: each agent may REQUEST EVIDENCE (tools) then emits claims
      │     [5 Verifier pass 1]  claims → accepted / downgraded / rejected / unevaluable
      │     Phase B (FULL only): each agent may CHALLENGE one other verified claim
      │     [5 Verifier pass 2]  challenges resolved deterministically
      │
 [6 Coordinator]      decision table → diagnosis (+ reason, strongest alternative)
      │
 [7 Trace + Prediction record]   every action, tool call, failure, runtime
      │
 [8 Evaluation]       joins predictions with scoring record; metrics, tables
```

| # | Component | Owner (see roadmap) | LLM? | Where |
|---|---|---|---|---|
| 1 | Loader, splits, leakage guard | A | no | `src/echo_iov/data/` |
| 2 | Evidence store, derived features, tools backend | A | no | `src/echo_iov/evidence/` |
| 3 | Rule engine and catalog | C | no | `src/echo_iov/rules/` |
| 4 | Agents, prompts, tool-request protocol, Ollama client | B | **yes** | `src/echo_iov/agents/`, `prompts/` |
| 5 | Verifier, challenge resolver | C | no | `src/echo_iov/verifier.py` |
| 6 | Coordinator | C | no | `src/echo_iov/coordinator.py` |
| 7 | Pipeline runner, traces, reliability | D (with B) | no | `src/echo_iov/pipeline.py` |
| 8 | Baselines, metrics, experiment runner | D | B1 uses LLM | `src/echo_iov/baselines.py`, `evaluation/` |

---

## 3. What the dataset forced us to change [V → R]

| Dataset fact | Consequence |
|---|---|
| Each record is one independent node-window; no history, peers, flows | No persistence, peer-comparison, or per-flow rules. Selective forwarding can only be inferred **in aggregate**. |
| No PER, no channel busy ratio | Link rule uses RSSI; congestion rule uses queue occupancy/drop. |
| Monitor visibility is hidden ground truth | No visibility field. A train check showed the overheard/sent ratio carries no signal, so no monitoring-gap rule. |
| Ground truth includes an explicit `uncertain` class | `inconclusive` is scored directly (3×3 matrix), not only as abstention. |
| Queue/link/mobility are node- or neighbour-reported | Evidence marked `reported`; claims resting only on reported evidence are capped at `moderate`. |
| Reputation is a generator shortcut | Used only as weak evidence; ablation planned. |
| One flat record per case | A graph database adds little. Evidence registry is the core; RDF is a thin export. |

---

## 4. Master Plan V2 change register

### 4.1 RETAIN unchanged
Scope and non-goals; the three outcome labels `malicious_consistent | benign | inconclusive`; `diagnosis` vs `status (completed | execution_failed)` separation; same Ollama model for all agents; deterministic verifier and coordinator; "agents propose, Python decides"; bounded calls/retries/timeouts and failure logging; four configurations B0/B1/FULL/A1 on the same cases; all required reporting items (confusion matrix, FA rate with numerator/denominator, coverage, runtime, tokens, 3 repetitions, 3 case studies); ownership split A–D and cross-reviews; no LLM fine-tuning; vertical-slice-first; contingency priorities; Section 8 "shared interfaces" idea; removal of Dempster–Shafer and the elevated-loss trigger.

### 4.2 REPLACE
| Master Plan V2 item | Replace with |
|---|---|
| "Likely dataset fields" table (`relay_id, window_id, packet_error_rate, channel_busy_ratio, monitor_visibility, flow_id…`) | Real fields in `DATASET_SCHEMA.md` §4 |
| "One case = relay/window…" (open) | One JSONL record = one case (`DATASET_SCHEMA.md` §2) |
| Phase 2 split step ("prepare training/dev/test, group by relay") | Use supplied splits; no re-splitting [A: DEC-01] |
| Phase 3 ontology classes (Relay, DiagnosisCase, Observation, EvidenceGroup, Cause, Claim, Rule) | Evidence registry (Pydantic objects) + optional thin RDF export (§5.4) [A: DEC-05] |
| Phase 4 rule list (forwarding/benign/malicious ideas incl. persistence, flow-selective, peer-excess) | Rule catalog in §6 |
| Agent evidence views (as described) | Views in §7.2 |
| Phase 6 "challenge workflow" as the only agentic decision | Tool-request decision in Phase A **plus** challenge in Phase B (§7.4) [A: DEC-06] |
| Example claim JSON (`hypothesis/cause/rule_id/strength`…) and example result (`uncertainty: "low"`) | Schemas in `TEAM_INTERFACES.md`. No low/medium/high confidence. |
| 4-column abstention accounting view | 3×3 confusion matrix + separate `execution_failed` column (§12.4) [A: DEC-04] |
| Calendar "Nov 2–22 weeks 1–3" | Roadmap in `IMPLEMENTATION_ROADMAP.md` (7 Nov to Sun 22 Nov) |
| Repo structure | Structure in roadmap §6 |
| B0 "packet-loss threshold" (unspecified) | Tuning protocol in §12.2 [A: DEC-10] |

### 4.3 REMOVE
Per-flow/selective-flow rules (R-F4, R-M2 flow version); persistence rule (R-F3 history); PER/CBR/peer rules (R-F2 PER, R-B2 CBR, R-M3 peer); routing-anomaly rule (R-M4); monitor-visibility field and monitoring-gap rule (R-B5 old); willingness evidence; OWL reasoner and SPARQL ASK as verification mechanism; Assignment 2's coverage score, ablations (−KG, −Verify, −Abstain), S1/S2 baselines and masking experiment E3; numeric/ordinal "uncertainty" fields; `session_id`/`monitored_node`/`payment_status` from agent views.

### 4.4 SIMPLIFY
Ontology → ≤ 8 classes, written last, only to export; tools → four; challenge round → one; case subgraph extraction → "role view" filter over the evidence store; confidence → categorical `uncertainty_reason` only.

### 4.5 ADD
Leakage guard and tests; opaque case IDs; derived-feature layer; evidence families (overlap control); `docs/` handoff documents; `config/protocol.yaml` frozen before test runs; test-subsample file with IDs; optional rules-only comparator **B2** [A: DEC-07]; Windows setup guide; slides folder.

---

## 5. Evidence model

### 5.1 Groups and provenance

| Group | Content | Provenance class | Why it matters |
|---|---|---|---|
| `WD_DIRECT` | watchdog overheard received/forwarded, delay | `direct` | What the local watchdog saw the node do |
| `EXT_COUNTERS` | upstream sent, downstream received | `counter` | End-to-end delivery view |
| `EXT_WATCHDOGS` | 0–2 independent watchdog reports | `independent` | Second observer |
| `QUEUE` | queue occupancy samples, drop % | `reported` | Congestion evidence |
| `LINK` | reported up/down RSSI (`reported`), watchdog-measured RSSI (`direct`) | mixed | Weak-link evidence |
| `MOBILITY` | speed, heading (`reported`), route changes (`direct`) | mixed | Route instability |
| `HISTORY` | reputation, PoR summary | `chain` | Weak prior only |

### 5.2 Evidence families (overlap control)
Two pieces of evidence that describe the same underlying event must not be counted as independent corroboration.

| Family | Members |
|---|---|
| `overheard_forwarding` | WD_DIRECT counts, EXT_WATCHDOGS (both are "someone overheard the node forwarding") |
| `end_to_end_delivery` | EXT_COUNTERS |
| `reported_conditions` | QUEUE, LINK(reported), MOBILITY(reported) |
| `history` | HISTORY |

A `malicious_consistent` diagnosis needs support from **at least two different families** (coordinator table, §9).

### 5.3 Missing evidence
Missing stays missing (`availability: "missing"` with a reason). A missing group makes dependent rules `not_evaluable`. A `not_evaluable` benign rule is **not** treated as "benign cause ruled out".

### 5.4 Optional RDF export [A: DEC-05]
Built last (≈ 1 person-day cap). One function turns the evidence store of a case into RDFLib triples (`Case → hasEvidence → Evidence`, plus `fromGroup`, `provenance`, `value`) and writes Turtle for the report figure. It is **not** in the decision path. If time is short, drop it and state in the report that the evidence registry plays the knowledge-representation role.

---

## 6. Rule catalog (implementable with this dataset)

All θ values are chosen from **train** (percentiles/grid search; script `evaluation/calibrate_thresholds.py`) and sanity-checked on **validation**. None from test. Numbers are not fixed in this document. Strength caps are maxima: the verifier never allows a claim above its cap.

### 6.1 Forwarding rules (owner agent: FAA)

| ID | Question | Inputs | Holds when | Not evaluable when | Cap |
|---|---|---|---|---|---|
| R-F1 | How large is the local loss? | `wd_loss_ratio` | Outputs one **band** (bands do not overlap): `low` (≤ θ_loss_low), `intermediate` (between θ_loss_low and θ_loss_mod), `elevated` (≥ θ_loss_mod and < θ_loss_high), `high` (≥ θ_loss_high). Observation only; supports no hypothesis | `wd_received` missing or 0 | — |
| R-F2 | Do local and end-to-end loss agree? | `wd_loss_ratio`, `e2e_loss_ratio`, `counters_consistent` | `consistent`: `|recon_gap| ≤ θ_recon`. Also returns `gap` (more loss downstream than seen locally) or `counters_inconsistent` | either input missing | — |
| R-F3 | Does an independent watchdog agree with the local one? | `indep_diff` | holds (agree) when `indep_diff ≤ θ_agree`; `does_not_hold` = observers disagree | no usable report | — |

### 6.2 Benign rules (BNCA)

| ID | Supports | Inputs | Holds when | Cap |
|---|---|---|---|---|
| R-B1 | `link_degradation` | `rssi_up_mean`, `rssi_down_mean` (reported) | `min(rssi_up_mean, rssi_down_mean) ≤ θ_rssi_weak` | moderate |
| R-B2 | (signs of congestion; no hypothesis alone) | `queue_occ_mean`, `queue_drop_pct` | both ≥ θ_qo, θ_qd | — |
| R-B3 | `queue_congestion` | R-B2, `queue_drop_pct`, `wd_loss_ratio` | R-B2 holds **and** `queue_drop_pct/100 ≥ θ_expl × wd_loss_ratio` (queue explains most of the observed loss) | moderate |
| R-B4 | `mobility_route_instability` | route changes, `speed_range`, `heading_change_max` | any ≥ θ_rc / θ_spd / θ_head | weak |
| R-B5 | `normal_operation` | `wd_loss_ratio`, `e2e_loss_ratio` | `wd_loss_ratio ≤ θ_loss_low`; **strong** if e2e also low or `counters_consistent = false`, else moderate | strong |

Caveat on R-B4: the `mobility_route_instability` scenario exists only in hard/heldout, so thresholds come from the mobility pattern of train link-degradation cases only. Expect it to be the least reliable rule; hence cap weak.
Caveat on R-B3: `queue_drop_percent` semantics are unconfirmed (DEC-13).

### 6.3 Malicious-pattern rules (MFAA)

| ID | Supports | Holds when | Degraded variant | Cap |
|---|---|---|---|---|
| R-M1 | `blackhole_pattern` | R-F1 band `high` **and** R-F2 `consistent` **and** R-B1, R-B2/R-B3 evaluated and `does_not_hold` | if R-F2 `not_evaluable` (no e2e counters): same, cap `moderate` | strong |
| R-M2 | `unexplained_partial_loss` (aggregate pattern **consistent with** selective forwarding; not per-flow) | R-F1 band `elevated` (not `low`) **and** R-F2 `consistent` **and** R-B1, R-B3, R-B4 each evaluated and `does_not_hold` | if any benign rule `not_evaluable`: cap `weak` | strong |
| R-M3 | `adverse_history` | `reputation ≤ θ_rep` or `por_summary ∈ {previous_warning, previous_dispute}` | — | weak; **can never support a malicious diagnosis alone**; disabled in ablation `use_history=false` |

A rule evaluated as `does_not_hold` on direct data counts as "tested and excluded". `not_evaluable` never counts as excluded.

### 6.4 Names and honesty
Rule R-M2 is named for what the data shows (unexplained partial loss). The report may say it is *consistent with* selective forwarding but must not claim per-flow detection.

---

## 7. Agents

Same Ollama model, temperature and seed policy for all. Different **question**, **evidence view**, **rule subset** and **output types**.

### 7.1 Roles

| | **FAA** Forwarding Analysis | **BNCA** Benign Network Conditions | **MFAA** Malicious Forwarding Analysis |
|---|---|---|---|
| Question | What did the forwarding evidence show, and is it consistent across observers? | Can ordinary network conditions explain the loss? | Is the loss consistent with a malicious pattern after benign causes are checked? |
| Rules | R-F1, R-F2, R-F3 | R-B1…R-B5 | R-M1, R-M2, R-M3 (reads R-F/R-B outcomes) |
| Claim types | `observation`, `evidence_gap` | `benign_explanation`, `evidence_gap` | `malicious_pattern`, `evidence_gap` |
| Must not | give a diagnosis | claim a cause whose evidence is missing | claim malicious from loss alone or from `not_evaluable` benign rules |

### 7.2 Default evidence views (all also see the *manifest*: which groups are present/missing, no values)

| Group | FAA | BNCA | MFAA |
|---|---|---|---|
| WD_DIRECT, EXT_COUNTERS (derived loss figures + raw counts) | full | loss figures only | loss figures only |
| EXT_WATCHDOGS | summary | — | requestable |
| QUEUE | — | full | requestable (summary) |
| LINK | — | full | requestable (summary) |
| MOBILITY | — | full | — |
| HISTORY | — | — | full |

"Requestable" = obtainable through a tool call that is logged. A group marked "—" cannot be requested by that agent. Time-series raw samples are available only via `get_series`.

### 7.3 Tools (all allowlisted, typed, case-scoped, budgeted)

| Tool | Arguments | Returns |
|---|---|---|
| `list_evidence()` | none | manifest (free, not counted) |
| `get_evidence_group(group, detail)` | `group` ∈ agent's requestable set; `detail` ∈ `summary | series` | evidence records with IDs |
| `evaluate_rule(rule_id)` | rule in the agent's catalog subset | `RuleResult` |
| (no free-form code, SQL, paths) | | |

A tool call outside the allowlist returns `tool_denied` and is logged. Default budget: ≤ 2 tool calls per agent per case (configurable).

### 7.4 Communication protocol (the "agentic" part)

Agents never talk directly; they read/write a case-scoped **blackboard** (append-only JSON list).

1. **Phase A — request then claim (all configs except B0/B1).** Call 1 to each agent: it sees its default view and tool list and returns `{evidence_requests: [...], claims: [...]}`. If `evidence_requests` is empty, the claims stand. If not empty, the tool runs and the agent gets call 2 ("revise your claims with this new evidence"); call-1 claims are discarded. The decision *whether to request, and which group and why* is the logged operational decision. Choosing nothing is allowed.
2. **Verifier pass 1** checks and labels each claim (§8).
3. **Phase B — challenge (FULL only).** Each agent receives the **verified** claims of the other two (statements, rule IDs, evidence IDs) and returns one action: `no_action` or `challenge(target_claim_id, disputed, evidence_ids, rationale)`. One call per agent. No new claims, no endorsements, no second round.
4. **Verifier pass 2** resolves challenges deterministically (§8.3).
5. **Coordinator** (§9).

**LLM calls per case:** FAA/BNCA/MFAA Phase A 3–6, Phase B 3 → **max 9** (FULL), max 6 (A1). One retry per call for invalid JSON. Ollama is asked for schema-constrained JSON (`format`); Member B verifies that this works with the chosen model. Native Ollama tool-calling is **not** relied on; the JSON action protocol above is used because it is easier to validate and log. [R]

**Honest limitation (state in the report):** the rules and the verifier are deterministic, so agents mainly choose which rules and evidence matter, phrase justifications, and decide whether to request evidence or challenge. Comparator **B2** (§12.1) measures exactly this contribution.

### 7.5 When an agent should challenge (examples; the verifier decides validity)

- BNCA challenges an MFAA `malicious_pattern` claim when it cites a benign condition that holds (e.g., R-B1 `holds`) which the claim ignored.
- MFAA challenges a BNCA `queue_congestion` claim when R-B3 `does_not_hold` (queue drop does not explain the loss) or when the claim rests only on reported evidence.
- FAA challenges any claim that contradicts R-F2/R-F3 (observers or counters disagree).
- Otherwise: `no_action`.

---

## 8. Verifier (deterministic; no LLM)

### 8.1 Checks on every claim
| # | Check | Failure result |
|---|---|---|
| V1 | Schema valid; claim type allowed for this agent | rejected |
| V2 | Every `evidence_id` exists, belongs to **this case**, and was visible to this agent (default view, tool result, or cited in a shown verified claim) | rejected |
| V3 | Rule exists and belongs to the agent's subset | rejected |
| V4 | Rule re-evaluated by Python: `does_not_hold` → rejected; `not_evaluable` → unevaluable | as stated |
| V5 | Claimed hypothesis matches the rule's conclusion | rejected |
| V6 | Strength ≤ rule cap (and ≤ `moderate` if only `reported` evidence) | accepted_downgraded |
| V7 | Duplicate/overlap: per hypothesis and evidence family, only the strongest claim counts | duplicate flag; extra claims ignored by the coordinator |
| V8 | Observation vs inference: `basis` must be `observed` for observation claims and `inferred` for explanation/pattern claims | rejected |

### 8.2 Missing-evidence rule
A claim that cites a missing item is `unevaluable` (carries no weight), never "absent = false".

### 8.3 Challenge resolution
A challenge must target an existing verified claim and name what is disputed. The verifier re-evaluates the disputed rule/condition on stored data: **confirmed** if the cited evidence exists, is valid, and contradicts the target (the target is downgraded one level, or rejected if a mandatory precondition is false); otherwise **not confirmed** and the target is unchanged. Disagreement alone changes nothing. No challenge can raise strength. The LLM never decides its own challenge's outcome.

---

## 9. Coordinator (deterministic decision table) [A for final thresholds; table shape R]

Inputs: accepted/downgraded claims (after challenge resolution), rule results, family overlap flags.
"Benign-strong" = accepted benign claim with strength ≥ moderate. "Malicious-strong" = accepted malicious claim of strength `strong`.

| Row | Condition (evaluated in order) | Diagnosis | Reason code |
|---|---|---|---|
| D0 | Pipeline failure (model, parser, tool, budget) | **status = execution_failed**; no diagnosis | error code |
| D1 | R-F3 evaluable and `does_not_hold` (observers disagree) and a malicious-strong claim exists | `inconclusive` | `observer_disagreement` |
| D2 | Malicious-strong **and** benign-strong both exist | `inconclusive` | `conflicting_verified_claims` |
| D3 | Malicious-strong (R-M1 or R-M2), supported by ≥ 2 evidence families (§5.2), no benign-strong | `malicious_consistent` | `malicious_supported` |
| D4 | Benign-strong exists (R-B5, R-B1, or R-B3) and no malicious claim ≥ moderate | `benign` | `benign_supported` |
| D5 | Key rules `not_evaluable` because groups are missing | `inconclusive` | `missing_evidence` |
| D6 | Otherwise (only weak claims, or claims cancel out) | `inconclusive` | `weak_support` |

Output also lists `strongest_alternative` (best claim for the other hypothesis), `decision_basis` (claim IDs), `evidence_ids`, `agent_disagreement` (agents' initial hypotheses differ), and which untested benign causes remain (`benign_untested`). R-M3 (history) is never counted toward D3. Thresholds θ and the row order may be adjusted using **validation** results only, then frozen.

Asymmetry is intentional: accusing requires more than clearing (benign weak evidence can't clear a strong malicious claim, but weak malicious evidence cannot override a benign-strong claim). This follows the project priority of avoiding false accusations. [PLAN]

---

## 10. Reliability and status [PLAN, ASG]

- `diagnosis` ∈ {`malicious_consistent`, `benign`, `inconclusive`}; `status` ∈ {`completed`, `execution_failed`}. A completed case may be `inconclusive`.
- Error codes (logged separately): `model_unavailable`, `timeout`, `invalid_json`, `schema_violation`, `tool_error`, `tool_denied`, `budget_exceeded`, `verifier_error`.
- Budgets (config `budgets.yaml`; values set after the pilot): max LLM calls/case 9; max tool calls/agent 2; retries/call 1; challenge rounds 1; per-call timeout measured on team hardware.
- On any failure that prevents a valid decision: `status=execution_failed`, no diagnosis, case stays in evaluation counts.
- No API keys exist (local Ollama); `.env`, if any, is git-ignored.

---

## 11. Beginner explanation of one case (simplified, illustrative)
1. Loader reads the line, hides label fields, and gives it a hashed case ID. 2. Evidence store creates items such as `WD_DIRECT.wd_received = 110` and derived `wd_loss_ratio ≈ 0.19`, and records that EXT_WATCHDOGS is missing. 3. Rules say, for example, that R-B1 holds (downstream RSSI is weak). 4. BNCA claims link degradation, MFAA finds no valid malicious pattern. 5. The verifier accepts BNCA's claim (cap moderate, reported evidence). 6. Coordinator row D4 → `benign`. 7. The scorer later compares with the hidden label.

---

## 12. Evaluation protocol [ASG; proposed; items marked A need approval]

### 12.1 Configurations (same cases, same label mapping)

| ID | Description | LLM | Evidence access | Notes |
|---|---|---|---|---|
| **B0** | Non-agentic: `wd_loss_ratio ≥ θ_B0 → malicious_consistent` else `benign`; never inconclusive | no | WD_DIRECT only | Run on **all** cases of each test file. Deterministic. |
| **B1** | Single agent: one prompt with **all** groups' default views, outputs one diagnosis + evidence IDs + justification | yes (1 call, ≤ 1 retry) | union of three views, no tools needed | Not verified/coordinated; documented difference. Evidence IDs only checked for existence for the trace. |
| **FULL** | Three agents, Phase A tools, verifier, Phase B challenge, coordinator | yes (≤ 9 calls) | role views + requests | |
| **A1** | FULL with Phase B **disabled** (Phase A tools and verifier on) | yes (≤ 6 calls) | same as FULL | Isolates cross-agent challenge only. |
| **B2** (optional) [A: DEC-07] | Rule engine → deterministic claims → verifier → coordinator, no LLM | no | all groups | Free and deterministic; shows what agents add beyond rules; also integration test for C. |
| B0b (optional) | Two thresholds: below → benign, middle → inconclusive, above → malicious | no | WD_DIRECT | Fairer 3-way non-agentic comparison. |

### 12.2 B0 tuning [A: DEC-10]
Tune θ_B0 on `medium_train`, using only benign and malicious cases for tuning (inconclusive cases cannot be answered by a binary rule and are excluded **from tuning only**): choose the smallest θ with false-accusation rate ≤ 5 % on train, then maximise malicious recall; confirm on validation. All cases are scored at test time.

### 12.3 Splits and sampling
- Development: `medium_train` (thresholds, rule design), `medium_validation` (prompts, coordinator policy). Pilot/dev LLM runs use a fixed stratified subset of ~100–150 validation cases.
- Final test A: `medium_test`. Final test B: `case_heldout`. Optional report: `hard_stress`. [A: DEC-01]
- B0 and B2 (and B0b) run on the **full** test files. LLM configs run on a **stratified subsample** (by the six original labels and generation case) from each test file, N chosen by the budget rule after the pilot: total LLM calls ≈ N × 3 reps × (1 + ≤6 + ≤9) must fit in ≤ 40 % of available compute time. Working default **N = 100** per test file (raise to 150 only if the pilot shows spare compute; floor 60). [DEC-09]
- Subsample IDs are drawn with a fixed seed using IDs and labels only, saved to `data/splits/` **before** any test run, and never changed.
- Freeze (git tag `frozen-v1`): code, prompts, θ values, coordinator table, model tag, `protocol.yaml`. After the freeze no change is made because of test results.
- No few-shot examples in v1 (keeps prompts simple); if added later they come from train only and are documented.

### 12.4 Metrics and accounting [A: DEC-04]
- **Confusion matrix:** rows = ground truth {malicious_consistent, benign, inconclusive}; columns = prediction {malicious_consistent, benign, inconclusive} plus a 4th column `execution_failed`. Failed cases are never dropped.
- **Per-class precision, recall, F1** and **macro-F1** over the 3 classes ("all-cases" view: a failed case counts as a miss for its true class and as no class's prediction). Also report macro-F1 on **completed** cases only.
- **False-accusation rate** = GT-benign predicted `malicious_consistent` / all GT-benign (show both numbers; failed benign cases stay in the denominator).
- **Coverage** = fraction receiving `benign` or `malicious_consistent`; **inconclusive fraction**; **failed fraction**. Note ≈ 16–21 % of cases are truly inconclusive, so 100 % coverage is not the goal.
- **Decided-case quality:** accuracy and per-class precision on cases receiving a substantive diagnosis (a decided answer on a GT-inconclusive case counts as wrong), reported next to coverage.
- **Cost:** runtime per case, LLM calls, tool calls, retries, prompt/completion tokens (from Ollama if reported), estimated API cost = 0 for local Ollama (state this).
- **Breakdowns** (scoring-side labels only): six original labels; `generation_case`; evidence availability (EXT_WATCHDOGS empty vs present, HISTORY missing vs present, counters inconsistent); difficulty file.
- **Repetitions:** B1, FULL, A1 run 3 times with seeds 1, 2, 3; report mean ± standard deviation (and min/max). Sampling temperature and seed policy set after the pilot [A: DEC-08]. B0, B0b, B2 are deterministic → a single run (state this).
- Wilson 95 % intervals on the false-accusation rate (optional, cheap).

### 12.5 Case studies (≥ 3)
One correct malicious, one benign, one incorrect or inconclusive. For each show: evidence, agent claims, tool and challenge actions, verifier outcome, coordinator row, final label, and what is *not* claimed.

### 12.6 What we will not claim
That the multi-agent system is better unless the saved results show it; per-flow selective-forwarding detection; calibrated confidence; intent of any vehicle.

---

## 13. Risks and limits
(see `PROJECT_STATUS.md` risk table). Biggest: unseen scenarios in heldout; LLM speed/JSON reliability on team hardware; weak mobility and queue-meaning assumptions; the reputation shortcut; short calendar.
