# ECHO-IoV — Final Evaluation Results

This repository contains ECHO-IoV implementation code, evaluation scripts, and results for five configurations: B0, B1, B2, A1, and FULL.

## Independent test datasets

- Medium test: 1,000 cases
- Scenario held-out test: 500 cases
- Five configurations evaluated on both datasets
- Total: 7,500 prediction records

The evaluations have already been completed. The analysis scripts run offline and do not make LLM API calls.

## Medium-test results

| Config | Completed | Accuracy | Macro-F1 | Coverage | Decided accuracy |
|---|---|---|---|---|---|
| B0 | 1000/1000 | 67.60% | 47.98% | 100.00% | 67.60% |
| B1 | 999/1000 | 51.05% | 34.98% | 91.80% | 54.47% |
| B2 | 1000/1000 | 55.30% | 37.74% | 93.00% | 57.53% |
| A1 | 990/1000 | 39.70% | 31.04% | 55.30% | 56.60% |
| FULL | 996/1000 | 48.19% | 45.64% | 58.90% | 69.27% |

## Held-out-test results

| Config | Completed | Accuracy | Macro-F1 | Coverage | Decided accuracy |
|---|---|---|---|---|---|
| B0 | 500/500 | 55.20% | 40.35% | 100.00% | 55.20% |
| B1 | 500/500 | 47.80% | 32.90% | 90.40% | 50.44% |
| B2 | 500/500 | 47.80% | 33.53% | 91.00% | 49.89% |
| A1 | 496/500 | 37.50% | 29.64% | 54.20% | 50.18% |
| FULL | 481/500 | 40.12% | 37.95% | 52.60% | 57.79% |

## Metric definitions

- Accuracy and macro-F1 use completed predictions.
- Decision coverage is the number of completed, non-inconclusive decisions divided by all attempted cases.
- Decided accuracy is calculated only over completed, non-inconclusive decisions.
- False-accusation rate is the proportion of completed, ground-truth benign cases classified as malicious.
- Execution failures remain in the decision-coverage denominator.

## Reproduce the offline analyses

Install the project dependencies and run from the repository root in a suitable Python environment:

```bash
python -m pip install -r requirements.txt
python -m pip install numpy scikit-learn matplotlib

python evaluation/echo_final_test_analysis.py
python evaluation/echo_heldout_test_analysis.py
```

Required inputs:
- `data/processed/scoring_medium_test.jsonl`
- `data/processed/scoring_case_heldout_test.jsonl`
- `scratch/runs/<configuration>-<dataset>-r1/predictions.jsonl`
- FULL availability-only `traces.jsonl` files for each dataset

The exported scoring records contain case IDs and labels. Prediction records contain decision and resource metadata. Exported FULL traces contain only evidence field names and availability states, not raw values or agent conversations.

Outputs are generated in:
- `scratch/evaluation/medium-test-final/`
- `scratch/evaluation/heldout-test-final/`

These include confusion matrices, per-class metrics, matched-case comparisons, performance figures, and evidence-availability analyses.

## Findings and limitations

B0 achieved the highest overall accuracy and macro-F1 on both independent test sets, but its benign false-accusation rate was 28.09% on the held-out set.

FULL had higher decided-case accuracy than the other evaluated configurations, but lower decision coverage and some execution failures. Decided-case accuracy must not be interpreted as overall accuracy.

Independent watchdog availability was associated with differences in FULL malicious recall. This is an observational subgroup comparison, not a randomized causal experiment.

FULL includes additional D7 coordinator logic not present in A1. Therefore, differences between FULL and A1 cannot be attributed solely to cross-agent challenge resolution.

The sanitized inputs reproduce the reported offline metrics but do not provide raw telemetry or permit replaying original model interactions.

## Testing

The original project test run reported 781 passed and 8 failed out of 789 tests. One failure passed after creating the missing `scratch/tmp` directory. The seven remaining failing tests have not been resolved.

See `docs/EVALUATION_KNOWN_ISSUES.md` for details. Do not interpret the successful offline analyses as proof that the entire test suite passes.
