## Complete data-to-diagnosis runner (16 November 2026)

C now implements the approved dataset-to-saved-diagnosis plumbing for FULL, A1
and B2. See [runner usage, local output contract and limits](DATA_TO_DIAGNOSIS_RUNNER.md).
Entry point: `py -3.12 scripts/run_diagnosis.py --help`. D retains validation
execution/assessment, scoring, scientific metrics and final experiments. Final
available offline suite: 623 passed, 5 skipped, 2 deselected; SDK module excluded.
One first-case validation B2 smoke check passed (wiring only, no scoring).
Runner/MFAA edits remain local and uncommitted; Stage 7 is already pushed at
9ab8be1. Earlier D-runner-pending statements below describe historical scope.

## MFAA dependency access update (16 November 2026)

User-authorized access change after pushed Stage 7: MFAA now receives mobility
summaries and aggregate external counters by default, plus native missing/null
ancestors of its delivered summaries. LINK/QUEUE remain budgeted summary requests;
present raw series remain hidden. Verification and shared-reference boundaries are
unchanged. See [exact policy and tests](MFAA_DEPENDENCY_ACCESS.md). Older statements
about inaccessible mobility below describe the previous policy. Runner work is
still pending separate approval.

## Stage 7 current local integration (16 November 2026)

The real coordinator is `echo_iov.coordinator.Coordinator(t)`. Inject the identical
validated threshold instance into agents, ClaimVerifier, ChallengeResolver and
Coordinator. `run_case` now passes trusted positional `submitting_agents`, frozen
`initial_visible_ids`, independent `initial_verifier_results` and `thresholds` to
coordinator.coordinate. External coordinator adapters must accept these keywords.
The workflow also returns an independent `initial_claims` snapshot. Claim text is
never an authenticated owner. Final support is rechecked against initial delivery
and authoritative caps; challenge reductions remain effective and accounting is rebuilt.
The original DemoThresholds Stage 3 API delegates to its preserved demonstration.

D0-D6 are first-matching, with the detailed C Stage 2 key-rule/family/alternative
policy. Valid empty claims are D5/D6, not automatic failure. B2 is the rules-only
comparator, distinct from catalog R-B2. `RulesOnlyAdapter(t).run_case(prepared_case)`
in `echo_iov.rules_only` constructs deterministic specialist-shaped claims with
trusted catalog-derived owner slots, producer `stage7-rules-only`, separate all-safe-
evidence visibility and no challenges/model calls. It reuses the same verifier and
coordinator; LLM permissions remain unchanged. B2 has no agent disagreement.
D retains dataset runner, serialization, persisted traces, predictions and metrics.

Final available offline suite: 591 passed, 5 skipped, 2 deselected; SDK module excluded.
Stages 5-7 focused: 181 passed. Synthetic scripted tests connect real components,
including challenge repair and A1 bypass; no SDK/live-model effectiveness is claimed.
The B2 validation-dataset run/error review is explicitly deferred. Full team integration
and Stage 8 development/freeze remain pending. See the sibling
[Stage 7 record](../../member-c-docs/STAGE_7_IMPLEMENTATION.md), which is outside Git
and absent from a normal repository push. Earlier notices below are historical.

---

## Stage 6 current integration (15 November 2026)

The bounded resolver is `echo_iov.challenge_resolution.ChallengeResolver(t)`.
Use the **same threshold instance** for agents, ClaimVerifier and ChallengeResolver.
The resolver protocol now additionally requires trusted positional Phase B owners
(`submitting_agents`), Phase A owners (`claim_submitting_agents`), frozen
`initial_visible_ids`, actual challenger `visible_ids`, `shown_claim_ids` and
`thresholds`. The workflow supplies them independently of claim/challenge text.
External implementations of the previous protocol must accept these keywords.

Only other agents' accepted, nonduplicate diagnostic claims are Phase B targets;
observations/gaps are excluded. No targets means no Phase B request. This changes
the original scripted demo to six total requests, zero retries, one tool request
and one challenge (BNCA: no_targets). References still grant no evidence delivery.
The four challenge outcomes are confirmed_reject, confirmed_downgrade,
not_confirmed and invalid. A correct initial verifier commonly leaves no effect.

The workflow retains `initial_verifier_results` separately from final claim/challenge
`verifier_results`. Resolver deltas include strength-only and family-accounting
changes. Identical replays are idempotent; conflicting IDs/extra submissions are
invalid with a protocol issue. Caps merge absolutely, rejection wins and no claim
can be upgraded. A1 bypasses resolution. The full coordinator remains Stage 7;
scripted real-verifier/resolver integration still uses a MOCK coordinator.

Current available offline suite: 556 passed, 5 skipped, 2 deselected, SDK module
excluded; focused Stage 5/6: 146 passed. See the
[local Stage 6 record](../../member-c-docs/STAGE_6_IMPLEMENTATION.md).
The [repository snapshot](../member-c-docs/STAGE_6_IMPLEMENTATION.md) resolves after
the sibling-document copy step in the push guide. Earlier not-implemented notices
below are historical.

---

# AGENT_INTEGRATION.md — connecting the FAA / BNCA / MFAA agent layer

**Status:** agent layer tested with scripted replies and synthetic evidence. Stage 5 tests now connect the real catalog verifier with a MOCK coordinator. Real-data/model integration and the full resolver/coordinator remain pending.
**Contracts followed:** `TEAM_INTERFACES.md` schema_version 0.1 (sections 2, 3, 6, 7, 9, 10, 11).

**B-C integration update (15 November 2026):** local compatibility revision
`bc-claims-1` extends that draft with null observation/gap strength and structured
`rule_outcome`/`rule_variant`. Observations require a category for F1/F2/F3/B2;
diagnostic B5/M1/M2 require a named variant. BNCA observation is permitted only
for B2. Schema/prompt guards do not verify numerical truth. See
[`member-c-docs/B_C_COMPATIBILITY_STEP_1.md`](../../member-c-docs/B_C_COMPATIBILITY_STEP_1.md)
for exact shapes, tests and remaining compatibility work. The original B1-only
verifier does not accept extended model_dump dictionaries; a real connection still
requires Stage 5. No shared schemas.py version was published by this local update.

**Pre–Stage 5 compatibility complete:** prompts now include a whitelist projection
of frozen rule settings/units/config ID/history setting (no calibration audit or
private rule results). AgentLayer/Agent/run_case accept optional validated
`thresholds`; omission loads config/thresholds.yaml once per layer. The real verifier
adapter must use the same settings. `phase_a_visible_ids` preserves initial exposure;
shared_claim_ids/shared_reference_ids record Phase B references without expanding
visible evidence. Challenges must cite delivered evidence, otherwise no_action.
`llm_calls` now counts all actual requests including retries; initial_llm_calls and
retries partition that total, and the limit of 9 applies to total requests. This
changes the prior budget interpretation; no extra paid requests were made.

---

## Stage 5 verifier integration (15 November 2026)

The local catalog verifier is implemented in `echo_iov.claim_verification`.
Construct `ClaimVerifier(t)` and pass the **same** validated threshold instance
as `run_case(..., thresholds=t)`. The verifier protocol now receives positional
`submitting_agents` from trusted Phase A turn keys and the shared `thresholds`
instance. Claim text does not authenticate its sender. Initial verification still
uses `phase_a_visible_ids`; references in shared claims grant no evidence access.
External implementations of the older verifier protocol must accept these inputs.

The workflow rejects duplicate IDs before any ID-keyed reconstruction. The core
verifier returns ordered per-claim results, checks all eleven rules and structured
outcomes/variants, and marks duplicates, positive families and family representatives.
Rejected/unevaluable claims and observations/gaps cannot add diagnostic support.
Hidden MFAA dependency proofs remain unsupported under unchanged permissions.

The full challenge resolver/coordinator remain later-stage work. Existing demos
still explicitly use mock verification; scripted Stage 5 tests connect the real
verifier to B's workflow with a MOCK coordinator, not a completed FULL/A1 system.
See [Stage 5 record](../../member-c-docs/STAGE_5_IMPLEMENTATION.md) for API,
reproduction commands and limits. Earlier B1-only statements above are historical.

## 0. Quick start

Requires Python 3.11. Run every command from the project root.

**Windows (PowerShell)**
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r requirements-dev.txt

# Mock demo: no API key, no network, no cost. Output is SCRIPTED + SYNTHETIC.
python scripts/demo_agents.py
python scripts/demo_agents.py --phase-b

# Agent tests (mock only)
python -m pytest tests/test_agents_*.py
```

**macOS / Linux**
```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python scripts/demo_agents.py --phase-b
python -m pytest tests/test_agents_*.py
```

**Live demo (uses your own OpenRouter credits; synthetic case only)**

1. Copy the template and add your own key (never commit `.env`):
   `Copy-Item .env.example .env` (PowerShell) or `cp .env.example .env`, then edit `OPENROUTER_API_KEY=` in `.env`.
2. Opt in for this terminal session only, then run:

```powershell
$env:ECHO_ALLOW_LIVE = "1"
python scripts/demo_agents.py --live --agents FAA        # 1 call, smoke test
python scripts/demo_agents.py --live --phase-b           # all agents + Phase B
Remove-Item Env:ECHO_ALLOW_LIVE
```
```bash
ECHO_ALLOW_LIVE=1 python scripts/demo_agents.py --live --agents FAA
ECHO_ALLOW_LIVE=1 python scripts/demo_agents.py --live --phase-b
```

Without `ECHO_ALLOW_LIVE=1` the live demo refuses to start; without a key it stops with instructions. Budget per run (`config/budgets.yaml`): at most 9 total LLM requests including retries, with at most 1 retry per call subject to that total. Previously reported synthetic smoke-test cost was about US$0.002 for all three agents plus Phase B; no live cost was measured for these compatibility edits. Phase B in the demo uses **MOCK** verification, and the demo never produces a diagnosis.

---

## 1. What the agent layer does and does not do

| Does | Does not |
|---|---|
| Runs FAA, BNCA and MFAA on one case with one shared model (`openai/gpt-oss-120b` via OpenRouter, `config/model.yaml`) | Evaluate rules, verify claims, resolve challenges or produce a diagnosis |
| Gives each agent only its role view (`evidence/views.py`) plus evidence it was granted through `ToolBackend` | Read labels, scoring files or dataset paths (static test: `tests/test_agents_isolation.py`) |
| Validates every reply against the contract and the agent's permissions in Python | Substitute synthetic data when real input is missing |
| Reports per-agent outputs, errors, visible evidence IDs, counts and trace events | Treat supplied "verified" results as real; their source is always recorded |

## 2. Code map

| File | Purpose |
|---|---|
| `src/echo_iov/agents/workflow.py` | `prepare_case`, `AgentLayer` (`run_phase_a`, `run_phase_b`, `outputs`, `summary`), strict `run_case` |
| `src/echo_iov/agents/agent.py` | One `Agent` class; Python permission guard; retries; per-case call ledger |
| `src/echo_iov/agents/roles.py` | Role data: question, exact rule descriptions with policy parameter names, allowed claim types and causes; no private case rule evaluations |
| `src/echo_iov/agents/policy.py` | Whitelist public frozen settings/units/history/config ID; no audit or case-evidence payload |
| `src/echo_iov/agents/prompts.py`, `prompts/*.md` | Prompt rendering; every message passes `check_no_leakage` |
| `src/echo_iov/agents/contracts.py` | **Provisional** Pydantic copies of section 9; replace with the shared `schemas.py` when it exists |
| `src/echo_iov/agents/llm_client.py` | `make_openrouter_client()` (shared client), `OpenRouterClient`, `FakeLLM` |
| `src/echo_iov/agents/interfaces.py` | Protocols the deterministic components must satisfy |
| `src/echo_iov/agents/synthetic.py` | Synthetic case (`c_synth…` IDs) for demos/tests only |
| `config/model.yaml`, `config/budgets.yaml` | Model settings; per-case limits (9 LLM calls, 2 tool calls per agent, 1 retry) |
| `scripts/demo_agents.py` | Synthetic demo; scripted by default; `--live` needs `ECHO_ALLOW_LIVE=1` |

## 3. Input

```python
from echo_iov.data.loader import parse_record          # data side, outside the agent package
from echo_iov.agents.workflow import prepare_case, AgentLayer
from echo_iov.agents.llm_client import make_openrouter_client
from echo_iov.agents.config import load_budgets

agent_case, _scoring = parse_record(line, split_file)  # scoring record never reaches agents
case_evidence = prepare_case(agent_case)               # leakage check + build_case_evidence
layer = AgentLayer(case_evidence, llm=make_openrouter_client(), budgets=load_budgets(), seed=1)
```

- `prepare_case` accepts exactly the agent-side dict from `parse_record` (`case_id`, `window_duration_s`, `raw`), runs `check_no_leakage` on the input and on the built records, and returns `build_case_evidence()` output. Anything else raises `ValueError`; there is no fallback.
- `AgentLayer` accepts only `build_case_evidence()` output whose `evidence` items are `EvidenceRecord` objects of that case. JSON-serialised records (e.g. saved sample files) are rejected: rebuild them with `prepare_case`.
- Create one `AgentLayer` per case and repetition (it holds the call budget and tool budget).

## 4. Phase A output (no deterministic components needed)

```python
layer.run_phase_a()                  # all three agents; failures do not stop the others
layer.claims                         # section 9.2 Claim dicts from successful agents
layer.visible_ids()                  # {"FAA": frozenset(...), "BNCA": ..., "MFAA": ...}
layer.errors                         # {"MFAA:A": {"code": "invalid_json", "message": ...}}
layer.outputs()                      # per agent: phase_a / phase_b status + output, visible IDs
layer.summary()                      # all of the above + model settings, counts, tokens, events
```

Per agent, `outputs()[agent]["phase_a"]` is one of `{"status": "ok", "output": PhaseAOutput}`, `{"status": "failed", "error": {...}}` or `{"status": "not_run"}`. `run_phase_a(agents=("FAA",))` runs a subset; `stop_on_error=True` stops at the first failure (used by `run_case`).

**Visible evidence IDs (verifier check V2).** `visible_ids()[agent]` contains the
default view and granted tool-response records only. Phase B references do not add
IDs to this set. `phase_a_visible_ids` preserves the initial verification boundary;
shared claim/reference IDs are reported separately. The real verifier must still
check case, exposure, relevance and complete proof independently of agent guards.

**`unevaluable_rules[].missing_inputs`.** Each entry must be an evidence ID in the agent's visible set (the same rule as `evidence_ids`). Genuinely missing evidence still has a registry record (`availability: "missing"`), so it can be named; anything else, including invented IDs and real IDs outside the view, is rejected with one identical message that does not reveal whether a hidden ID exists. If an agent lists a record it holds with `availability: "present"`, the turn is **not** rejected but gets a `warnings` entry (also a `guard_warning` trace event), because the rule catalog also reports present-but-invalid inputs (`invalid_input`) in `missing_inputs`. Whether agents may report invalid inputs this way is an open contract question.

Error codes come from section 2 `ErrorCode`: `invalid_json`, `schema_violation` (contract or permission violation, after one retry), `timeout`, `model_unavailable`, `budget_exceeded`. Tool denials are logged as `tool_call` events with `error_code: tool_denied` and do not fail the turn.

## 5. Phase B (optional) with externally supplied verified results

```python
results = verifier.verify_claims(layer.claims, visible_ids=layer.phase_a_visible_ids,
                                 case_evidence=case_evidence,
                                 submitting_agents=layer.claim_senders,
                                 thresholds=layer.thresholds)        # section 10.1 dicts
challenges = layer.run_phase_b(results, verified_by=verifier.name)
layer.phase_b_actions()     # {"FAA": "no_action" | "challenge" | "no_targets" | "failed", ...}
```

- Each result needs `target_id`, `status`, `effective_strength`, `validated_evidence_ids`.
- An agent sees only the **other** agents' nonduplicate diagnostic claims with status `accepted` or `accepted_downgraded`, showing only `validated_evidence_ids`. An agent with nothing to see makes no LLM call (`no_targets`).
- One round only. `verified_by` is required and stored in `summary()["verified_by"]`, so mock-verified runs stay identifiable.
- Returned challenges are section 9.3 objects plus an `agent` key.

## 6. Interfaces the deterministic components must provide

Defined in `agents/interfaces.py`; all data are plain dicts in the section 9/10 shapes. Each implementation has a `name` attribute, recorded in `run_case(...)["components"]`.

| Interface | Call | Must return |
|---|---|---|
| `Verifier` | `verify_claims(claims, *, visible_ids, case_evidence, submitting_agents, thresholds)` | One VerifierResult per claim, **same order** (`target_type: "claim"`) |
| `ChallengeResolver` | `resolve(challenges, *, claims, claim_results, visible_ids, case_evidence, submitting_agents, claim_submitting_agents, initial_visible_ids, shown_claim_ids, thresholds)` | One VerifierResult per challenge (`target_type: "challenge"`, `challenge_outcome` set) plus a fresh result for each claim whose status, strength or accounting changed. Never raises a claim's strength. |
| `Coordinator` | `coordinate(claims, verifier_results, *, case_evidence, trace_id, execution_error=None)` | CoordinatorResult (section 10.2). With `execution_error`: `status: "execution_failed"`, `decision_row: "D0"`. |

`run_case(case_evidence, llm=..., verifier=..., resolver=..., coordinator=..., budgets=..., config="FULL"|"A1", repetition=1, seed=1)` wires everything with strict failure handling: any agent, verifier or resolver failure gives `execution_failed` (row D0), and the case is never dropped. `A1` skips Phase B; `FULL` requires a resolver.

## 7. Connecting the real deterministic components

The implemented verifier adapter is `echo_iov.claim_verification.ClaimVerifier`.
Load one validated configuration and inject that same instance into both the
adapter and agent layer:

```python
from echo_iov.claim_verification import ClaimVerifier
from echo_iov.rules.config import load_thresholds

t = load_thresholds('config/thresholds.yaml')
verifier = ClaimVerifier(t)
# Supply thresholds=t as well when calling run_case with this verifier.
```

`run_case` passes trusted Phase A turn owners as `submitting_agents`, initial
`phase_a_visible_ids` and its `thresholds` instance. The adapter verifies the
whole batch once and preserves input order. Do not derive trusted sender identity
by grouping claims on their own agent field. See the Stage 5 implementation record
for direct calls, proof/annotation semantics and result extensions.

The original per-role adapter sketch has been replaced: it could not authenticate
senders or perform whole-batch overlap accounting. Challenge resolution and full
coordination still need their own implementations; the Stage 3 coordinator remains
a bounded demonstration.

## 8. Known gaps and contract mismatches

| Item | Current status / remaining work |
|---|---|
| Full verifier | Implemented locally on integration/b-c; synthetic/scripted tests connect the real verifier to B's workflow. No main merge or real-model integration is claimed. |
| Challenge resolver | Implemented locally; trusted sender/delivery/configuration adapter and deterministic effects. Full coordinator/SDK integration still pending. |
| Full coordinator | Stage 7 remains; the Stage 3 coordinator lacks D1-D3. A complete A1 diagnosis still requires this work. |
| Shared schemas.py | Still absent; local agent contracts and verifier result extensions require D integration. |
| MFAA dependency access | Strict initial delivery checks remain; hidden proofs can be unevaluable. No access expansion is implemented. |
| Unevaluable annotations | Stage 5 checks precise authoritative blockers; false or inaccessible annotations cannot justify claims. |
| Queue naming/meaning | Code uses QUEUE.queue_drop_percent; source/denominator interpretation remains provisional. |
| Evidence gaps | Null strength, observed basis, exact delivered blockers, no diagnostic contribution. |
| Model/API plan | OpenRouter remains explicit; no live model/SDK integration or model benchmark was performed here. |
| evaluate_rule tool | Not implemented; requests remain denied. Verification uses private Python rule evaluation. |

## 9. Testing

All agent tests use `FakeLLM`, the synthetic case and mocks in `tests/fixtures/mocks.py` (names start with `MOCK-`). No network, no dataset.

```
.venv\Scripts\python.exe -m pytest tests/test_agents_*.py
.venv\Scripts\python.exe scripts/demo_agents.py --phase-b
```

Live model checks are a separate, explicitly approved step (`ECHO_ALLOW_LIVE=1`).
