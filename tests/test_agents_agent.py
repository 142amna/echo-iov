"""Agent tests: FakeLLM + hand-written synthetic case only. No network, no dataset."""

import pytest

from echo_iov.agents.agent import Agent, CaseLedger
from echo_iov.agents.config import Budgets
from echo_iov.agents.llm_client import FakeLLM, LLMResponse
from echo_iov.agents.roles import ROLES
from echo_iov.evidence.tools import ToolBackend
from fixtures.replies import BNCA_LINK, E, claim, phase_a, phase_b
from echo_iov.agents.synthetic import CASE_ID, synthetic_full_evidence

BUDGETS = Budgets(max_llm_calls_per_case=9, max_tool_calls_per_agent=2,
                  max_retries_per_call=1, challenge_rounds=1, llm_timeout_s=60)
VERIFIED_BNCA = {**BNCA_LINK, "status": "accepted", "effective_strength": "moderate"}


def make_agent(name, replies, *, ledger=None, budgets=BUDGETS):
    full = synthetic_full_evidence()
    backend = ToolBackend(full, budget_per_agent=budgets.max_tool_calls_per_agent)
    ledger = ledger or CaseLedger(budgets.max_llm_calls_per_case)
    fake = FakeLLM(list(replies))
    agent = Agent(ROLES[name], llm=fake, backend=backend, budgets=budgets, ledger=ledger,
                  case_id=CASE_ID, window_duration_s=12, seed=1)
    return agent, fake, ledger, backend


# ---------------------------------------------------------------- Phase A
def test_faa_valid_observation():
    agent, fake, ledger, _ = make_agent("FAA", [phase_a("FAA", [claim("FAA", 1)])])
    res = agent.run_phase_a()
    assert res.ok and res.output.claims[0].rule_id == "R-F1"
    assert ledger.llm_calls == 1 and ledger.retries == 0
    assert fake.calls[0]["seed"] == 1


def test_citing_evidence_outside_view_is_rejected_after_retry():
    # MFAA cites a queue value it was never given (not in its default view).
    bad = claim("MFAA", 1, claim_type="malicious_pattern", hypothesis="malicious_consistent",
                cause="blackhole_pattern", basis="inferred", rule_id="R-M1",
                evidence_ids=[E("QUEUE.queue_drop_percent")])
    agent, _, ledger, _ = make_agent("MFAA", [phase_a("MFAA", [bad])] * 2)
    res = agent.run_phase_a()
    assert not res.ok and res.error["code"] == "schema_violation"
    assert "was not given to MFAA" in res.error["message"]
    assert ledger.llm_calls == 2 and ledger.retries == 1


def test_retry_with_reason_then_success():
    wrong_role = claim("FAA", 1, rule_id="R-B1")
    agent, fake, _, _ = make_agent("FAA", [phase_a("FAA", [wrong_role]),
                                           phase_a("FAA", [claim("FAA", 1)])])
    res = agent.run_phase_a()
    assert res.ok
    assert "Your reply was rejected" in fake.calls[1]["messages"][-1]["content"]


@pytest.mark.parametrize("change", [
    {"claim_type": "benign_explanation"},   # not an FAA claim type
    {"cause": "link_degradation"},          # not an FAA cause
    {"rule_id": "R-M1"},                    # not an FAA rule
])
def test_role_permissions_enforced(change):
    agent, _, _, _ = make_agent("FAA", [phase_a("FAA", [claim("FAA", 1, **change)])] * 2)
    assert agent.run_phase_a().error["code"] == "schema_violation"


def test_invalid_json_then_failure():
    agent, _, _, _ = make_agent("BNCA", ["not json", "{still not json"])
    res = agent.run_phase_a()
    assert res.error["code"] == "invalid_json"


def test_transport_error_is_retried_once():
    agent, _, ledger, _ = make_agent("BNCA", [LLMResponse("timeout"),
                                              phase_a("BNCA", [BNCA_LINK])])
    assert agent.run_phase_a().ok and ledger.retries == 1


def test_mfaa_request_goes_through_toolbackend_and_unlocks_ids():
    req = {"tool": "get_evidence_group", "args": {"group": "QUEUE", "detail": "summary"},
           "reason": "Check whether queue drops explain the loss."}
    final = claim("MFAA", 1, claim_type="evidence_gap", rule_id="R-M1",
                  evidence_ids=[E("QUEUE.queue_drop_percent")],
                  statement="Queue drop is now visible; link not checked.")
    agent, fake, ledger, backend = make_agent(
        "MFAA", [phase_a("MFAA", [], [req]), phase_a("MFAA", [final])])
    res = agent.run_phase_a()
    assert res.ok and res.output.claims[0].evidence_ids == [E("QUEUE.queue_drop_percent")]
    assert backend.calls_used("MFAA") == 1 and ledger.tool_calls == 1
    assert ledger.llm_calls == 2
    assert "queue_drop_percent" in fake.calls[1]["messages"][-1]["content"]


def test_denied_request_is_logged_not_granted():
    # BNCA may not request anything; HISTORY is never visible to BNCA.
    req = {"tool": "get_evidence_group", "args": {"group": "HISTORY", "detail": "summary"},
           "reason": "curious"}
    sneaky = {**BNCA_LINK, "evidence_ids": [E("HISTORY.historical_reputation_score")]}
    agent, _, ledger, backend = make_agent(
        "BNCA", [phase_a("BNCA", [], [req]), phase_a("BNCA", [sneaky]),
                 phase_a("BNCA", [sneaky])])
    res = agent.run_phase_a()
    assert backend.log[-1]["status"] == "denied"
    assert any(e["type"] == "tool_call" and e["status"] == "denied" for e in ledger.events)
    assert res.error["code"] == "schema_violation"


def test_unlisted_tool_denied_by_backend():
    req = {"tool": "evaluate_rule", "args": {"rule_id": "R-M1"}, "reason": "x"}
    agent, _, _, backend = make_agent("MFAA", [phase_a("MFAA", [], [req]),
                                               phase_a("MFAA", [])])
    assert agent.run_phase_a().ok
    assert backend.log[-1]["error_code"] == "tool_denied"


def test_second_request_round_not_allowed():
    req = {"tool": "get_evidence_group", "args": {"group": "LINK", "detail": "summary"},
           "reason": "r"}
    agent, _, _, _ = make_agent("MFAA", [phase_a("MFAA", [], [req])] * 3)
    res = agent.run_phase_a()
    assert res.error["code"] == "schema_violation"
    assert "evidence_requests must be []" in res.error["message"]


def test_case_llm_budget_enforced():
    ledger = CaseLedger(max_llm_calls=0)
    agent, _, _, _ = make_agent("FAA", [phase_a("FAA")], ledger=ledger)
    assert agent.run_phase_a().error["code"] == "budget_exceeded"


# ---------------------------------------------------------------- Phase B


def test_phase_b_no_action():
    agent, _, _, _ = make_agent("MFAA", [phase_b("MFAA")])
    assert agent.run_phase_b([VERIFIED_BNCA]).output.action == "no_action"


def test_phase_b_valid_challenge_logged():
    ch = {"challenge_id": f"{CASE_ID}:MFAA:ch1", "target_claim_id": BNCA_LINK["claim_id"],
          "dispute_type": "source_reliability", "disputed_rule": "R-B1",
          "evidence_ids": [E("DERIVED.rssi_down_mean")],   # cited by the shown claim
          "rationale": "Link evidence is reported by the node itself."}
    req = {"tool":"get_evidence_group", "args":{"group":"LINK","detail":"summary"}, "reason":"Check link"}
    agent, _, ledger, _ = make_agent("MFAA", [phase_a("MFAA", [], [req]),
                                            phase_a("MFAA", []),phase_b("MFAA", "challenge", ch)])
    assert agent.run_phase_a().ok  # value must be delivered, not just mentioned
    assert agent.run_phase_b([VERIFIED_BNCA]).ok
    assert ledger.counts()["challenges"] == 1


def test_phase_b_unknown_target_rejected():
    ch = {"challenge_id": f"{CASE_ID}:MFAA:ch1", "target_claim_id": f"{CASE_ID}:FAA:9",
          "dispute_type": "omitted_evidence", "disputed_rule": "R-F2",
          "evidence_ids": [], "rationale": "r"}
    agent, _, _, _ = make_agent("MFAA", [phase_b("MFAA", "challenge", ch)] * 2)
    assert agent.run_phase_b([VERIFIED_BNCA]).error["code"] == "schema_violation"


def test_phase_b_refuses_unverified_or_own_claims():
    agent, _, _, _ = make_agent("MFAA", [])
    with pytest.raises(ValueError):
        agent.run_phase_b([{**VERIFIED_BNCA, "status": "rejected"}])
    with pytest.raises(ValueError):
        agent.run_phase_b([{**VERIFIED_BNCA, "agent": "MFAA"}])
