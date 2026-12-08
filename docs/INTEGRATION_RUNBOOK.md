# ECHO-IoV integration runbook

20 November 2026. Member B integration handoff on branch `benchmark/model-selection`
(base commit `6fbd31d`, uncommitted working-tree changes listed in section 8).
Everything below was executed; anything not executed is listed as unverified.

## 1. Pipeline (actual connections)

```
JSONL line ──parse_record (data/loader.py)──► safe case  (+ scoring record, discarded by the runner)
  └─prepare_case (agents/workflow.py): leakage check → build_case_evidence (evidence/store.py)
       → 29 EvidenceRecords per case, ids "<case_id>:<GROUP>.<field>"
  ├─B2:      RulesOnlyAdapter (rules_only.py) — catalog claims, all evidence visible
  └─A1/FULL: AgentLayer (agents/workflow.py)
       Phase A  FAA → BNCA → MFAA   view_for / ToolBackend (evidence/views.py, tools.py)
                                    prompts (prompts/*.md) → LLM → Pydantic contracts → role guard
                                    (one retry with structured feedback, 9 requests/case incl. retries)
       Verifier ClaimVerifier (claim_verification.py) re-evaluates every claim with the rule catalog
       Phase B  FULL only, agents that see other agents' accepted diagnostic claims
       Resolver ChallengeResolver (challenge_resolution.py); can only weaken claims
  └─Coordinator (coordinator.py): decision table D0–D6 → result
runner.py: dataset loop, outputs, manifest; scripts/run_diagnosis.py is the CLI entry point
```

One frozen `Thresholds` instance (config/thresholds.yaml) is shared by agents, verifier,
resolver and coordinator. Any agent or component failure gives `execution_failed` / D0.

## 2. Environment

- Python: the project virtualenv `.venv` (Python 3.11.9; pydantic, PyYAML, openai,
  python-dotenv, pytest). `requirements.txt` / `requirements-dev.txt` list the packages.
- Dataset: no built-in path. Pass `--dataset <file>` or set `ECHO_DATASET`. The
  validation file is `medium_validation_sft.jsonl` from the Monitoring-Dataset package.
  Tests look for it at `data/raw/Monitoring-Dataset/` (git-ignored); on this machine
  that folder is a junction to `D:\Monitoring-Dataset 2\Monitoring-Dataset`.
- Live model calls (A1/FULL): `OPENROUTER_API_KEY` in the git-ignored `.env`, plus both
  `--live` and `ECHO_ALLOW_LIVE=1`. Model settings: `config/model.yaml`
  (`openai/gpt-oss-120b`, temperature 0.2, low reasoning effort, JSON-schema output).
- Outputs must go under `scratch/` (git-ignored) and into a new directory.

## 3. Commands (PowerShell, repository root)

```powershell
# rules-only comparator, one case (no model, no key)
.venv\Scripts\python.exe scripts\run_diagnosis.py --dataset data\raw\Monitoring-Dataset\medium_validation_sft.jsonl `
  --config B2 --case-id c_fb3352bb5e --output-dir scratch\runs\demo-b2

# small batch: repeat --case-id, or --case-ids <file with {"case_ids": [...]}>, or --limit N
$env:ECHO_DATASET = 'data\raw\Monitoring-Dataset\medium_validation_sft.jsonl'
.venv\Scripts\python.exe scripts\run_diagnosis.py --config B2 --case-id c_fb3352bb5e --case-id c_228f18bf06 `
  --output-dir scratch\runs\demo-b2-batch

# full agent pipeline, live (costs money; about $0.001-0.004 per case observed)
$env:ECHO_ALLOW_LIVE = '1'
.venv\Scripts\python.exe scripts\run_diagnosis.py --config FULL --case-id c_fb3352bb5e --seed 1 `
  --model config\model.yaml --live --output-dir scratch\runs\demo-full
Remove-Item Env:ECHO_ALLOW_LIVE
```

`--config A1` runs the agents without Phase B. Exit codes: 0 all cases completed;
1 some case failed or a requested ID was missing; 2 start-up/configuration error.

## 4. Outputs

| File | Contents |
|---|---|
| `summary.txt` | Human-readable digest (also printed to stderr): counts, diagnoses, decision rows, requests, one line per case with error code |
| `run_summary.json` | Machine-readable counts, selected/missing IDs, state |
| `predictions.jsonl` | One flat row per case: status, diagnosis, decision_row, counts, tokens, error_code |
| `traces.jsonl` | Full trace: events (each LLM call; rejected attempts carry bounded structured `diagnostics`), claims, verifier results, challenges, result, safe evidence snapshot |
| `failures.jsonl` | Failed cases with stage and error code |
| `manifest.json` | Code/config/dataset hashes, model settings, environment |

Interpreting `result`: `diagnosis` is `benign`, `malicious_consistent` or `inconclusive`
(null on D0). `decision_row` names the decision-table row; `decision_basis` lists the
accepted claim IDs used, and `evidence_ids` the evidence behind them (all present in the
trace's `claims` and `safe_evidence`). D0 means a failure prevented a decision; the cause
is in `error.code` and in the failing `llm_call` event's `diagnostics`.

Example (origin: live FULL run `scratch/runs/b5-live-full-c_fb3352bb5e`, 20 Nov 2026,
real validation case, model `openai/gpt-oss-120b`; prediction row and abridged result):

```json
{"case_id": "c_fb3352bb5e", "config": "FULL", "status": "completed", "diagnosis": "benign",
 "decision_row": "D4", "llm_calls": 7, "retries": 0, "tool_calls": 2, "challenges": 0,
 "prompt_tokens": 30201, "completion_tokens": 3027, "runtime_s": 20.33, "error_code": null}
{"decision_basis": ["c_fb3352bb5e:BNCA:2"],
 "evidence_ids": ["c_fb3352bb5e:DERIVED.rssi_down_mean", "c_fb3352bb5e:DERIVED.rssi_up_mean"],
 "justification": "Verified link_degradation support; no moderate or strong malicious claim remains.",
 "strongest_alternative": {"hypothesis": "malicious_consistent", "best_claim_id": "c_fb3352bb5e:MFAA:1"},
 "uncertainty_reason": "none", "agent_disagreement": true}
```

## 5. Tests

```powershell
$env:TEMP='D:\Projects\echo-iov\scratch\tmp'; $env:TMP=$env:TEMP
.venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp=scratch\pytest-tmp\run -rfEs -q
```

Last full run: 751 passed, 5 failed (known, section 7), 0 skipped. Tests that need the
dataset skip without it. Integration coverage (scripted model, real validation data):
`test_b5_end_to_end.py` (batch through the runner, one injected failure, reconciliation,
CLI selection), `test_b2_realdata_pipeline.py` (FULL/A1 on real cases, D1/D3/D4/D6 rows
vs B2 and the documented table), `test_b2_realdata_views.py` (1,000 cases: views,
prompts, leakage), `test_b2_robustness.py` (malformed replies, exceptions, budget,
fences, nulls, access, challenges), `test_b3_prompt_guidance.py` (prompt guidance vs
verifier), `test_b4_diagnostics.py` (rejection diagnostics and redaction). Scripted
results prove integration only, not model reliability.

## 6. Live results (real model)

| Run | Result |
|---|---|
| FULL `c_fb3352bb5e` (final prompts) | completed D4 = B2; 7 requests, 0 retries; 6/6 expected claims accepted; Phase B ran for all three agents (no challenges) |
| FULL `c_228f18bf06` (missing watchdog reports) | completed D4 = B2; 9/9 requests (2 recovered retries: FAA output cut at 2,000 tokens, BNCA R-B5 missing strength); FAA R-F3 gap rejected (known D-1) |
| Earlier gate, previous prompt revision | A1 1/1, FULL 2/3; the FULL failure was BNCA omitting `rule_outcome` (now covered by contract-based retry feedback and a prompt example) |

Batch-3/4/5 live spend in total is about $0.03. Live samples are small: they show the
pipeline works end to end with the real model, not a reliability rate.

## 7. Known limitations and team dependencies

1. D-1/D-2 (Members A, C): FAA (R-F3, 10.4% of validation cases) and, latently, BNCA
   cannot name the missing source record that the verifier requires for an evidence-gap
   claim, because only MFAA receives missing ancestors (MFAA_DEPENDENCY_ACCESS.md:
   "Other roles are unchanged"). The claim is rejected; the case still completes and the
   diagnosis is unaffected. Fix needs an access-policy decision. 4 failing tests track it.
2. Challenge strength (Member C): FINAL_ARCHITECTURE 8.3 says "downgraded one level";
   the resolver caps to the rule's strength cap. 1 failing test tracks the mismatch. With
   correct initial verification no challenge can be confirmed (1,436 probes), so FULL and
   A1 reach the same diagnosis whenever Phase A succeeds.
3. Missing-input naming (Member C): the catalog names the derived figure for R-B1 but the
   source record elsewhere; prompts encode this and tests guard it.
4. `qo` = 0.614% (Member C's tie-break) is met by all 1,000 validation cases, so queue
   drop alone decides R-B2/R-B3.
5. Model reliability: retries are frequent; one case used all 9 requests. Output can hit
   `max_output_tokens` (2,000). Provider and served-model identity and cost are not
   recorded per request.
6. Documentation drift: reason codes, D3 family wording, V2 visibility wording and the
   request-budget wording in FINAL_ARCHITECTURE.md differ from the implementation.

## 8. Changes in this integration (uncommitted)

- `src/echo_iov/agents/llm_client.py`, `agent.py`: model-client exceptions are model
  failures with traces kept (D-3); bounded, allowlisted, redacted rejection diagnostics;
  retry feedback names the failed claim and the contract's allowed outcomes.
- `src/echo_iov/data/loader.py`: null source groups no longer crash ingestion (D-4).
- `src/echo_iov/runner.py`: `--case-id`, `ECHO_DATASET`, `summary.txt`.
- `prompts/phase_a.md`, `faa.md`, `bnca.md`, `mfaa.md`: citation, gap, observation and
  R-M3 guidance aligned with the verifier.
- Report: `docs/Member_B_AI_Agent_Layer_Final_Implementation.pdf`, built by
  `py -3.12 docs/report_src/build_member_b_final_report.py` (needs reportlab and Windows Segoe UI /
  Consolas fonts; same layout as the original report source in `echo-iov-reports/build_summary.py`).
- New tests: `tests/fixtures/b_realdata.py`, `tests/test_b2_*.py`, `test_b3_*.py`,
  `test_b4_*.py`, `test_b5_*.py`. No rules, thresholds, schemas, views, verifier,
  resolver or coordinator logic changed.
