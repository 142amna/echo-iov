# Evaluation — Known Issues and Test Status

## Test status

Full-suite run in the original merged project:
- 781 passed
- 8 failed
- 789 total

A missing `scratch/tmp/` directory caused one FileNotFoundError. After creating the directory, that specific test passed. The full suite has not yet been rerun after this environment correction; seven other failures remain identified.

## Unresolved failures

### 1. FULL decision-table inconsistencies (2 tests)

- `test_full_challenges_are_resolved_and_logged`
- `test_coordinator_matches_documented_decision_table[FULL]`

The coordinator can produce D7 / malicious_consistent in FULL where the test expects D4 / benign or agreement with A1. FULL includes additional coordinator logic, so the comparison is not a controlled challenge-only ablation.

### 2. Missing-evidence visibility and verifier contract (4 tests)

- `test_rule_blockers_are_nameable_by_the_owning_agent`
- `test_1_faa_prompt_compliant_r_f3_gap_is_accepted[own_missing_records]`
- `test_1_faa_prompt_compliant_r_f3_gap_is_accepted[empty_list]`
- `test_2_bnca_prompt_compliant_gap_for_missing_watchdog_count_is_accepted`

The verifier requires exact missing blockers while role-specific evidence views can hide the referenced source IDs. The FAA R-F3 visibility test identified 104 affected cases in its test dataset.

This is an implementation-contract inconsistency. It should not be resolved by exposing private evidence values or silently relaxing authorization checks.

### 3. Strength downgrade behavior (1 test)

- `test_9_confirmed_downgrade_lowers_one_level_as_documented`

A synthetic test expects a one-level downgrade from strong to moderate. The implementation applies the recomputed rule strength cap, yielding weak for the tested case.

The specification and implemented behavior require reconciliation.

## Resolved environment issue

- `test_8_runner_keeps_going_after_a_null_field_record`

The test initially failed because `scratch/tmp/` was missing. It passed individually after running:

```bash
mkdir -p scratch/tmp
```

## Evaluation reproducibility

The medium-test and held-out-test offline analysis scripts successfully ran using sanitized exported inputs. The printed metrics matched the original recorded summaries.

This does not establish that the seven unresolved tests pass.

## Recommended follow-up

Resolve specification/implementation disagreements on a separate reviewed change. If coordinator, verifier, evidence-visibility, or strength-resolution behavior changes, assess the need to rerun affected evaluations before comparing the updated implementation against the existing results.
