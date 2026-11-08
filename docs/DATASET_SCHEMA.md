# DATASET_SCHEMA.md — ECHO-IoV supplied dataset

**Status:** v0.1 (handoff package v0.2), 7 Nov 2026. Owner: Member A. Derived from the dataset audit (scripts run on the real ZIP). Not yet reviewed by the team.
**Scope:** only what the code needs. The full audit narrative is not repeated here.

**Legend** — **[V]** verified by inspecting the files · **[V-train]** verified on `medium_train` only (dev data; test files were not used for feature/label analysis) · **[R]** recommendation · **[A]** needs approval (see `PROJECT_STATUS.md`, decision IDs `DEC-xx`).

---

## 1. Files [V]

| File | Records | Role in our protocol [R] |
|---|---|---|
| `medium_train_sft.jsonl` | 7,000 | **Train** — threshold calibration and rule development only (no LLM training) |
| `medium_validation_sft.jsonl` | 1,000 | **Validation** — prompt iteration, coordinator policy, B0 tuning check |
| `medium_test_sft.jsonl` | 1,000 | **Final test A** (same scenarios as train) — DEC-01 |
| `case_heldout_test_sft.jsonl` | 500 | **Final test B** (7 scenarios never seen in train) — DEC-01 |
| `hard_stress_test_sft.jsonl` | 1,000 | Optional stress report (same 7 unseen scenarios + train scenarios) — DEC-01 |
| `easy_test_sft.jsonl` | 500 | Not used by default |
| `label_distribution_rows.csv` | 113 rows | Label counts. **Scoring/documentation only** (derived from labels) |
| `malicious_severity_rows.csv` | 3,680 rows | Severity scores and thresholds. **Never used** (derived from labels) |

"SFT" means each line is a chat transcript made for fine-tuning a model. We are **not** fine-tuning; we only reuse the evidence inside.

## 2. What is one diagnosis case? [V + R]

**One JSONL line = one case** = one monitored node during one observation window (10–20 s). There is no history across windows, no peers and no topology. Each line is independent.

## 3. Record layout [V]

```
sample_id            e.g. "MEDIUM_06584"            -> scoring side only
metadata             {generation_case, difficulty}  -> scoring side only (LEAKS the label)
ground_truth         9 fields                       -> scoring side only
messages[0] system   generic prompt                 -> NOT used (we write our own prompts)
messages[1] user     JSON string of the evidence    -> source of ALL agent-visible evidence
messages[2] assistant the answer incl. label        -> NEVER read by the pipeline except by the scorer
```

## 4. Field dictionary — evidence (inside `messages[1].content`) [V]

"Group" is our internal evidence group (see `FINAL_ARCHITECTURE.md` §7). "Provenance" says how much to trust it.

| JSON path | Type | Group | Provenance | Notes |
|---|---|---|---|---|
| `window.duration_s` | int | (context) | — | One of 10,12,14,16,18,20. Agent-visible. |
| `window.start_s`, `window.end_s` | int | — | — | Dropped (no rule uses absolute time). |
| `session_id`, `monitored_node` | str | — | — | **Hidden from agents**; kept scoring-side for grouping only (DEC-11). |
| `raw_sources.watchdog_direct_observation.packets_overheard_received` | int | WD_DIRECT | `direct` | What the local watchdog overheard arriving at the node. |
| `…​.packets_overheard_forwarded` | int | WD_DIRECT | `direct` | What the watchdog overheard the node forwarding. |
| `…​.avg_forwarding_delay_ms` | float | WD_DIRECT | `direct` | `null` in 2 of 11,000 records → missing. No rule uses it in v1. |
| `…​.observed_route_change_count` | int | MOBILITY | `direct` | Watchdog-observed; grouped with mobility. |
| `…​.watchdog_measured_rssi_from_node_dbm_samples` | list of {t_s,value} | LINK | `direct` | 1 sample/s, length = duration+1. Link watchdog→node. |
| `raw_sources.protocol_message.willingness_samples` | list | — | — | **Excluded**: value is `"high"` in all 59,422 train samples (no information). |
| `…​.advertised_mobility_window.speed_samples_mps` | list | MOBILITY | `reported` | Node-advertised; 1 sample / 2 s. |
| `…​.advertised_mobility_window.heading_samples_deg` | list | MOBILITY | `reported` | Node-advertised; 1 sample / 2 s. |
| `raw_sources.node_or_neighbor_query.monitored_node_report.queue_occupancy_percent_samples` | list | QUEUE | `reported` | 1 sample/s. |
| `…​.monitored_node_report.queue_drop_percent` | float | QUEUE | `reported` | Exact meaning (percent of what) is **unconfirmed** → DEC-13. |
| `…​.reported_link_quality_window.upstream_to_monitored_rssi_dbm_samples` | list | LINK | `reported` | 1 sample/s. |
| `…​.reported_link_quality_window.monitored_to_downstream_rssi_dbm_samples` | list | LINK | `reported` | 1 sample/s. |
| `raw_sources.blockchain_read.historical_reputation_score` | float 0.1–0.979 | HISTORY | `chain` | **Missing key** in 188/11,000 records. |
| `…​.historical_por_summary` | str (5 values) | HISTORY | `chain` | clean_history, mostly_clean, mixed_history, previous_warning, previous_dispute, insufficient_history; **missing key** in 165/11,000. |
| `…​.payment_status` | str | — | — | **Excluded in v1**: pending/active, little class signal [V-train] (DEC-11). |
| `raw_sources.other_watchdog_query.upstream_sent_counter` | int | EXT_COUNTERS | `counter` | Packets sent toward the node. |
| `…​.downstream_received_counter` | int | EXT_COUNTERS | `counter` | Packets that reached the next hop. |
| `…​.watchdog_reports` | list of 0–2 | EXT_WATCHDOGS | `independent` | Each: `watchdog_id, packets_overheard_received, packets_overheard_forwarded, avg_rssi_from_monitored_node_dbm, report_age_s`. **Empty list in 1,291/11,000** → group missing. |
| `task_instruction` | str | — | — | Ignored. |

"Missing" means: key absent, `null`, or empty list. It is **never** converted to 0 or false.

## 5. Forbidden fields — must never appear in any agent-visible object [V]

`sample_id` (prefix reveals split), `metadata.*`, `ground_truth.*` (including `true_behavior`, `generation_case`, `actual_packets_*`, `*_observation_probability`, `node_self_report_truthful`), the whole `messages[2]` (assistant) content (`behavior_class`, `confidence_level`, `action_tier`, `recommended_action`), `messages[0]` system text, both CSV files, and `difficulty`. Implemented as `FORBIDDEN_KEYS` in `leakage_guard.py` and tested (see `TEAM_INTERFACES.md` §14).

## 6. Label mapping [V + R; DEC-04]

| Dataset `true_behavior` | Evaluation `diagnosis` | Analysis type |
|---|---|---|
| `malicious_blackhole` | `malicious_consistent` | blackhole |
| `malicious_selective_forwarding` | `malicious_consistent` | selective (aggregate only) |
| `honest_normal` | `benign` | normal |
| `honest_link_degradation` | `benign` | link |
| `honest_congestion_full_queue` | `benign` | congestion |
| `uncertain_needs_more_evidence` | `inconclusive` | uncertain |

The original six labels and `generation_case` stay in the scoring file for breakdowns. They are never shown to the pipeline.

Mapped class counts per file (malicious / benign / inconclusive): train 2,334 / 3,500 / 1,166 · validation 334 / 501 / 165 · medium_test 332 / 499 / 169 · case_heldout 170 / 235 / 95 · hard_stress 340 / 450 / 210 · easy_test 170 / 250 / 80.

## 7. Derived features (computed in Python, never by the LLM) [R]

| Name | Formula | If inputs missing |
|---|---|---|
| `wd_loss_ratio` | `1 − wd_forwarded / wd_received` | missing if `wd_received = 0` |
| `e2e_loss_ratio` | `1 − downstream_received / upstream_sent` | missing if `upstream_sent = 0` |
| `counters_consistent` | `downstream_received ≤ upstream_sent` | missing if either counter missing |
| `recon_gap` | `e2e_loss_ratio − wd_loss_ratio` | missing if either is missing |
| `queue_occ_mean`, `queue_drop_pct` | mean of samples; raw value | missing if absent |
| `rssi_up_mean`, `rssi_down_mean`, `rssi_wd_mean` | mean of each RSSI series | missing if series empty |
| `speed_range` | max − min of speed samples | missing if < 2 samples |
| `heading_change_max` | max absolute circular change between consecutive heading samples (degrees) | missing if < 2 samples |
| `indep_n_reports` | length of `watchdog_reports` | 0 means group missing |
| `indep_loss_mean` | mean of `1 − fwd/rx` over reports with `rx > 0` | missing if no usable report |
| `indep_diff` | `|indep_loss_mean − wd_loss_ratio|` | missing if either missing |
| `reputation`, `por_summary` | raw | missing if key absent |

## 8. Split and leakage notes [V + R]

- Supplied splits are used as-is (DEC-01). We do **not** recombine or re-split.
- `case_heldout` and `hard_stress` contain **7 scenarios absent from train**: `fake_congestion_blackhole`, `fake_link_excuse_selective`, `contradictory_watchdogs`, `local_forwarding_but_downstream_missing`, `limited_local_observability_external_confirmation`, `congestion_partial_contradiction`, `mobility_route_instability`. Anything tuned on train/validation is tested there on unfamiliar situations. Expect lower scores; this is a feature of the evaluation, not a bug.
- `monitored_node` IDs (~250) recur across files but are **not** label-stable (mean label purity in train 0.27). Node identity is not a shortcut.
- `session_id` values collide across files (4–93 per file pair) but there is **0 shared (session, node)** pair, except 1 between easy_test and train. Consistent with random ID collisions (ID range not verified). We still keep both scoring-side.
- Sample order in files is not class-sorted [V].
- Subsample selection for LLM runs uses IDs + labels only, fixed seed, saved before test runs (see `FINAL_ARCHITECTURE.md` §12.3).

## 9. Findings from train-only checks that shape the rules [V-train]

- Reputation is **strongly class-correlated** (mean ≈ 0.51 for malicious and inconclusive, ≈ 0.68 for benign), and the `high_reputation_*` scenarios do **not** show higher reputation (≈ 0.50–0.53). It is a generator shortcut → weak evidence only, with an ablation (DEC-14).
- Watchdog overheard-to-sent ratio (`wd_received / upstream_sent`) is ≈ 0.94 in every class and exceeds 1 in 1,922/7,000 records → no observability signal. **No "monitoring gap" rule** is built on it.
- `downstream_received > upstream_sent` (negative `e2e_loss_ratio`) appears only in the three `honest_normal` scenarios in train (rate ≈ 0.15–0.18 there, ≈ 0 elsewhere). Flag it; do not treat as a reason to abstain.
- Independent watchdog loss differs from the local watchdog's more in `inconclusive` cases (mean |diff| 0.164) than in benign (0.091) or malicious (0.086).
- Watchdog-measured RSSI and the reported RSSI series are similar within every class → **no RSSI cross-check rule** is supported.
- Mobility signals (speed range, heading change, route changes) are higher in link-degradation and inconclusive cases than in malicious or normal cases → a (weak) mobility rule is supportable on dev data.
- Mean watchdog loss: blackhole 0.94, congestion 0.61–0.63, selective 0.54–0.55, inconclusive 0.47–0.48, link 0.37–0.38, normal 0.06. Loss alone cannot separate selective forwarding from congestion.

## 10. Not available in this dataset [V]

Per-flow or per-packet data; packet error rate; channel busy ratio; monitor visibility (hidden in ground truth only); peer relays or topology; multi-window history; routing-control messages (RREQ/RREP/RERR/HELLO/TC, sequence numbers); a real ledger or payment history; timestamps beyond the window. **Therefore:** no per-flow selective-forwarding detection, no peer-comparison rule, no persistence rule, no routing-anomaly rule, no CBR rule. Say so in the report.

## 11. Known data quirks [V]

- 341 records (all files) have `downstream_received > upstream_sent`.
- `upstream_sent_counter` equals the hidden true received count in all 7,000 train records, so it is effectively exact while the watchdog count is partial.
- `avg_forwarding_delay_ms` is null in 2 records.
- Ground-truth `actual_packets_forwarded > actual_packets_received` in 253 records (scoring-side only; ignore).

## 12. Still unverified (do before relying on them)

1. Meaning and units of `queue_drop_percent` (DEC-13). Member C checks against train.
2. Who produces `node_or_neighbor_query` (node vs neighbour); ask the instructor (DEC-13).
3. Exact range of `session_id` (to judge collisions).
4. Whether `historical_por_summary` adds signal beyond reputation (train check).
5. Thresholds for every rule (Member C, from train, confirmed on validation).
