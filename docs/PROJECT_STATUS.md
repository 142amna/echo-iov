> Current C update, 16 November 2026: Stage 7 is committed/pushed at 9ab8be1 on
> integration/b-c. Approved MFAA dependency access and complete FULL/A1/B2
> data-to-diagnosis runner are implemented locally, uncommitted. See
> [runner record](DATA_TO_DIAGNOSIS_RUNNER.md). Offline: 623 passed, 5 skipped,
> 2 deselected, SDK module excluded. One validation B2 wiring smoke passed;
> no dataset-level validation or live-model accuracy is claimed. D retains
> validation assessment, scoring, metrics and final experiments. Older text below
> is historical. D handoff/PDF remains separately approval-gated.
>
> Member C scoped update, 16 November 2026: local Stage 7 coordinator/B2 adapter
> implemented on integration/b-c, uncommitted. Available offline suite: 591 passed,
> 5 skipped, 2 deselected; SDK module excluded. See [current integration](AGENT_INTEGRATION.md).
> D runner/shared schemas, real-model checks, B2 validation run and team freeze remain
> pending. This is a C-local update, not a team-wide completion declaration; the
> original planning checkpoint below is retained as historical context.

# PROJECT_STATUS.md — ECHO-IoV

**Last updated:** Saturday 7 Nov 2026 (v0.2) · **Phase:** planning handoff complete, **no code written yet** · **Deadline: Sunday 22 Nov 2026 (decided by the team)**
**Maintained by:** Member D (anyone may propose edits by pull request). Update at the end of each working day.
**Known roles:** Member A = the user of this Project (data, evidence, leakage guard). B, C, D not yet named (DEC-12).

---

## 1. Where we are in one paragraph
The assignment, the Master Plan V2, the Assignment 2 design and the supplied dataset were read and the dataset was inspected by script. The project is **feasible**, but the dataset (single node-window records, no flows/PER/CBR/peers/history) forces a redesign of the rule catalog, evidence views and evaluation accounting. A handoff package (this file plus `FINAL_ARCHITECTURE.md`, `DATASET_SCHEMA.md`, `IMPLEMENTATION_ROADMAP.md`, `TEAM_INTERFACES.md`) is ready for team review. Nothing is implemented, no repository has been inspected, and no experiment has been run.

## 2. Fact / recommendation / decision legend
- **Verified fact:** observed in the supplied files (see `DATASET_SCHEMA.md`).
- **Requirement:** from the final assignment.
- **Agreed (Master Plan V2):** the team's earlier decisions, unchanged unless `FINAL_ARCHITECTURE.md` §4 changes them.
- **Recommendation:** proposed in this package.
- **Needs approval:** listed in §4 as `DEC-xx`.

## 3. Task tracker

### Completed
| Item | Evidence |
|---|---|
| Read assignment, plan V2, Assignment 2 | handoff docs |
| Dataset inspected (structure, labels, splits, missingness, leakage fields) | `DATASET_SCHEMA.md` |
| Train-only checks of rule feasibility (reputation shortcut, observability ratio, RSSI, mobility, counter inconsistency) | `DATASET_SCHEMA.md` §9 |
| Architecture, rule catalog, agent protocol, evaluation protocol drafted | `FINAL_ARCHITECTURE.md` |
| Interface contracts drafted | `TEAM_INTERFACES.md` |
| Milestones M0–M10 drafted | `IMPLEMENTATION_ROADMAP.md` |

### Pending (not started)
| ID | Task | Owner | Target |
|---|---|---|---|
| M0 | Repo skeleton, environments, dataset placement, Ollama smoke test | D (all) | 7–8 Nov |
| M1 | `schemas.py`, loader, leakage guard, splits | A, D | 8–9 Nov |
| M2 | Evidence store, derived features, tool backend | A | 9–10 Nov |
| M3 | Vertical slice v0 | D (all) | 10–11 Nov |
| M4 | Rule engine, threshold calibration, B0 | C | 10–12 Nov |
| M5 | Verifier, coordinator, B2 | C | 11–13 Nov |
| M6 | Three agents (Phase A) with Ollama | B | 12–14 Nov |
| M7 | FULL, A1, B1, reliability | B, D | 13–15 Nov |
| M8 | Dev evaluation, freeze `frozen-v1` | D (all) | 15–16 Nov |
| M9 | Final test runs (3 repetitions) | D | 17–19 Nov |
| M10 | Analysis, report, slides, demo, README check | all | 17–21 Nov |

### Blocked / waiting
| Item | Waiting for |
|---|---|
| Instructor confirmation of test files | instructor (DEC-01); **work proceeds on the working default meanwhile** |
| Whether traces may be committed | instructor (DEC-03); traces stay private until answered |
| Final model, timeouts, sample size N | M0 hardware/model pilot (DEC-08, DEC-09); working defaults set |
| Names for roles B, C, D and repo URL | team (DEC-12) |

## 4. Decision register

**Status key:** CLOSED = decided. WORKING DEFAULT = adopted now so coding can start; reverse only with a written note here. WAITING = needs an outside answer, and a working default is in use meanwhile.

| ID | Decision | Who decides | Decision / working default | Status |
|---|---|---|---|---|
| DEC-01 | Official test files | **Instructor** | Final test A = `medium_test`, final test B = `case_heldout`; `hard_stress` optional; `easy_test` unused. Supplied splits only. | WAITING (default in use) |
| DEC-02 | Deadline | Team | **Sunday 22 Nov 2026.** Internal completion target Fri 20 Nov; 21–22 Nov reserved for checks and submission. | **CLOSED** |
| DEC-03 | May traces (contain evidence values) be submitted? | **Instructor** | Keep traces local/private until answered. If not allowed, submit tables, case-study excerpts and aggregate results only. | WAITING (default in use) |
| DEC-04 | Map `uncertain_needs_more_evidence → inconclusive`; 3×3 matrix + separate `execution_failed` column | Team | Approved as stated. | WORKING DEFAULT |
| DEC-05 | KG demoted to evidence registry + optional RDF export | Team | Approved. RDF export is built last and is the first item cut. | WORKING DEFAULT |
| DEC-06 | Phase A tool requests for FULL and A1; Phase B challenge for FULL only | Team | Approved. | WORKING DEFAULT |
| DEC-07 | Rules-only comparator B2 | Team | Approved (free, no LLM). | WORKING DEFAULT |
| DEC-08 | Model, temperature, seeds, timeouts | Team after M0 pilot | Try `qwen2.5:7b-instruct` first, then `llama3.1:8b` (tags to verify with `ollama list`/library). Pick the first that gives ≥ 90 % valid JSON on 20 dev cases at acceptable speed. Temperature 0.2, seeds 1, 2, 3. Timeout = 3 × the measured median call time. | WORKING DEFAULT (model WAITING on pilot) |
| DEC-09 | LLM test subsample size N per test file | Team after pilot | **N = 100** per test file (stratified), raise to 150 only if the pilot shows spare compute; floor 60. Reason: 15 days left. | WORKING DEFAULT |
| DEC-10 | B0 tuning | Team | FA ≤ 5 % on train (benign + malicious cases only), then max recall; confirm on validation. B0b optional. | WORKING DEFAULT |
| DEC-11 | Hide `session_id`, `monitored_node`, `payment_status`, willingness from agents | Team | Approved. | WORKING DEFAULT |
| DEC-12 | Who is A/B/C/D; repo owner | Team | **A = Member A (this user).** Suggested for the rest: strongest Python coder → C (rules, verifier, coordinator: most logic); next → B (agents/Ollama); remaining → D (schemas, pipeline, metrics, README). Team may swap, but must record names here. | PARTLY CLOSED |
| DEC-13 | Meaning of `queue_drop_percent`; who produces `node_or_neighbor_query` | **Instructor** (+ train check by C) | Treat queue/link/mobility as `reported`; cap their claims at `moderate`. C checks the queue-drop vs loss relation on train. | WAITING (default in use) |
| DEC-14 | Reputation = weak evidence only; `use_history` ablation | Team | Approved. | WORKING DEFAULT |

### Draft questions to send the instructor
1. Which test files should count as the official held-out test (DEC-01)? Is evaluating on `case_heldout` (unseen scenarios) in addition to `medium_test` acceptable?
2. (Closed: the team uses Sunday 22 Nov. Optionally mention the weekday mismatch in the brief.)
3. May the saved traces, which contain evidence values from the dataset, be included in the submission (DEC-03)?
4. Is mapping the dataset's `uncertain_needs_more_evidence` class to our `inconclusive` outcome the intended reading (DEC-04)?
5. In `node_or_neighbor_query`, who reports the queue and link values, and what is `queue_drop_percent` a percentage of (DEC-13)?

## 5. Facts we verified vs things we still must check
**Verified (dataset):** file list and counts; record layout; label vocabulary and counts; leakage fields; evidence groups present/absent; missing-key counts; supplied splits and unseen scenarios in `case_heldout`/`hard_stress`; train-only signal checks.
**Not yet verified (owner):**
- Pydantic/Ollama behaviours: JSON-schema `format` output and token-count field names with the chosen model (B, M0).
- Whether model hardware is adequate (all, M0).
- Threshold values and whether each rule actually separates the classes on dev data (C, M4).
- `por_summary` added value beyond reputation (C).
- Session ID range (A, low priority).
- That any existing GitHub repository follows this structure (unknown; not inspected).

## 6. What has *not* been done (so nobody assumes it)
No code, no repo changes, no Ollama test, no thresholds chosen, no LLM results, no baseline results. The numbers in `DATASET_SCHEMA.md` §9 are dataset observations on train data, not system results.

## 7. Key risks (details in `IMPLEMENTATION_ROADMAP.md` §11)
Short calendar (15 days) · local-LLM speed/JSON reliability · unseen scenarios in `case_heldout` · uncertain meaning of queue/mobility fields · reputation shortcut · interface drift · beginner tooling friction · accidental test leakage.

## 8. Document map and consistency rules
| File | Purpose |
|---|---|
| `PROJECT_STATUS.md` | this tracker and decision register |
| `FINAL_ARCHITECTURE.md` | design, rules, agents, verifier, coordinator, evaluation protocol |
| `DATASET_SCHEMA.md` | verified dataset facts, field dictionary, label mapping, leakage |
| `IMPLEMENTATION_ROADMAP.md` | milestones, repo layout, GitHub workflow, setup |
| `TEAM_INTERFACES.md` | enums, IDs, JSON schemas, leakage contract, change process |
Terminology is fixed by `TEAM_INTERFACES.md` §2. If two documents disagree, the order of authority is: assignment → `DATASET_SCHEMA.md` (facts) → `TEAM_INTERFACES.md` (names/shapes) → `FINAL_ARCHITECTURE.md` → roadmap. Record the conflict here and fix the lower-authority file.

## 9. Change log
| Date | Change | By |
|---|---|---|
| 7 Nov 2026 | Initial handoff package created (v0.1). Calendar corrected: today is 7 Nov (an earlier message said 6 Nov). | planning handoff |
| 7 Nov 2026 | v0.2: deadline closed as Sun 22 Nov; Member A identified; working defaults adopted for DEC-01, 03–11, 13, 14; N lowered to 100; Member A personal plan added to roadmap §13. | planning handoff |
