"""AgentLayer tests: runs WITHOUT verifier/resolver/coordinator.
FakeLLM, synthetic case and MOCK verified results only. No network, no dataset."""

import copy
import json

import pytest

from echo_iov.agents.config import Budgets
from echo_iov.agents.llm_client import FakeLLM, make_openrouter_client
from echo_iov.agents.synthetic import (
    CASE_ID, is_synthetic, synthetic_agent_case, synthetic_full_evidence,
)
from echo_iov.agents.workflow import AgentLayer, prepare_case
from echo_iov.data.leakage_guard import LeakageError
from fixtures.mocks import MockVerifier
from fixtures.replies import BNCA_LINK, E, claim, phase_a, phase_b

BUDGETS = Budgets(max_llm_calls_per_case=9, max_tool_calls_per_agent=2,
                  max_retries_per_call=1, challenge_rounds=1, llm_timeout_s=60)
FAA_OBS = claim("FAA", 1)
MFAA_REQ = {"tool": "get_evidence_group", "args": {"group": "LINK", "detail": "summary"},
            "reason": "Check whether a weak link explains the loss."}
MFAA_GAP = claim("MFAA", 1, claim_type="evidence_gap", rule_id="R-M2",
                 evidence_ids=[E("DERIVED.rssi_down_mean")],
                 statement="Link checked; queue and mobility not checked.")
A_REPLIES = [phase_a("FAA", [FAA_OBS]), phase_a("BNCA", [BNCA_LINK]),
             phase_a("MFAA", [], [MFAA_REQ]), phase_a("MFAA", [MFAA_GAP])]


def layer(replies):
    llm = FakeLLM(list(replies))
    return AgentLayer(synthetic_full_evidence(), llm=llm, budgets=BUDGETS, seed=1), llm


# ---------------------------------------------------------------- Phase A
def test_three_agents_run_without_deterministic_components():
    lay, llm = layer(A_REPLIES)
    lay.run_phase_a()
    out = lay.outputs()
    assert [out[a]["phase_a"]["status"] for a in ("FAA", "BNCA", "MFAA")] == ["ok"] * 3
    assert [c["claim_id"] for c in lay.claims] == [FAA_OBS["claim_id"], BNCA_LINK["claim_id"],
                                                    MFAA_GAP["claim_id"]]
    assert lay.errors == {}
    assert lay.ledger.counts()["llm_calls"] == 4 and lay.ledger.counts()["tool_calls"] == 1


def test_separate_visible_ids_per_agent():
    lay, _ = layer(A_REPLIES)
    lay.run_phase_a()
    vis = lay.visible_ids()
    assert E("DERIVED.rssi_down_mean") in vis["BNCA"]       # default view
    assert E("DERIVED.rssi_down_mean") in vis["MFAA"]       # granted by tool call
    assert E("DERIVED.rssi_down_mean") not in vis["FAA"]
    assert E("QUEUE.queue_drop_percent") not in vis["MFAA"]  # never requested
    assert E("HISTORY.historical_reputation_score") in vis["MFAA"]
    assert E("HISTORY.historical_reputation_score") not in vis["BNCA"]


def test_one_failure_keeps_other_outputs():
    replies = ["bad", "bad", phase_a("BNCA", [BNCA_LINK]), phase_a("MFAA")]
    lay, _ = layer(replies)
    lay.run_phase_a()
    out = lay.outputs()
    assert out["FAA"]["phase_a"]["status"] == "failed"
    assert out["BNCA"]["phase_a"]["status"] == "ok"
    assert lay.errors["FAA:A"]["code"] == "invalid_json"
    assert [c["claim_id"] for c in lay.claims] == [BNCA_LINK["claim_id"]]


def test_stop_on_error_saves_calls():
    lay, llm = layer(["bad", "bad"])
    lay.run_phase_a(stop_on_error=True)
    assert list(lay.phase_a) == ["FAA"] and len(llm.calls) == 2


def test_subset_of_agents_and_single_run():
    lay, llm = layer([phase_a("FAA", [FAA_OBS])])
    lay.run_phase_a(agents=("FAA",))
    assert len(llm.calls) == 1
    assert lay.outputs()["BNCA"]["phase_a"] == {"status": "not_run"}
    with pytest.raises(RuntimeError):
        lay.run_phase_a()
    with pytest.raises(ValueError):
        layer([])[0].run_phase_a(agents=("XYZ",))


def test_all_agents_share_one_client_and_model():
    lay, llm = layer(A_REPLIES)
    assert all(a.llm is llm for a in lay.agents.values())
    lay.run_phase_a()
    assert lay.summary()["model"]["name"] == "fake-llm"


# ---------------------------------------------------------------- Phase B
def _verified(lay, **status_by_claim):
    return MockVerifier(status_by_claim).verify_claims(
        lay.claims, visible_ids=lay.visible_ids(), case_evidence=lay.case_evidence)


def test_phase_b_with_supplied_verified_results():
    lay, llm = layer(A_REPLIES + [phase_b("FAA"), phase_b("BNCA"),
                                  phase_b("MFAA", "challenge", {
                                      "challenge_id": f"{CASE_ID}:MFAA:ch1",
                                      "target_claim_id": BNCA_LINK["claim_id"],
                                      "dispute_type": "source_reliability",
                                      "disputed_rule": "R-B1",
                                      "evidence_ids": [E("DERIVED.rssi_down_mean")],
                                      "rationale": "Only node-reported link data."})])
    lay.run_phase_a()
    challenges = lay.run_phase_b(_verified(lay), verified_by="MOCK-verifier")
    assert [c["challenge_id"] for c in challenges] == [f"{CASE_ID}:MFAA:ch1"]
    assert lay.phase_b_actions() == {"FAA": "no_action", "BNCA": "no_action",
                                     "MFAA": "challenge"}
    assert lay.summary()["verified_by"] == "MOCK-verifier"


def test_phase_b_shows_only_verified_claims_of_others():
    lay, llm = layer(A_REPLIES + [phase_b("BNCA"), phase_b("MFAA")])
    lay.run_phase_a()
    results = _verified(lay, **{BNCA_LINK["claim_id"]: "rejected",
                                MFAA_GAP["claim_id"]: "unevaluable"})
    lay.run_phase_b(results, verified_by="MOCK-verifier")
    assert lay.phase_b_actions()["FAA"] == "no_targets"
    shown = json.loads(llm.calls[-1]["messages"][-1]["content"]
                       .split("Case data (JSON):\n", 1)[1])["verified_claims_of_other_agents"]
    assert [c["claim_id"] for c in shown] == [FAA_OBS["claim_id"]]


def test_phase_b_input_checks():
    lay, _ = layer(A_REPLIES)
    with pytest.raises(RuntimeError):
        lay.run_phase_b([], verified_by="x")                 # before Phase A
    lay.run_phase_a()
    with pytest.raises(ValueError):
        lay.run_phase_b([], verified_by="")                  # source must be named
    with pytest.raises(ValueError):
        lay.run_phase_b([{"target_id": "c_other:FAA:1", "status": "accepted",
                          "effective_strength": "weak", "validated_evidence_ids": []}],
                        verified_by="x")                     # unknown claim
    with pytest.raises(ValueError):
        lay.run_phase_b([{"target_id": FAA_OBS["claim_id"]}], verified_by="x")  # keys


def test_phase_b_only_once():
    lay, _ = layer(A_REPLIES)
    lay.run_phase_a()
    lay.run_phase_b([], verified_by="MOCK-verifier")         # nothing verified: no calls
    assert lay.phase_b_actions() == {"FAA": "no_targets", "BNCA": "no_targets",
                                     "MFAA": "no_targets"}
    with pytest.raises(RuntimeError):
        lay.run_phase_b([], verified_by="MOCK-verifier")


# ---------------------------------------------------------------- input path
def test_prepare_case_requires_loader_shape():
    for bad in (None, {}, {"case_id": "c_x"}, {**synthetic_agent_case(), "extra": 1}):
        with pytest.raises(ValueError):
            prepare_case(bad)


def test_prepare_case_runs_leakage_guard():
    case = copy.deepcopy(synthetic_agent_case())
    case["raw"]["raw_sources"]["ground_truth"] = {"x": 1}
    with pytest.raises(LeakageError):
        prepare_case(case)


def test_layer_rejects_non_registry_evidence():
    full = synthetic_full_evidence()
    as_dicts = {**full, "evidence": [r.to_dict() for r in full["evidence"]]}
    with pytest.raises(ValueError):
        AgentLayer(as_dicts, llm=FakeLLM([]), budgets=BUDGETS)
    with pytest.raises(ValueError):
        AgentLayer(None, llm=FakeLLM([]), budgets=BUDGETS)


def test_synthetic_ids_are_marked():
    assert is_synthetic(CASE_ID)
    assert not is_synthetic("c_7f3a9b21c4")
    with pytest.raises(ValueError):
        synthetic_agent_case("c_7f3a9b21c4")


# ---------------------------------------------------------------- shared client
def test_factory_builds_one_openrouter_client_offline(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "placeholder-not-a-real-key")
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    client = make_openrouter_client()        # builds the SDK object; no request is sent
    assert client.describe()["name"] == "openai/gpt-oss-120b"
    assert str(client._sdk.base_url).rstrip("/") == "https://openrouter.ai/api/v1"
    lay = AgentLayer(synthetic_full_evidence(), llm=client, budgets=BUDGETS)
    assert {a.llm.model_name for a in lay.agents.values()} == {"openai/gpt-oss-120b"}
