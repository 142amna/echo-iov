# Data-to-diagnosis runner

16 November 2026. C-local integration revision `c-runner-v1`, implemented after
Stage 7 commit `9ab8be1a98f2d590ec979fc7e7da181ccea27c05`, with the approved
[MFAA dependency access](MFAA_DEPENDENCY_ACCESS.md) prerequisite. No shared schema
version or frozen experiment protocol is published by this runner.

## Responsibilities and paths

C now supplies the dataset loop, component assembly, local output contract,
prediction projection and trace persistence originally assigned to D. D retains
validation execution/assessment, scoring joins, metrics, experiment design, final
experiment execution and interpretation. B retains model selection/agent behavior.
A's loader, preparation, evidence and permission APIs remain authoritative.

- FULL: parse -> safe case -> prepare_case -> B workflow Phase A -> C verifier ->
  eligible Phase B challenges/resolution -> C coordinator.
- A1: identical Phase A, verification and coordination; Phase B/resolver skipped.
- B2: safe native evidence -> existing deterministic RulesOnlyAdapter -> same
  verifier/coordinator, no LLM/tools/challenges. This comparator is distinct from
  catalog observation R-B2 and retains isolated all-safe-evidence visibility.

One validated Thresholds instance is passed through each successful case. Existing
trusted turn ownership, initial delivery, reference boundaries, family accounting,
caps, retries and challenge limits remain in their authoritative components.
FULL rejects challenge_rounds=0. Existing total request budget includes retries;
the runner does not introduce a separate A1 budget or alter counting semantics.

## Commands

Run from echo-iov using an existing usable Python environment. No install is
performed automatically. The wrapper adds src to its import path.

```powershell
py -3.12 scripts/run_diagnosis.py --help
py -3.12 scripts/run_diagnosis.py --dataset '<path>/medium_validation_sft.jsonl' --config B2 --limit 1 --output-dir scratch/runs/my-b2-smoke
```

FULL/A1 use B's existing OpenRouter client/configuration. The current model file
is a configurable setting, not a declared benchmark winner. A live run requires
BOTH --live and ECHO_ALLOW_LIVE=1 plus the configured API key. These examples are
instructions for a separately authorized live run, not authorization or a record
that such a run occurred:

```powershell
$env:ECHO_ALLOW_LIVE = '1'
py -3.12 scripts/run_diagnosis.py --dataset '<path>/medium_validation_sft.jsonl' --config FULL --limit 1 --seed 1 --repetition 1 --model config/model.yaml --live --output-dir scratch/runs/my-full
Remove-Item Env:ECHO_ALLOW_LIVE
```

Use --config A1 for the ablation. --thresholds and --budgets accept existing config
files. --case-ids accepts A's JSON shape {"case_ids": [...]}; it cannot be combined
with --limit. Selection uses opaque IDs only, no labels or stratification. Without
either option the explicitly supplied file is processed in order. There is no
cross-configuration/repetition scheduler, sampling algorithm, scorer, B0/B1 runner,
calibration, automatic freeze or final-test execution in this implementation.

The library API is run_dataset(...), or diagnose_case(safe_case, config=...,
thresholds=t, budgets=b, llm=client). Scripted clients are explicitly injected by
tests only. No client/model/data fallback exists. Seeds/repetitions are explicit
records; the runner does not assume provider determinism or automatically cycle
the seeds listed in B's model configuration.

## Local output contract

All output directories must resolve below repository scratch/ and must be new.
Existing paths are refused. Evidence-bearing outputs remain ignored/private.

| File | Contents |
|---|---|
| manifest.json | Runner/config/repetition/seed; input basename/hash; selection; HEAD/branch/dirty state; source/prompt/config/script hashes including untracked source; environment/package versions; threshold/budget settings/hashes; model settings; manifest hash |
| configuration/thresholds.json | Exact existing frozen threshold artifact, including audit |
| configuration/budgets.json | Effective budgets |
| configuration/model.json | Effective live model configuration, null for B2/scripted injection |
| traces.jsonl | One local trace per attempted row: result, safe evidence snapshot, workflow artifacts and provenance link to manifest |
| predictions.jsonl | Flat section-12-compatible fields plus trace_id, seed, initial request/challenge counts |
| failures.jsonl | Failed trace/case ID, input line, stage and error |
| run_summary.json | Operational attempted/completed/failed counts, selected/missing IDs and completion state; no scientific metrics |

EvidenceRecord.to_dict, dataclasses and Pydantic dumps are serialized explicitly;
tuples become lists and sets become deterministically sorted lists. Nonfinite
numbers become {"invalid_numeric": "nan"/"inf"/"-inf"}, never null or standard
numeric values. This is an audit projection, not a supported native-evidence
replay format: inference always rebuilds A's native records. Unknown objects fail
persistence rather than using default=str.

Agent traces preserve existing events, counts, initial claims/results, final
verification/challenges, per-role delivery and shared references. B2 normalizes
its smaller local adapter output with zero counts/tokens and verifier/coordinator
events. Safe snapshots are private audit evidence, never delivered to agents.
No API keys, .env contents, original transcript or scoring records are saved.
Hosted model identity is its configured name/settings; immutable provider weights
are not available. Existing ledger totals may show zero when usage is unavailable;
raw request events retain nullable token usage. No monetary cost is inferred.

## Labels, failures and persistence

Only ingestion calls A's parse_record(line, original_file_basename), preserving
case IDs. Its scoring return is discarded before safe evidence preparation.
Diagnosis receives only the safe dict. Scoring joins happen later outside this
runner. A's parser still requires valid scoring fields to parse its original
envelope; an unknown label is an ingestion contract failure, never a runtime feature.

Ordinary rejected/unevaluable claims remain ordinary verifier results. Required
turn failures retain the workflow's D0/error/counts. Preparation failures get D0
schema_violation. Unexpected diagnosis exceptions get D0 verifier_error; unavailable
request counts are null rather than fabricated zero. The exception type is saved
without the raw exception body, which could contain sensitive input.

Malformed input with no trustworthy case ID is retained as case_id=null, with
line-based trace ID; no sample identity is invented. Duplicate selected IDs create
explicit ingestion failures with distinct trace IDs. D must account for ingestion
failures separately rather than silently dropping null/unjoinable or duplicate rows.
With ID selection, unparseable lines are still logged because membership cannot be
established safely. Missing requested IDs produce incomplete_selection. --limit
bounds attempted nonblank rows, including failures. Empty files have zero attempts.

Serialization is completed for both trace and prediction before either is written;
records are flushed as work progresses. Filesystem writes across separate files
are not transactional. Interruptions/write failures mark the summary incomplete
when it remains writable; hard termination can leave state=running. D should use
only reconciled complete outputs, inspect failure counts, and rerun into a new
directory after interruption. No resume/overwrite is attempted. CLI exit codes:
0 complete without failures; 1 case failures/incomplete selection; 2 startup or
reported persistence/configuration/dependency errors.

## Actual checks

Final available offline suite: **623 passed, 5 skipped, 2 deselected**, SDK module
excluded. Runner tests: **16 passed** within that suite. The five existing skips
require the absent repository-local dataset; two SDK-dependent tests are deselected.
Tests used approved normal temp access. Initial runner fixtures needed copied config
files and two scripted unavailable-model responses to match existing retry behavior;
these fixture failures were corrected. Stage 3, Stage 4 and original scripted agent
demos completed; git diff --check passed. Threshold artifact SHA256 remains
1d6ddb9407be77c17881569ca074dd6a572bc77f07f9b3658a8cbee3a0fca07e.

```powershell
py -3.12 -m pytest -q -p no:cacheprovider --ignore=tests/test_agents_llm_client.py -k 'not factory_builds_one_openrouter_client_offline and not live_without_key_gives_instructions_not_traceback' -rs
```

Tests use synthetic loader envelopes and explicitly scripted agents with real C
components. Coverage includes saved FULL/A1/B2 results, real challenge no-effect,
label changes not changing diagnosis, delivery/reference separation, model failure
and retry counts, ingestion/preparation errors, duplicates, selection/limits,
unknown serialization, nonfinite numbers, live opt-in and overwrite/privacy guards.
The broader existing suite retains threshold-instance/cap/challenge/access guards.
No scripted result establishes model accuracy or scientific FULL/A1 effectiveness.

One real smoke run: FIRST nonblank case of medium_validation_sft.jsonl, B2 only,
limit=1, no scoring. Saved privately under scratch/runs/task2-b2-wiring-smoke.
Case c_228f18bf06 completed at D4, 29 safe evidence records, zero LLM calls and
zero failures; saved JSON readback passed and trace ignore policy was checked.
This proves wiring only, not dataset-level validation or diagnostic correctness.
The manifest fingerprints the source state at that run, before later documentation
and trace-event finishing edits; it is not a final frozen code identity.

No live model/SDK call, software installation, calibration rerun, final-test data
access, scientific metrics, commit/push or teammate contact occurred. D's handoff
document/PDF is a separate task awaiting user approval.
