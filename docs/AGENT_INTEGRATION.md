# AGENT_INTEGRATION.md — connecting the FAA / BNCA / MFAA agent layer

**Status:** agent layer complete and tested with scripted model replies, a synthetic case and mock deterministic components. Not yet run against real data, the real verifier/resolver/coordinator, or (beyond configuration) the live model.
**Contracts followed:** `TEAM_INTERFACES.md` schema_version 0.1 (sections 2, 3, 6, 7, 9, 10, 11).

---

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

Without `ECHO_ALLOW_LIVE=1` the live demo refuses to start; without a key it stops with instructions. Budget per run (`config/budgets.yaml`): at most 9 LLM calls, each with at most 1 retry. Measured cost on the synthetic case: about US$0.002 for all three agents plus Phase B. Phase B in the demo uses **MOCK** verification, and the demo never produces a diagnosis.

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
| `src/echo_iov/agents/roles.py` | Role data: question, rule descriptions (no thresholds, no outcomes), allowed claim types and causes |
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

**Visible evidence IDs (verifier check V2).** `visible_ids()[agent]` is exactly: the agent's default view (`views.view_for`) plus records returned by its granted `get_evidence_group` calls, plus (after Phase B) the evidence IDs cited in the verified claims it was shown. The guard already rejects any citation outside this set; the verifier should still check it.

**`unevaluable_rules[].missing_inputs`.** Each entry must be an evidence ID in the agent's visible set (the same rule as `evidence_ids`). Genuinely missing evidence still has a registry record (`availability: "missing"`), so it can be named; anything else, including invented IDs and real IDs outside the view, is rejected with one identical message that does not reveal whether a hidden ID exists. If an agent lists a record it holds with `availability: "present"`, the turn is **not** rejected but gets a `warnings` entry (also a `guard_warning` trace event), because the rule catalog also reports present-but-invalid inputs (`invalid_input`) in `missing_inputs`. Whether agents may report invalid inputs this way is an open contract question.

Error codes come from section 2 `ErrorCode`: `invalid_json`, `schema_violation` (contract or permission violation, after one retry), `timeout`, `model_unavailable`, `budget_exceeded`. Tool denials are logged as `tool_call` events with `error_code: tool_denied` and do not fail the turn.

## 5. Phase B (optional) with externally supplied verified results

```python
results = verifier.verify_claims(layer.claims, visible_ids=layer.visible_ids(),
                                 case_evidence=case_evidence)        # section 10.1 dicts
challenges = layer.run_phase_b(results, verified_by=verifier.name)
layer.phase_b_actions()     # {"FAA": "no_action" | "challenge" | "no_targets" | "failed", ...}
```

- Each result needs `target_id`, `status`, `effective_strength`, `validated_evidence_ids`.
- An agent sees only the **other** agents' claims with status `accepted` or `accepted_downgraded`, showing only `validated_evidence_ids`. An agent with nothing to see makes no LLM call (`no_targets`).
- One round only. `verified_by` is required and stored in `summary()["verified_by"]`, so mock-verified runs stay identifiable.
- Returned challenges are section 9.3 objects plus an `agent` key.

## 6. Interfaces the deterministic components must provide

Defined in `agents/interfaces.py`; all data are plain dicts in the section 9/10 shapes. Each implementation has a `name` attribute, recorded in `run_case(...)["components"]`.

| Interface | Call | Must return |
|---|---|---|
| `Verifier` | `verify_claims(claims, *, visible_ids, case_evidence)` | One VerifierResult per claim, **same order** (`target_type: "claim"`) |
| `ChallengeResolver` | `resolve(challenges, *, claims, claim_results, visible_ids, case_evidence)` | One VerifierResult per challenge (`target_type: "challenge"`, `challenge_outcome` set) plus a fresh result for each claim whose status changed. Never raises a claim's strength. |
| `Coordinator` | `coordinate(claims, verifier_results, *, case_evidence, trace_id, execution_error=None)` | CoordinatorResult (section 10.2). With `execution_error`: `status: "execution_failed"`, `decision_row: "D0"`. |

`run_case(case_evidence, llm=..., verifier=..., resolver=..., coordinator=..., budgets=..., config="FULL"|"A1", repetition=1, seed=1)` wires everything with strict failure handling: any agent, verifier or resolver failure gives `execution_failed` (row D0), and the case is never dropped. `A1` skips Phase B; `FULL` requires a resolver.

## 7. Connecting the real deterministic components

The rule catalog, verifier and coordinator currently use a different call shape (`DecisionContext(case, visible_ids, thresholds)`). Connect them with one adapter module; no agent code changes. Sketch:

```python
from echo_iov.rules.context import DecisionContext
from echo_iov.rules.config import load_thresholds
from echo_iov import verifier as real_verifier

class RealVerifier:
    name = "verifier"
    def __init__(self, thresholds_path="config/thresholds.yaml"):
        self.thresholds = load_thresholds(thresholds_path)
    def verify_claims(self, claims, *, visible_ids, case_evidence):
        ctx = DecisionContext(case_evidence, visible_ids, self.thresholds)
        out = []
        for agent in ("FAA", "BNCA", "MFAA"):            # verify per submitting agent,
            mine = [c for c in claims if c["agent"] == agent]
            out += real_verifier.verify_claims(mine, context=ctx, submitting_agent=agent)
        order = {c["claim_id"]: i for i, c in enumerate(claims)}
        return sorted(out, key=lambda r: order[r["target_id"]])   # keep claim order
```

Equivalent adapters wrap the challenge resolver (not yet written) and `coordinator.coordinate(claims, final_results, context=..., execution_error=...)`.

## 8. Known gaps and contract mismatches

| Item | Effect on agents | Needed from |
|---|---|---|
| Rules/verifier/coordinator not on `main` | Real end-to-end runs not possible yet | Merge of the rules branch |
| Verifier accepts only BNCA `R-B1` claims | All FAA/MFAA claims would be rejected | Full verifier |
| No challenge resolver | `FULL` cannot run for real; `A1` can | Resolver implementation |
| Coordinator lacks D1–D3 | No `malicious_consistent` outcome possible | Full coordinator |
| `schemas.py` missing | Agents use provisional `contracts.py` | Shared schema module |
| Verifier requires `unevaluable_rules == []`; section 9.2 example fills it | Agents may fill it (contract) and be rejected | Team decision |
| Docs say `queue_drop_pct`; code uses `queue_drop_percent` (group `QUEUE`) | Agents use the code's name | Docs update |
| `evidence_gap` claims: basis not specified in the contract | Prompts use `basis: "observed"` | Confirm with the verifier |
| Docs describe local Ollama and zero API cost | Model is OpenRouter; record token cost | Docs update |
| `evaluate_rule` listed in section 7 but not implemented | Requests for it are denied and logged | Intentionally not used |

## 9. Testing

All agent tests use `FakeLLM`, the synthetic case and mocks in `tests/fixtures/mocks.py` (names start with `MOCK-`). No network, no dataset.

```
.venv\Scripts\python.exe -m pytest tests/test_agents_*.py
.venv\Scripts\python.exe scripts/demo_agents.py --phase-b
```

Live model checks are a separate, explicitly approved step (`ECHO_ALLOW_LIVE=1`).
