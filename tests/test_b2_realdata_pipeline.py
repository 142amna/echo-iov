"""Batch 2 / section 2. REAL validation cases through FULL and A1 with real C components.

The model is SCRIPTED (PromptOracle): it reads only the prompts the agent layer sent
and cites only evidence delivered in them. Results say nothing about LLM quality.
Expected coordinator rows are recomputed from the documented decision table
(FINAL_ARCHITECTURE.md section 9), independently of coordinator._decide.
"""
import collections

import pytest

from fixtures.b_realdata import (DATA, THRESHOLDS, BUDGETS, STRENGTH, PromptOracle, oracle_replies,
                                 real_cases, hidden_values, write_result)
from echo_iov import runner
from echo_iov.agents.llm_client import FakeLLM
from echo_iov.agents.workflow import prepare_case
from echo_iov.rules.catalog import Invocation
from echo_iov.rules.context import DecisionContext
from echo_iov.rules_only import RulesOnlyAdapter

pytestmark = pytest.mark.skipif(not DATA.exists(), reason="validation dataset not linked")
N = 20
ACCEPTED = ("accepted", "accepted_downgraded")


@pytest.fixture(scope="module")
def runs():
    out = []
    for safe, scoring in real_cases(N):
        row = dict(case_id=safe["case_id"], secrets=hidden_values(scoring))
        case = prepare_case(safe)
        row["case"] = case
        for config in ("A1", "FULL"):
            oracle = PromptOracle(case, THRESHOLDS)
            fake = FakeLLM(oracle_replies(oracle))
            trace = runner.diagnose_case(safe, config=config, thresholds=THRESHOLDS, budgets=BUDGETS,
                                         llm=fake, seed=1)
            row[config] = dict(trace=trace, oracle=oracle, fake=fake)
        row["B2"] = RulesOnlyAdapter(THRESHOLDS).run_case(case)
        out.append(row)
    write_result("batch2_pipeline_summary.json", summarize(out))
    return out


def claim_results(trace):
    return [r for r in trace["verifier_results"] if r["target_type"] == "claim"]


def summarize(rows):
    s = {}
    for config in ("A1", "FULL"):
        t = [r[config]["trace"] for r in rows]
        s[config] = dict(
            status=dict(collections.Counter(x["result"]["status"] for x in t)),
            decision_row=dict(collections.Counter(x["result"]["decision_row"] for x in t)),
            diagnosis=dict(collections.Counter(str(x["result"]["diagnosis"]) for x in t)),
            claim_status=dict(collections.Counter(v["status"] for x in t for v in claim_results(x))),
            reasons=dict(collections.Counter(z for x in t for v in claim_results(x) for z in v["reasons"])),
            claims_by_rule=dict(collections.Counter(f"{c['rule_id']}:{c['claim_type']}" for x in t for c in x["initial_claims"])),
            llm_calls=dict(collections.Counter(x["counts"]["llm_calls"] for x in t)),
            tool_calls=dict(collections.Counter(x["counts"]["tool_calls"] for x in t)),
            challenges=sum(x["counts"]["challenges"] for x in t),
            challenge_outcomes=dict(collections.Counter(v.get("challenge_outcome") for x in t
                                                        for v in x["verifier_results"] if v["target_type"] == "challenge")),
            skipped=dict(collections.Counter(f"{a}:{rid}:{why}" for r in rows for a, rid, why in r[config]["oracle"].skipped)))
    s["B2"] = dict(decision_row=dict(collections.Counter(r["B2"]["result"]["decision_row"] for r in rows)),
                   claim_status=dict(collections.Counter(v["status"] for r in rows for v in r["B2"]["verifier_results"])))
    s["reference_mismatches"] = [dict(case=r["case_id"], config=c, documented=documented_row(r, c),
                                      actual=r[c]["trace"]["result"]["decision_row"])
                                 for r in rows for c in ("A1", "FULL")
                                 if documented_row(r, c) != r[c]["trace"]["result"]["decision_row"]]
    return s


def documented_row(row, config):
    """FINAL_ARCHITECTURE section 9, evaluated in order. 'Key rules' are not enumerated
    in the document; R-F1/R-F2/R-B1/R-B3/R-B4/R-M1/R-M2 (the rules the table names) are used."""
    trace = row[config]["trace"]
    if trace["result"]["status"] != "completed":
        return "D0"
    rules = Invocation(DecisionContext(row["case"], {}, THRESHOLDS))
    live = [(c, r) for c, r in zip(trace["initial_claims"], claim_results(trace))
            if r["status"] in ACCEPTED and not r.get("duplicate_of")]
    benign_strong = [c for c, r in live if c["claim_type"] == "benign_explanation"
                     and STRENGTH[r["effective_strength"]] >= 1]
    mal = [(c, r) for c, r in live if c["claim_type"] == "malicious_pattern"]
    mal_strong = [(c, r) for c, r in mal if r["effective_strength"] == "strong"]
    mal_moderate = [c for c, r in mal if STRENGTH[r["effective_strength"]] >= 1]
    if rules.rule("R-F3")["status"] == "does_not_hold" and mal_strong:
        return "D1"
    if mal_strong and benign_strong:
        return "D2"
    if any(c["rule_id"] in ("R-M1", "R-M2") and len(r["diagnostic_families"]) >= 2 for c, r in mal_strong) \
            and not benign_strong:
        return "D3"
    if benign_strong and not mal_moderate:
        return "D4"
    if any(rules.rule(k)["status"] == "not_evaluable" and rules.rule(k)["blockers"]
           for k in ("R-F1", "R-F2", "R-B1", "R-B3", "R-B4", "R-M1", "R-M2")):
        return "D5"
    return "D6"


# ------------------------------------------------------------------- tests
@pytest.mark.parametrize("config", ["A1", "FULL"])
def test_every_real_case_completes(runs, config):
    bad = [(r["case_id"], r[config]["trace"]["result"]["error"]) for r in runs
           if r[config]["trace"]["result"]["status"] != "completed"]
    assert not bad


@pytest.mark.parametrize("config", ["A1", "FULL"])
def test_scripted_agents_cite_only_delivered_evidence(runs, config):
    for r in runs:
        trace = r[config]["trace"]
        for entry in r[config]["oracle"].log:
            for c in entry["reply"].get("claims", []):
                ids = set(c["evidence_ids"]) | {i for u in c["unevaluable_rules"] for i in u["missing_inputs"]}
                assert ids <= set(entry["seen"])
                assert ids <= set(trace["phase_a_visible_ids"][entry["agent"]])
        reasons = {z for v in trace["verifier_results"] for z in v["reasons"]}
        assert not reasons & {"evidence_not_delivered", "annotation_not_delivered", "irrelevant_citation"}


@pytest.mark.parametrize("config", ["A1", "FULL"])
def test_expressible_claims_accepted_and_capped(runs, config):
    """Expected: every non-gap claim built from delivered proof is accepted; effective
    strength = min(request, rule cap); downgraded exactly when the request exceeds the cap."""
    for r in runs:
        trace = r[config]["trace"]
        inv = Invocation(DecisionContext(r["case"], {}, THRESHOLDS))
        for c, v in zip(trace["initial_claims"], trace["initial_verifier_results"]):
            if c["claim_type"] == "evidence_gap":
                continue
            assert v["status"] in ACCEPTED, (r["case_id"], c["rule_id"], v["reasons"])
            cap = inv.rule(c["rule_id"])["strength_cap"]
            if c["strength"] is None:
                assert v["effective_strength"] is None
            else:
                expect = min(c["strength"], cap, key=STRENGTH.get)
                assert v["effective_strength"] == expect
                assert (v["status"] == "accepted_downgraded") == (STRENGTH[cap] < STRENGTH[c["strength"]])


def test_gap_claims_with_nameable_blockers_are_accepted(runs):
    for r in runs:
        trace = r["A1"]["trace"]
        for c, v in zip(trace["initial_claims"], trace["initial_verifier_results"]):
            if c["claim_type"] != "evidence_gap":
                continue
            blockers = set(Invocation(DecisionContext(r["case"], {}, THRESHOLDS)).rule(c["rule_id"])["blockers"])
            named = {i for u in c["unevaluable_rules"] for i in u["missing_inputs"]}
            if named == blockers:
                assert v["status"] == "accepted", (r["case_id"], c["rule_id"], v["reasons"])


@pytest.mark.parametrize("config", ["A1", "FULL"])
def test_phases_run_in_documented_order_with_budgeted_calls(runs, config):
    for r in runs:
        trace, fake = r[config]["trace"], r[config]["fake"]
        ev = trace["events"]
        kinds = [e["type"] for e in ev]
        assert kinds[-1] == "coordinator" and kinds.count("coordinator") == 1
        a_calls = [e["agent"] for e in ev if e["type"] == "llm_call" and e["phase"] == "A"]
        assert a_calls == ["FAA", "BNCA", "MFAA", "MFAA"]          # MFAA request + revision
        first_verifier = kinds.index("verifier")
        assert all(i < first_verifier for i, e in enumerate(ev) if e["type"] == "llm_call" and e["phase"] == "A")
        b_calls = [i for i, e in enumerate(ev) if e["type"] == "llm_call" and e["phase"] == "B"]
        if config == "A1":
            assert not b_calls and trace["components"]["resolver"] is None
        else:
            assert all(i > first_verifier for i in b_calls)
            assert trace["components"]["resolver"] == "stage6-challenge-resolver"
        assert trace["counts"]["llm_calls"] == len(fake.calls) <= BUDGETS.max_llm_calls_per_case
        assert trace["counts"]["tool_calls"] == 2 and trace["counts"]["retries"] == 0
        assert trace["threshold_config_id"] == THRESHOLDS.config_id
        assert trace["components"]["verifier"] == "stage5-catalog-verifier"
        assert trace["components"]["coordinator"] == "stage7-coordinator"


def test_full_and_a1_share_phase_a_and_full_never_strengthens(runs):
    for r in runs:
        a1, full = r["A1"]["trace"], r["FULL"]["trace"]
        assert a1["initial_claims"] == full["initial_claims"]
        assert a1["initial_verifier_results"] == full["initial_verifier_results"]
        for before, after in zip(full["initial_verifier_results"], claim_results(full)):
            if before["effective_strength"] is not None and after["effective_strength"] is not None:
                assert STRENGTH[after["effective_strength"]] <= STRENGTH[before["effective_strength"]]
            if before["status"] not in ACCEPTED:
                assert after == before


def test_full_challenges_are_resolved_and_logged(runs):
    total = 0
    for r in runs:
        full = r["FULL"]["trace"]
        events = [e for e in full["events"] if e["type"] == "challenge"]
        results = {v["target_id"]: v for v in full["verifier_results"] if v["target_type"] == "challenge"}
        assert {e["challenge_id"] for e in events} == set(results)
        for e in events:
            assert e["outcome"] == results[e["challenge_id"]]["challenge_outcome"] is not None
        confirmed = [v for v in results.values() if v["challenge_outcome"].startswith("confirmed")]
        if not confirmed:
            assert full["result"]["diagnosis"] == r["A1"]["trace"]["result"]["diagnosis"]
            assert full["result"]["decision_row"] == r["A1"]["trace"]["result"]["decision_row"]
        total += len(events)
    assert total > 0, "scripted FULL run raised no challenges; resolver path not exercised"


@pytest.mark.parametrize("config", ["A1", "FULL"])
def test_coordinator_matches_documented_decision_table(runs, config):
    mismatches = [(r["case_id"], documented_row(r, config), r[config]["trace"]["result"]["decision_row"])
                  for r in runs if documented_row(r, config) != r[config]["trace"]["result"]["decision_row"]]
    assert not mismatches


def test_agent_paths_reach_the_rules_only_diagnosis(runs):
    """With correct claims restricted to each agent's delivery, the agent path should
    reach the same diagnosis as the all-visibility rules-only comparator."""
    diffs = [(r["case_id"], r["B2"]["result"]["decision_row"], r["A1"]["trace"]["result"]["decision_row"])
             for r in runs if r["B2"]["result"]["diagnosis"] != r["A1"]["trace"]["result"]["diagnosis"]]
    assert not diffs


@pytest.fixture(scope="module")
def row_coverage():
    """Scan ALL validation cases with B2 (no labels), then run up to 3 REAL cases per
    decision row through A1 and FULL with the scripted agents."""
    by_row = collections.defaultdict(list)
    for safe, scoring in real_cases():
        case = prepare_case(safe)
        by_row[RulesOnlyAdapter(THRESHOLDS).run_case(case)["result"]["decision_row"]].append((safe, case, scoring))
    picked = []
    for row_id, items in sorted(by_row.items()):
        for safe, case, scoring in items[:3]:
            row = dict(case_id=safe["case_id"], case=case, b2_row=row_id, secrets=hidden_values(scoring))
            for config in ("A1", "FULL"):
                oracle = PromptOracle(case, THRESHOLDS)
                fake = FakeLLM(oracle_replies(oracle))
                row[config] = dict(trace=runner.diagnose_case(safe, config=config, thresholds=THRESHOLDS,
                                                              budgets=BUDGETS, llm=fake, seed=1),
                                   oracle=oracle, fake=fake)
            picked.append(row)
    write_result("batch2_row_coverage.json", dict(
        b2_rows_all_1000={k: len(v) for k, v in sorted(by_row.items())},
        sampled=[dict(case=r["case_id"], b2=r["b2_row"], A1=r["A1"]["trace"]["result"]["decision_row"],
                      FULL=r["FULL"]["trace"]["result"]["decision_row"], documented_A1=documented_row(r, "A1"),
                      documented_FULL=documented_row(r, "FULL"),
                      rejected=[(c["rule_id"], v["reasons"]) for c, v in zip(r["A1"]["trace"]["initial_claims"],
                                r["A1"]["trace"]["initial_verifier_results"]) if v["status"] not in ACCEPTED])
                 for r in picked]))
    return picked


@pytest.mark.parametrize("config", ["A1", "FULL"])
def test_real_cases_for_every_reachable_row(row_coverage, config):
    rows = {r["b2_row"] for r in row_coverage}
    assert {"D3", "D4"} <= rows
    for r in row_coverage:
        trace = r[config]["trace"]
        assert trace["result"]["status"] == "completed", (r["case_id"], trace["result"]["error"])
        assert trace["result"]["decision_row"] == r["b2_row"], r["case_id"]
        assert trace["result"]["decision_row"] == documented_row(r, config), r["case_id"]


def test_no_hidden_value_in_any_prompt_sent(runs):
    for r in runs:
        for config in ("A1", "FULL"):
            for call in r[config]["fake"].calls:
                text = "\n".join(m["content"] for m in call["messages"])
                for name, value in r["secrets"].items():
                    assert value not in text, (r["case_id"], config, name)
