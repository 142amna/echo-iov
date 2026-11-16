# MFAA dependency evidence access

16 November 2026. User-authorized prerequisite to the data-to-diagnosis runner,
implemented on integration/b-c after Stage 7 HEAD
9ab8be1a98f2d590ec979fc7e7da181ccea27c05. This is a local integration policy
change, not a published team-wide schema revision or an A/B/D review sign-off.

MFAA needs evidence for benign dependency checks, not merely references to BNCA
claims. Previously it could retrieve LINK and QUEUE summaries but could never
receive mobility evidence required by R-M2. A third retrieval would also exceed
the existing two-call budget.

## Policy

- Add observed_route_change_count, speed_range and heading_change_max to MFAA's
  default view. Keep LINK and QUEUE as existing budgeted summary requests.
- Add upstream_sent_counter and downstream_received_counter to its default view
  so absent and zero external denominators can be cited explicitly for M1.
- Default and requested MFAA projections also deliver native missing ancestors
  behind selected records, only when availability=missing AND value=null.
  This includes missing raw series records, never present series values. IDs,
  provenance, lineage and missing reasons remain A's native records.
- Raw present mobility/link/queue series, local watchdog counts and watchdog
  reports remain private to MFAA. MOBILITY retrieval remains denied: its required
  summaries are already delivered by default. Other roles are unchanged.
- Ancestors are traversed with a visited set. No rule results, labels, inferred
  exclusions, new tools, budget increases or reference-only proofs are introduced.

All delivery flows through the existing ToolBackend/default view and Agent
visibility capture. Shared references still grant no measurement access. C's
verifier, resolver, coordinator, thresholds and family accounting are unchanged.
B2 continues using its isolated all-safe-evidence path. Stage 3 is unchanged.

Missing evidence does not exclude a benign cause. Existing degraded variants
retain moderate M1 / weak M2 caps; malformed or invalid present operands remain
subject to existing catalog semantics. This does not guarantee every invalid-data
gap can be expressed from summaries: present private source values stay private,
and unsupported citations must still fail rather than bypass verification.

## Validation

New tests use A's native preparation/backend and real C components with scripted
agents: FULL/A1 full M1/M2, absent/zero external M1, missing link/mobility/queue M2,
two-request budgets, missing-record delivery, leakage, denied series, hidden proof
and forged sender failures. Existing shared-reference, caps, challenge and B2 tests
remain in the regression suite.

Focused access/backend tests: 38 passed. Available offline suite: 607 passed,
5 skipped (absent repository-local dataset), 2 deselected; SDK module excluded.
The first sandbox run had two temporary-directory fixture PermissionErrors;
rerunning with approved ordinary temp access passed. No SDK/live-model coverage,
dataset validation, accuracy or challenge benefit is claimed.

Reproduce from echo-iov:

```powershell
py -3.12 -m pytest tests/test_mfaa_dependencies.py tests/test_views.py tests/test_tools.py -q -p no:cacheprovider
py -3.12 -m pytest -q -p no:cacheprovider --ignore=tests/test_agents_llm_client.py -k 'not factory_builds_one_openrouter_client_offline and not live_without_key_gives_instructions_not_traceback' -rs
```

The runner remains Task 2 and requires separate approval. No model selection,
calibration, final-test access, installation, commit, push or teammate contact.
