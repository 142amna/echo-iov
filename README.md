# ECHO-IoV

ECHO-IoV is a Track 1 research prototype for evidence-based forwarding diagnosis in Internet of Vehicles networks. It classifies a case as `benign`, `malicious_consistent`, or `inconclusive`. Three agents analyze forwarding evidence (FAA), benign explanations (BNCA), and malicious patterns (MFAA). They can request role-permitted evidence and submit structured claims. A deterministic verifier checks those claims and a coordinator issues the diagnosis. FULL enables eligible cross-checks and the corroborated blackhole decision D7. A1 skips the cross-check phase and has D7 disabled. B2 generates claims directly from the rule catalog without a model.

## Installation and data

Use Python 3.12 on a CPU workstation. B2, local tests, and saved-trace review require no GPU or model service. A1 and FULL use hosted inference through OpenRouter and require network access, an API key, and credits. The provider runs the model remotely. The final artifacts do not record the evaluation host's CPU, RAM, or provider accelerator.

From the repository root on Windows PowerShell:

```powershell
py -3.12 -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.txt -r requirements-dev.txt
& $python scripts/run_diagnosis.py --help
```

Obtain the course-provided Monitoring-Dataset package and place its JSONL files under `data/raw/Monitoring-Dataset/`. For the commands below, place `medium_validation_sft.jsonl` there. An external location also works via `--dataset`; preserve the original basename because case IDs depend on it. The tracked split manifests in [data/splits](data/splits/) contain case IDs. Keep raw data, scoring records, new traces, and credentials local. The loader separates scoring labels from the evidence supplied to agents. See the [dataset schema](docs/DATASET_SCHEMA.md).

```powershell
$dataset = 'data/raw/Monitoring-Dataset/medium_validation_sft.jsonl'
$split = 'data/splits/medium_validation.json'
```

## Configuration and sample diagnosis

- [Thresholds](config/thresholds.yaml) contains the frozen training calibration. The standard configuration uses ID `stage4-finite-v1-4e8bf270ab69`. The additional FULL-only D7 rule has frozen cutoffs in the [rule catalog](src/echo_iov/rules/catalog.py).
- [Model](config/model.yaml) selects `openai/gpt-oss-120b` via OpenRouter with temperature 0.2, low reasoning effort, schema-constrained JSON, and a 2,000-token output limit. The runner records the requested seed and repetition.
- [Budgets](config/budgets.yaml) allow nine model requests per case including retries, one retry per call, two evidence-tool calls per agent, one configured FULL challenge round, and a 60-second model-request timeout. [Prompts](prompts/) define the role instructions.

Run one validation case locally with B2:

```powershell
& $python scripts/run_diagnosis.py --dataset $dataset --config B2 --limit 1 `
    --output-dir scratch/runs/readme-b2-smoke
```

For a paid FULL sample, copy [the environment template](.env.example) to `.env` if you do not already have one and fill in `OPENROUTER_API_KEY` locally. Both the environment opt-in and `--live` are required.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Set OPENROUTER_API_KEY in .env before running this block.
$env:ECHO_ALLOW_LIVE = '1'
& $python scripts/run_diagnosis.py --dataset $dataset --config FULL --limit 1 `
    --seed 1 --repetition 1 --live --output-dir scratch/runs/readme-full-smoke
Remove-Item Env:ECHO_ALLOW_LIVE
```

Use a fresh output directory under `scratch/` for each run. Exit code 0 indicates all cases completed, 1 indicates a case failure or missing requested ID, and 2 indicates a startup or configuration error. See the [runner guide](docs/DATA_TO_DIAGNOSIS_RUNNER.md) for the output schema.

## Re-run the supported validation configurations

These commands run all 1,000 `medium_validation` IDs through the shipped B2, A1, and FULL runners with the branch's checked-in configuration. A1 and FULL incur API charges. B2 is deterministic and needs one run.

```powershell
& $python scripts/run_diagnosis.py --dataset $dataset --case-ids $split `
    --config B2 --seed 1 --repetition 1 --output-dir scratch/runs/validation-b2-r1

$env:ECHO_ALLOW_LIVE = '1'
foreach ($config in @('A1', 'FULL')) {
    & $python scripts/run_diagnosis.py --dataset $dataset --case-ids $split `
        --config $config --seed 1 --repetition 1 --live `
        --output-dir "scratch/runs/validation-$config-r1"
}
Remove-Item Env:ECHO_ALLOW_LIVE
```

The branch includes tables for B0 (loss-threshold baseline), B1 (single-agent baseline), B2, A1, and FULL. The 1,000-attempt resource comparison and the **974 matched cases** are separate views of the validation evaluation. The matched table conditions on completion in all five configurations. The stochastic table reports three repetitions on 150 attempts per configuration and repetition. The original B0/B1 batch launchers, scoring and plotting scripts, full run manifests, and exact 150-case repetition selection are absent from this checkout. The commands above recreate the supported diagnosis runs. Exact reproduction of the entire published evaluation requires those additional artifacts.

### Recorded runtime

| Configuration | Completed / attempted | Mean runtime per case | Estimated API cost for the run |
| --- | ---: | ---: | ---: |
| B0 | 1,000 / 1,000 | 0.000 s (as reported) | $0 |
| B1 | 1,000 / 1,000 | 2.585 s | $0.1764 |
| B2 | 1,000 / 1,000 | 0.002 s | $0 |
| A1 | 983 / 1,000 | 12.014 s | $0.9151 |
| FULL | 990 / 1,000 | 16.644 s | $1.1616 |

For planning, the recorded means imply roughly 3 hours 20 minutes for 1,000 sequential A1 attempts and 4 hours 37 minutes for FULL, before any extra overhead. Actual runtime and billed cost depend on provider conditions. The [resource table](scratch/evaluation/resource-analysis/resource_metrics.csv) contains recorded tokens, calls, retries, runtimes, and cost estimates.

## Saved results and traces

| Artifact | What to inspect |
| --- | --- |
| [Matched metrics](scratch/evaluation/matched-comparison/matched_metrics.csv) and [case IDs](scratch/evaluation/matched-comparison/matched_case_ids.txt) | Accuracy, macro F1, malicious recall, and false accusations on 974 common completions |
| [Repetition metrics](scratch/evaluation/stochastic-comparison/repetition_metrics.csv) and [summary](scratch/evaluation/stochastic-comparison/stochastic_summary.csv) | Variation across the three stochastic repetitions |
| [Stratified metrics](scratch/evaluation/stratified-analysis/stratified_metrics.csv) | Results by scenario and other recorded strata |
| [Figures](scratch/evaluation/final-figures/) | Matched performance, stochastic macro F1, runtime, cost, and the FULL confusion matrix |
| [Benign diagnosis](scratch/evaluation/case-studies/benign_correct.json) | FULL issued D4 on a benign case |
| [Blackhole diagnosis](scratch/evaluation/case-studies/blackhole_correct.json) | FULL issued D7 on a true blackhole |
| [Missed selective forwarding](scratch/evaluation/case-studies/selective_forwarding_missed.json) | FULL issued D4 on a malicious case |

Open the three case-study JSON files to review the results without paid calls. Start with `result` for the diagnosis, decision row, uncertainty, and supporting IDs. Follow those IDs through `claims`, `verifier_results`, and `safe_evidence`, and use `events` and `phase_b_actions` to inspect the agent and tool activity. New runs write `traces.jsonl`, `predictions.jsonl`, `failures.jsonl`, `run_summary.json`, and `manifest.json` to their output directory.

## Limitations

- The reported comparison uses the supplied validation data. The tables do not establish performance on a separate held-out split or a deployed network. Matched-completion accuracy excludes execution failures. Review the resource table alongside the matched and repetition metrics.
- A1 and FULL differ in both Phase B and D7 on this branch. The comparison measures the combined effect of those changes and cannot attribute the difference to cross-checking alone.
- Loss, reported queue conditions, and watchdog agreement support a forwarding-pattern diagnosis. They cannot establish intent or identify which individual flows were selectively dropped. Missing or conflicting evidence can yield an inconclusive diagnosis.
- Live runs can vary despite a fixed seed. Invalid responses, timeouts, budget exhaustion, or service issues can prevent a diagnosis and are recorded separately from `inconclusive`. The configured model identifier does not pin the provider's hosted weights or routing.
