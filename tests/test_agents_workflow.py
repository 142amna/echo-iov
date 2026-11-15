"""Workflow tests: FakeLLM, synthetic case and MOCK deterministic components only."""

import json

import pytest

from echo_iov.agents.config import Budgets
from echo_iov.agents.llm_client import FakeLLM
from echo_iov.agents.workflow import run_case
from fixtures.mocks import MockCoordinator, MockResolver, MockVerifier
from echo_iov.agents.synthetic import CASE_ID, synthetic_full_evidence
from fixtures.replies import BNCA_LINK, claim, phase_a, phase_b

BUDGETS = Budgets(max_llm_calls_per_case=9, max_tool_calls_per_agent=2,
                  max_retries_per_call=1, challenge_rounds=1, llm_timeout_s=60)
FAA_OBS = claim("FAA", 1)
A_REPLIES = [phase_a("FAA", [FAA_OBS]), phase_a("BNCA", [BNCA_LINK]), phase_a("MFAA", [])]


def run(replies, config="FULL", verifier=None, resolver=None):
    llm = FakeLLM(list(replies))
    verifier = verifier or MockVerifier()
    resolver = resolver if resolver is not None else MockResolver()
    coord = MockCoordinator()
    out = run_case(synthetic_full_evidence(), llm=llm, verifier=verifier,
                   resolver=resolver, coordinator=coord, budgets=BUDGETS,
                   config=config, repetition=1, seed=1)
    return out, llm, verifier, coord


def test_a1_runs_phase_a_only():
    out, llm, verifier, _ = run(A_REPLIES, config="A1")
    assert out["counts"]["llm_calls"] == 3 and len(llm.calls) == 3
    assert [c["claim_id"] for c in out["claims"]] == [FAA_OBS["claim_id"], BNCA_LINK["claim_id"]]
    assert out["phase_b_actions"] == {}
    # visible IDs handed to the verifier come from Python views, per agent
    vis = verifier.calls[0]["visible_ids"]
    assert f"{CASE_ID}:DERIVED.rssi_down_mean" in vis["BNCA"]
    assert f"{CASE_ID}:DERIVED.rssi_down_mean" not in vis["MFAA"]
    assert out["trace_id"] == f"{CASE_ID}:A1:r1"


def test_mock_components_are_labelled():
    out, *_ = run(A_REPLIES, config="A1")
    assert out["components"] == {"verifier": "MOCK-verifier", "resolver": "MOCK-resolver",
                                 "coordinator": "MOCK-coordinator"}
    assert "MOCK" in out["result"]["justification"]


def test_full_with_challenge_and_resolution():
    ch = {"challenge_id": f"{CASE_ID}:MFAA:ch1", "target_claim_id": BNCA_LINK["claim_id"],
          "dispute_type": "source_reliability", "disputed_rule": "R-B1",
          "evidence_ids": [f"{CASE_ID}:DERIVED.rssi_down_mean"],
          "rationale": "Only node-reported link data supports this."}
    replies = A_REPLIES + [phase_b("FAA"), phase_b("BNCA"), phase_b("MFAA", "challenge", ch)]
    out, llm, _, coord = run(replies, resolver=MockResolver("confirmed_downgrade"))
    assert out["counts"]["llm_calls"] == 6 and out["counts"]["challenges"] == 1
    assert out["phase_b_actions"] == {"FAA": "no_action", "BNCA": "no_action",
                                      "MFAA": "challenge"}
    bnca = next(r for r in out["verifier_results"] if r["target_id"] == BNCA_LINK["claim_id"])
    assert bnca["status"] == "accepted_downgraded"
    ev = next(e for e in out["events"] if e["type"] == "challenge")
    assert ev["outcome"] == "confirmed_downgrade"
    assert coord.calls[0]["results"] == out["verifier_results"]


def test_phase_b_shows_only_verified_claims_of_others():
    verifier = MockVerifier({BNCA_LINK["claim_id"]: "rejected"})
    # FAA sees nothing verified -> no call; BNCA sees FAA; MFAA sees FAA only.
    replies = A_REPLIES + [phase_b("BNCA"), phase_b("MFAA")]
    out, llm, _, _ = run(replies, verifier=verifier)
    assert out["phase_b_actions"] == {"FAA": "no_targets", "BNCA": "no_action",
                                      "MFAA": "no_action"}
    mfaa_prompt = llm.calls[-1]["messages"][-1]["content"]
    payload = json.loads(mfaa_prompt.split("Case data (JSON):\n", 1)[1])
    shown = payload["verified_claims_of_other_agents"]
    assert [c["claim_id"] for c in shown] == [FAA_OBS["claim_id"]]


def test_phase_a_failure_gives_execution_failed():
    out, _, verifier, coord = run(["garbage", "garbage"])
    assert out["result"]["status"] == "execution_failed"
    assert out["result"]["error"]["code"] == "invalid_json"
    assert verifier.calls == [] and coord.calls[0]["error"]["code"] == "invalid_json"


def test_verifier_exception_gives_verifier_error():
    out, *_ = run(A_REPLIES, config="A1", verifier=MockVerifier(raise_error=True))
    assert out["result"]["status"] == "execution_failed"
    assert out["result"]["error"]["code"] == "verifier_error"


def test_bad_verifier_output_rejected():
    class Short(MockVerifier):
        def verify_claims(self, claims, **kw):
            return super().verify_claims(claims, **kw)[:1]
    out, *_ = run(A_REPLIES, config="A1", verifier=Short())
    assert out["result"]["error"]["code"] == "verifier_error"


def test_unsupported_configs():
    with pytest.raises(ValueError):
        run(A_REPLIES, config="B1")
    with pytest.raises(ValueError):
        run_case(synthetic_full_evidence(), llm=FakeLLM([]), verifier=MockVerifier(),
                 resolver=None, coordinator=MockCoordinator(), budgets=BUDGETS)


def test_every_sent_message_passes_leakage_guard():
    from echo_iov.data.leakage_guard import check_no_leakage
    replies = A_REPLIES + [phase_b("FAA"), phase_b("BNCA"), phase_b("MFAA")]
    _, llm, _, _ = run(replies)
    for call in llm.calls:
        check_no_leakage(call["messages"])


def test_faa_prompt_never_contains_benign_or_history_evidence():
    _, llm, _, _ = run(A_REPLIES, config="A1")
    faa_text = llm.calls[0]["messages"][-1]["content"]
    payload = json.loads(faa_text.split("Case data (JSON):\n", 1)[1])
    fields = {e["field"] for e in payload["your_evidence"]}
    assert not fields & {"rssi_down_mean", "queue_drop_percent", "historical_reputation_score",
                         "speed_range"}
    assert "wd_loss_ratio" in fields
