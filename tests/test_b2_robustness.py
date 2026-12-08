"""Batch 2 / section 3. Targeted negative and robustness tests for audit issues 1-10.

Each test states its expected behaviour from a document, not from the code:
  common.md / phase_a.md / phase_b.md   agent protocol (prompts/)
  FINAL_ARCHITECTURE.md                 D0 table, 8.3 challenge resolution
  TEAM_INTERFACES.md section 2          ErrorCode meanings
  DATASET_SCHEMA.md section 4           "Missing means key absent, null, or empty list"
REAL = validation records via parse_record; SYNTHETIC = test_stage4.fixture cases.
All model replies are scripted (FakeLLM); no network.
"""
import collections
import json
import uuid
from copy import deepcopy
from types import SimpleNamespace

import pytest

from fixtures.b_realdata import (DATA, THRESHOLDS, BUDGETS, STRENGTH, ROOT, PromptOracle, agent_of,
                                 is_phase_b, raw_lines, real_cases, write_result)
from test_stage4 import fixture
from test_stage5 import make_context, proposal
from test_stage6 import objection, resolve, stale
from echo_iov import runner
from echo_iov.agents.config import load_budgets, load_model_config
from echo_iov.agents.llm_client import FakeLLM, LLMResponse, OpenRouterClient
from echo_iov.agents.workflow import prepare_case, run_case
from echo_iov.challenge_resolution import ChallengeResolver, DISPUTES
from echo_iov.claim_verification import ClaimVerifier, _dependencies
from echo_iov.coordinator import Coordinator
from echo_iov.data.loader import parse_record
from echo_iov.evidence.views import view_for
from echo_iov.rules.catalog import Invocation
from echo_iov.rules.config import Thresholds
from echo_iov.rules.context import DecisionContext
from echo_iov.rules_only import RulesOnlyAdapter

real = pytest.mark.skipif(not DATA.exists(), reason="validation dataset not linked")
ACCEPTED = ("accepted", "accepted_downgraded")
ROLES = ("FAA", "BNCA", "MFAA")


class Faulty:
    """Scripted model: injected replies per (agent, phase), otherwise the prompt oracle."""

    def __init__(self, oracle, faults=None):
        self.oracle = oracle
        self.faults = {k: list(v) for k, v in (faults or {}).items()}

    def __call__(self, messages):
        queue = self.faults.get((agent_of(messages), "B" if is_phase_b(messages) else "A"))
        if queue:
            item = queue.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item(messages) if callable(item) else item
        return self.oracle(messages)


def diagnose(safe, config="A1", faults=None, thresholds=THRESHOLDS, oracle=None):
    case = prepare_case(safe)
    oracle = oracle or PromptOracle(case, thresholds)
    fake = FakeLLM([Faulty(oracle, faults)] * 15)
    trace = runner.diagnose_case(safe, config=config, thresholds=thresholds, budgets=BUDGETS, llm=fake, seed=1)
    return trace, fake


def synthetic_run(case, config, replies, t):
    return run_case(case, llm=FakeLLM(replies), verifier=ClaimVerifier(t), resolver=ChallengeResolver(t),
                    coordinator=Coordinator(t), budgets=BUDGETS, config=config, thresholds=t)


def turn(agent, cid, claims=(), requests=()):
    return json.dumps(dict(agent=agent, case_id=cid, evidence_requests=list(requests), claims=list(claims)))


def gap(cid, agent, rid, missing):
    return dict(claim_id=f"{cid}:{agent}:1", case_id=cid, agent=agent, claim_type="evidence_gap",
                hypothesis="none", cause="none", basis="observed", rule_id=rid, strength=None,
                rule_outcome=None, rule_variant=None, evidence_ids=[],
                statement="A required input is missing.",
                unevaluable_rules=[dict(rule_id=rid, missing_inputs=list(missing))])


def result_for(trace, claim_id):
    return next(r for c, r in zip(trace["initial_claims"], trace["initial_verifier_results"])
                if c["claim_id"] == claim_id)


@pytest.fixture(scope="module")
def sample():
    return real_cases(60) if DATA.exists() else []


@pytest.fixture(scope="module")
def missing_reports(sample):
    return next(s for s, _ in sample if prepare_case(s)["manifest"]["EXT_WATCHDOGS"] == "missing")


@pytest.fixture(scope="module")
def three_challenger_case(sample):
    """A REAL case with complete evidence where all three agents reach Phase B (7 calls)."""
    for s, _ in sample:
        case = prepare_case(s)
        if "missing" in case["manifest"].values():
            continue
        trace, _ = diagnose(s, "FULL")
        if trace["counts"]["llm_calls"] == 7:
            return s
    pytest.fail("no real case with three Phase B turns in the sample")


# ======================================================= 1. FAA missing watchdog reports
@real
@pytest.mark.parametrize("named", ["own_missing_records", "empty_list"])
def test_1_faa_prompt_compliant_r_f3_gap_is_accepted(missing_reports, named):
    """phase_a.md: missing_inputs may contain ONLY IDs copied from your evidence; if you
    cannot name the input, use []. A prompt-compliant gap must therefore be acceptable."""
    case = prepare_case(missing_reports)
    cid = case["case_id"]
    own_missing = sorted(r.evidence_id for r in view_for("FAA", case["evidence"])
                         if r.availability == "missing")
    assert own_missing, "precondition: FAA sees the missing independent-watchdog summaries"
    claim = gap(cid, "FAA", "R-F3", own_missing if named == "own_missing_records" else [])
    trace, _ = diagnose(missing_reports, faults={("FAA", "A"): [turn("FAA", cid, [claim])]})
    assert trace["result"]["status"] == "completed"
    r = result_for(trace, claim["claim_id"])
    assert r["status"] == "accepted", r["reasons"]


@real
def test_1_faa_citing_undelivered_blocker_is_refused_without_revealing_it(missing_reports):
    """common.md rule 1: cite only evidence you were given. The refusal for a real hidden
    ID must be indistinguishable from the refusal for an invented ID."""
    case = prepare_case(missing_reports)
    cid = case["case_id"]
    hidden = f"{cid}:EXT_WATCHDOGS.watchdog_reports"
    invented = f"{cid}:EXT_WATCHDOGS.no_such_field"
    assert hidden in {r.evidence_id for r in case["evidence"]}
    assert hidden not in {r.evidence_id for r in view_for("FAA", case["evidence"])}
    messages = {}
    for eid in (hidden, invented):
        bad = turn("FAA", cid, [gap(cid, "FAA", "R-F3", [eid])])
        trace, _ = diagnose(missing_reports, faults={("FAA", "A"): [bad, bad]})
        assert trace["result"]["decision_row"] == "D0"
        assert trace["result"]["error"]["code"] == "schema_violation"
        messages[eid] = trace["result"]["error"]["message"].replace(eid, "<ID>")
    assert messages[hidden] == messages[invented]


@real
def test_1_rules_only_comparator_accepts_the_same_gap(missing_reports):
    out = RulesOnlyAdapter(THRESHOLDS).run_case(prepare_case(missing_reports))
    gaps = [(c, r) for c, r in zip(out["claims"], out["verifier_results"])
            if c["rule_id"] == "R-F3" and c["claim_type"] == "evidence_gap"]
    assert gaps and all(r["status"] == "accepted" for _, r in gaps)


# ======================================================= 2. BNCA missing sources (SYNTHETIC)
def test_2_bnca_prompt_compliant_gap_for_missing_watchdog_count_is_accepted():
    t = Thresholds()
    case = fixture(rx=None)
    cid = case["case_id"]
    blockers = Invocation(DecisionContext(case, {}, t)).rule("R-B5")["blockers"]
    view = {r.evidence_id: r for r in view_for("BNCA", case["evidence"])}
    assert set(blockers) == {f"{cid}:WD_DIRECT.packets_overheard_received"}
    assert not set(blockers) & set(view)                      # precondition: not deliverable
    # The prompt-compliant choice: BNCA's own missing record that is derived from the blocker.
    own = [i for i, r in view.items() if r.availability == "missing" and set(r.derived_from) & set(blockers)]
    assert own == [f"{cid}:DERIVED.wd_loss_ratio"]
    claim = gap(cid, "BNCA", "R-B5", own)
    out = synthetic_run(case, "A1", [turn("FAA", cid), turn("BNCA", cid, [claim]), turn("MFAA", cid)], t)
    assert out["initial_verifier_results"][0]["status"] == "accepted", out["initial_verifier_results"][0]["reasons"]


def test_2_bnca_gap_with_delivered_blocker_is_accepted():
    t = Thresholds()
    case = fixture(q=None, p=50)
    cid = case["case_id"]
    blockers = Invocation(DecisionContext(case, {}, t)).rule("R-B2")["blockers"]
    assert set(blockers) == {f"{cid}:QUEUE.queue_occupancy_percent_samples"}
    claim = gap(cid, "BNCA", "R-B2", sorted(blockers))
    out = synthetic_run(case, "A1", [turn("FAA", cid), turn("BNCA", cid, [claim]), turn("MFAA", cid)], t)
    assert out["initial_verifier_results"][0]["status"] == "accepted", out["initial_verifier_results"][0]["reasons"]


def test_2_real_validation_data_never_hides_a_bnca_blocker():
    if not DATA.exists():
        pytest.skip("validation dataset not linked")
    hidden = collections.Counter()
    for safe, _ in real_cases():
        case = prepare_case(safe)
        inv = Invocation(DecisionContext(case, {}, THRESHOLDS))
        view = {r.evidence_id for r in view_for("BNCA", case["evidence"])}
        for rid in ("R-B1", "R-B2", "R-B3", "R-B4", "R-B5"):
            hidden[rid] += bool(set(inv.rule(rid)["blockers"]) - view)
    assert sum(hidden.values()) == 0, dict(hidden)


# ======================================================= 3. malformed responses (REAL)
@real
@pytest.mark.parametrize("label,bad,code", [
    ("json_array", "[]", "schema_violation"),
    ("json_null", "null", "schema_violation"),
    ("empty_text", "", "invalid_json"),
    ("missing_fields", '{"agent": "FAA"}', "schema_violation"),
    ("prose", "The node looks fine to me.", "invalid_json"),
])
def test_3_malformed_reply_is_retried_then_d0(sample, label, bad, code):
    safe = sample[1][0]
    once, fake1 = diagnose(safe, faults={("FAA", "A"): [bad]})
    assert once["result"]["status"] == "completed" and once["counts"]["retries"] == 1
    first = next(e for e in once["events"] if e["type"] == "llm_call")
    assert first["agent"] == "FAA" and first["status"] == code
    twice, _ = diagnose(safe, faults={("FAA", "A"): [bad, bad]})
    assert twice["result"]["decision_row"] == "D0" and twice["result"]["error"]["code"] == code
    assert twice["counts"]["llm_calls"] == 2


@real
@pytest.mark.parametrize("label", ["foreign_rule", "wrong_case", "wrong_cause", "forged_agent"])
def test_3_role_violations_are_refused(sample, label):
    safe = sample[1][0]
    cid = safe["case_id"]
    base = dict(claim_id=f"{cid}:FAA:1", case_id=cid, agent="FAA", claim_type="observation", hypothesis="none",
                cause="none", basis="observed", rule_id="R-F1", strength=None, rule_outcome="low",
                rule_variant=None, evidence_ids=[f"{cid}:DERIVED.wd_loss_ratio"], statement="s", unevaluable_rules=[])
    reply = {"foreign_rule": turn("FAA", cid, [{**base, "rule_id": "R-B2", "rule_outcome": "congestion_signs"}]),
             "wrong_case": turn("FAA", "c_0000000000"),
             "wrong_cause": turn("FAA", cid, [{**base, "claim_type": "malicious_pattern", "hypothesis": "malicious_consistent",
                                              "cause": "blackhole_pattern", "basis": "inferred", "strength": "strong",
                                              "rule_outcome": None, "rule_variant": "full", "rule_id": "R-M1"}]),
             "forged_agent": turn("MFAA", cid)}[label]
    trace, _ = diagnose(safe, faults={("FAA", "A"): [reply, reply]})
    assert trace["result"]["decision_row"] == "D0" and trace["result"]["error"]["code"] == "schema_violation"


# ======================================================= 4. unexpected exceptions
@pytest.fixture
def client_cfg(monkeypatch):
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    return load_model_config(), load_budgets()


class StubSDK:
    def __init__(self, result=None, error=None):
        self._result, self._error = result, error
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        if self._error:
            raise self._error
        return self._result


@pytest.mark.parametrize("label,sdk", [
    ("message_none", StubSDK(SimpleNamespace(choices=[SimpleNamespace(message=None)], usage=None))),
    ("non_sdk_exception", StubSDK(error=ValueError("undecodable provider body"))),
])
def test_4_client_returns_an_error_code_instead_of_raising(client_cfg, label, sdk):
    """llm_client.py: complete() returns LLMResponse whose status is an ErrorCode."""
    try:
        r = OpenRouterClient(*client_cfg, sdk=sdk).complete([], schema={}, schema_name="x", seed=None)
    except Exception as exc:  # noqa: BLE001 - the failure IS the finding
        pytest.fail(f"complete() raised {type(exc).__name__} instead of returning an ErrorCode")
    assert r.status in ("model_unavailable", "invalid_json", "timeout")


@real
def test_4_unexpected_model_exception_still_gives_d0(sample):
    # Persistent failure: the first attempt and its one retry both raise.
    trace, _ = diagnose(sample[1][0], faults={("BNCA", "A"): [RuntimeError("secret provider body")] * 2})
    assert trace["result"]["decision_row"] == "D0" and trace["result"]["diagnosis"] is None
    assert "secret" not in runner.encoded(trace)


@real
def test_4_unexpected_model_exception_is_attributed_and_traced(sample):
    """TEAM_INTERFACES 2: verifier_error is the verifier's code. A model-side exception
    should not be recorded as a verifier failure, and completed turns should stay traced."""
    trace, fake = diagnose(sample[1][0], faults={("BNCA", "A"): [RuntimeError("provider")] * 2})
    problems = []
    if trace["result"]["error"]["code"] == "verifier_error":
        problems.append("model exception recorded as verifier_error")
    if not any(e["type"] == "llm_call" for e in trace["events"]):
        problems.append(f"FAA's completed call lost from trace ({len(fake.calls)} calls made)")
    if trace["counts"]["llm_calls"] is None:
        problems.append("request count lost (null)")
    assert not problems, problems


@real
def test_4_phase_b_client_exception_is_a_model_failure(three_challenger_case):
    full, _ = diagnose(three_challenger_case, "FULL",
                       faults={("FAA", "B"): [RuntimeError("secret provider body")] * 2})
    assert full["result"]["decision_row"] == "D0"
    assert full["result"]["error"]["code"] == "model_unavailable"
    assert any(e["type"] == "llm_call" and e["phase"] == "A" for e in full["events"])
    assert full["counts"]["llm_calls"] is not None
    assert "secret" not in runner.encoded(full)


@real
def test_4_client_exception_then_valid_reply_is_retried_like_model_unavailable(sample):
    trace, _ = diagnose(sample[1][0], faults={("FAA", "A"): [RuntimeError("transient")]})
    assert trace["result"]["status"] == "completed" and trace["counts"]["retries"] == 1
    first = next(e for e in trace["events"] if e["type"] == "llm_call")
    assert first["agent"] == "FAA" and first["status"] == "model_unavailable"


def test_4_keyboard_interrupt_is_not_swallowed(client_cfg):
    with pytest.raises(KeyboardInterrupt):
        OpenRouterClient(*client_cfg, sdk=StubSDK(error=KeyboardInterrupt())).complete(
            [], schema={}, schema_name="x", seed=None)


def test_4_non_integer_usage_is_unknown_not_fatal(client_cfg):
    usage = SimpleNamespace(prompt_tokens="12", completion_tokens=None,
                            completion_tokens_details=SimpleNamespace(reasoning_tokens=1.5))
    reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"a": 1}'))], usage=usage)
    r = OpenRouterClient(*client_cfg, sdk=StubSDK(reply)).complete([], schema={}, schema_name="x", seed=None)
    assert r.status == "ok" and (r.prompt_tokens, r.completion_tokens, r.reasoning_tokens) == (None, None, None)


# ======================================================= 5. Phase B failure (REAL)
@real
def test_5_phase_b_failure_is_d0_and_a1_unaffected(three_challenger_case):
    full, _ = diagnose(three_challenger_case, "FULL", faults={("FAA", "B"): ["nope", "nope"]})
    assert full["result"]["decision_row"] == "D0" and full["result"]["error"]["code"] == "invalid_json"
    assert full["initial_claims"] and full["initial_verifier_results"]   # Phase A evidence retained
    a1, _ = diagnose(three_challenger_case, "A1")
    assert a1["result"]["status"] == "completed"


# ======================================================= 6. request budget (REAL)
@real
def test_6_budget_counts_retries_and_stops_at_nine(three_challenger_case):
    faults = {(a, "A"): ["bad"] for a in ROLES}
    full, fake = diagnose(three_challenger_case, "FULL", faults=faults)
    assert len(fake.calls) == full["counts"]["llm_calls"] == BUDGETS.max_llm_calls_per_case
    assert full["result"]["decision_row"] == "D0" and full["result"]["error"]["code"] == "budget_exceeded"
    a1, fake = diagnose(three_challenger_case, "A1", faults={(a, "A"): ["bad"] for a in ROLES})
    assert a1["result"]["status"] == "completed"
    assert a1["counts"]["retries"] == 3 and len(fake.calls) == a1["counts"]["llm_calls"] == 7


# ======================================================= 7. Markdown fences (REAL)
@real
def test_7_fenced_json_is_rejected_then_recovers(sample):
    safe = sample[1][0]
    oracle = PromptOracle(prepare_case(safe), THRESHOLDS)
    fenced = lambda m: "```json\n" + oracle(m) + "\n```"
    once, _ = diagnose(safe, faults={("FAA", "A"): [fenced]}, oracle=oracle)
    assert once["result"]["status"] == "completed" and once["counts"]["retries"] == 1
    assert [e["status"] for e in once["events"] if e["type"] == "llm_call"][0] == "invalid_json"
    oracle2 = PromptOracle(prepare_case(safe), THRESHOLDS)
    fenced2 = lambda m: "```json\n" + oracle2(m) + "\n```"
    twice, _ = diagnose(safe, faults={("FAA", "A"): [fenced2, fenced2]}, oracle=oracle2)
    assert twice["result"]["decision_row"] == "D0" and twice["result"]["error"]["code"] == "invalid_json"


# ======================================================= 8. null loader fields (REAL record, edited copy)
GROUP_PATHS = [("watchdog_direct_observation",), ("other_watchdog_query",), ("node_or_neighbor_query",),
               ("protocol_message",), ("blockchain_read",),
               ("node_or_neighbor_query", "monitored_node_report"),
               ("node_or_neighbor_query", "reported_link_quality_window"),
               ("protocol_message", "advertised_mobility_window")]


def nulled_line(path):
    record = json.loads(raw_lines(1)[0])
    evidence = json.loads(record["messages"][1]["content"])
    node = evidence["raw_sources"]
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = None
    record["messages"][1]["content"] = json.dumps(evidence)
    return json.dumps(record)


@real
@pytest.mark.parametrize("path", GROUP_PATHS, ids=[".".join(p) for p in GROUP_PATHS])
def test_8_null_source_becomes_missing_evidence(path):
    """DATASET_SCHEMA 4: missing = key absent, null, or empty list; never a crash."""
    safe, _ = parse_record(nulled_line(path), DATA.name)
    case = prepare_case(safe)
    assert len(case["evidence"]) == 29
    assert "missing" in case["manifest"].values()


@real
def test_8_real_validation_data_contains_no_null_source_groups():
    nulls = collections.Counter()
    for line in raw_lines():
        src = json.loads(json.loads(line)["messages"][1]["content"])["raw_sources"]
        for path in GROUP_PATHS:
            node = src
            for key in path:
                node = node.get(key) if isinstance(node, dict) else None
            nulls[".".join(path)] += node is None
    write_result("batch2_null_groups_real.json", dict(nulls))
    assert sum(nulls.values()) == 0, dict(nulls)


@real
def test_8_runner_keeps_going_after_a_null_field_record():
    data = ROOT / "scratch" / "tmp" / f"null-{uuid.uuid4().hex}.jsonl"
    lines = raw_lines(2)
    data.write_text("\n".join([lines[0], nulled_line(("protocol_message",)), lines[1]]) + "\n", encoding="utf-8")
    out = ROOT / "scratch" / "runs" / f"batch2-null-{uuid.uuid4().hex}"
    summary = runner.run_dataset(data, out)
    assert summary["attempted"] == 3 and summary["completed"] >= 2
    assert summary["completed"] + summary["ingestion_failed"] == 3


# ======================================================= 9. challenge strength
@pytest.fixture(scope="module")
def exhaustive():
    """Every structurally valid single challenge against every eligible REAL claim
    (first 20 validation cases, scripted A1 Phase A), resolved by the real resolver."""
    if not DATA.exists():
        pytest.skip("validation dataset not linked")
    outcomes, upgrades, total = collections.Counter(), [], 0
    resolver = ChallengeResolver(THRESHOLDS)
    for safe, _ in real_cases(20):
        case = prepare_case(safe)
        cid = case["case_id"]
        trace, _ = diagnose(safe, "A1")
        claims, results = trace["initial_claims"], trace["initial_verifier_results"]
        vis = {a: frozenset(v) for a, v in trace["phase_a_visible_ids"].items()}
        inv = Invocation(DecisionContext(case, {}, THRESHOLDS))
        targets = [(c, r) for c, r in zip(claims, results)
                   if c["claim_type"] in ("benign_explanation", "malicious_pattern")
                   and r["status"] in ACCEPTED and not r["duplicate_of"]]
        shown = {a: {c["claim_id"] for c, _ in targets if c["agent"] != a} for a in ROLES}
        for c, r in targets:
            for challenger in set(ROLES) - {c["agent"]}:
                for rule in sorted({c["rule_id"], *_dependencies(c["rule_id"])}):
                    rr = inv.rule(rule)
                    refs = (set(rr["required_evidence"]) | set(rr["blockers"]) | set(c["evidence_ids"])
                            | {e for p in rr["alternative_evidence"] for e in p})
                    usable = sorted(refs & vis[challenger])
                    candidates = [[e] for e in usable] + ([usable] if len(usable) > 1 else []) + [sorted(vis[challenger])]
                    for kind in sorted(DISPUTES):
                        for ids in candidates:
                            ch = dict(challenge_id=f"{cid}:{challenger}:ch1", agent=challenger,
                                      target_claim_id=c["claim_id"], dispute_type=kind, disputed_rule=rule,
                                      evidence_ids=ids, rationale="Exhaustive probe.")
                            out = resolver.resolve([ch], claims=claims, claim_results=deepcopy(results),
                                                   visible_ids=vis, case_evidence=case, submitting_agents=[challenger],
                                                   claim_submitting_agents=[x["agent"] for x in claims],
                                                   initial_visible_ids=vis, shown_claim_ids=shown,
                                                   thresholds=THRESHOLDS)
                            total += 1
                            outcomes[out[0]["challenge_outcome"]] += 1
                            before = {x["target_id"]: x for x in results}
                            for upd in out[1:]:
                                old = before[upd["target_id"]]
                                if (upd["effective_strength"] and old["effective_strength"] and
                                        STRENGTH[upd["effective_strength"]] > STRENGTH[old["effective_strength"]]):
                                    upgrades.append((cid, upd["target_id"]))
    summary = dict(total=total, outcomes=dict(outcomes), upgrades=upgrades)
    write_result("batch2_exhaustive_challenges.json", summary)
    return summary


def test_9_no_challenge_strengthens_a_real_claim(exhaustive):
    assert exhaustive["total"] > 1000
    assert not exhaustive["upgrades"]


def test_9_correctly_verified_real_claims_cannot_be_overturned(exhaustive):
    """8.3: confirmed only if cited stored evidence contradicts the target. Accepted claims
    were already re-evaluated on the same stored data, so no contradiction should exist."""
    confirmed = {k: v for k, v in exhaustive["outcomes"].items() if k.startswith("confirmed")}
    assert not confirmed, confirmed


def test_9_confirmed_downgrade_lowers_one_level_as_documented():
    """FINAL_ARCHITECTURE 8.3: 'the target is downgraded one level'. SYNTHETIC, with a
    deliberately stale strong initial result (only way to reach a confirmed downgrade)."""
    ctx = make_context(fixture(up=None))
    c = proposal(ctx, "R-M2")
    ch = objection(ctx, c, "omitted_evidence", owner="BNCA",
                   ids=c["evidence_ids"] + c["unevaluable_rules"][0]["missing_inputs"])
    out = resolve(ctx, [c], [ch], [stale(ctx, c)])
    assert out[0]["challenge_outcome"] == "confirmed_downgrade"
    assert out[1]["effective_strength"] == "moderate"   # strong -> one level


# ======================================================= 10. access violations and leakage (REAL)
@real
def test_10_citing_another_agents_evidence_is_refused_then_recovers(sample):
    safe = sample[1][0]
    cid = safe["case_id"]
    foreign = f"{cid}:DERIVED.queue_occ_mean"
    bad = turn("FAA", cid, [dict(claim_id=f"{cid}:FAA:1", case_id=cid, agent="FAA", claim_type="observation",
                                 hypothesis="none", cause="none", basis="observed", rule_id="R-F1", strength=None,
                                 rule_outcome="low", rule_variant=None, evidence_ids=[foreign], statement="s",
                                 unevaluable_rules=[])])
    trace, _ = diagnose(safe, faults={("FAA", "A"): [bad]})
    assert trace["result"]["status"] == "completed" and trace["counts"]["retries"] == 1
    assert foreign not in trace["phase_a_visible_ids"]["FAA"]
    assert all(foreign not in c["evidence_ids"] for c in trace["initial_claims"])


@real
@pytest.mark.parametrize("agent,request_", [
    ("BNCA", dict(tool="get_evidence_group", args=dict(group="HISTORY", detail="summary"), reason="r")),
    ("FAA", dict(tool="get_evidence_group", args=dict(group="QUEUE", detail="summary"), reason="r")),
    ("MFAA", dict(tool="evaluate_rule", args=dict(rule_id="R-M1"), reason="r")),
    ("MFAA", dict(tool="get_evidence_group", args=dict(group="MOBILITY", detail="series"), reason="r")),
])
def test_10_unpermitted_requests_are_denied_and_deliver_nothing(sample, agent, request_):
    safe = sample[1][0]
    case = prepare_case(safe)
    cid = case["case_id"]
    default = {r.evidence_id for r in view_for(agent, case["evidence"])}
    trace, _ = diagnose(safe, faults={(agent, "A"): [turn(agent, cid, requests=[request_])]},
                        oracle=PromptOracle(case, THRESHOLDS, mfaa_requests=()))
    assert trace["result"]["status"] == "completed"
    tools = [e for e in trace["events"] if e["type"] == "tool_call" and e["tool"] != "list_evidence"]
    assert [e["status"] for e in tools] == ["denied"]
    assert set(trace["phase_a_visible_ids"][agent]) == default


@real
@pytest.mark.parametrize("label", ["forbidden_key", "label_value"])
def test_10_leaked_labels_stop_the_case_before_any_model_call(sample, label):
    safe = deepcopy(sample[1][0])
    if label == "forbidden_key":
        safe["raw"]["ground_truth"] = "x"
    else:
        safe["raw"]["raw_sources"]["blockchain_read"]["historical_por_summary"] = "honest_normal"
    trace, fake = diagnose_unprepared(safe)
    assert trace["result"]["decision_row"] == "D0" and trace["failure_stage"] == "preparation"
    assert not fake.calls


def diagnose_unprepared(safe):
    fake = FakeLLM([])
    return runner.diagnose_case(safe, config="FULL", thresholds=THRESHOLDS, budgets=BUDGETS, llm=fake), fake


# ======================================================= decision rows not present in real data (SYNTHETIC)
@pytest.mark.parametrize("config", ["A1", "FULL"])
def test_d5_missing_evidence_row_through_agent_path(config):
    t = Thresholds()
    case = fixture(rx=0, fw=0, sent=None, delivered=None, up=None, down=None)
    expected = RulesOnlyAdapter(t).run_case(case)["result"]["decision_row"]
    assert expected == "D5"
    out = synthetic_run(case, config, [PromptOracle(case, t)] * 12, t)
    assert out["result"]["decision_row"] == "D5", out["result"]
