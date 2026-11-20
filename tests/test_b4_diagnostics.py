"""Batch 4: structured rejection diagnostics in agent.py (REAL case, scripted replies).

Expected behaviour (approved design): a rejected attempt's llm_call event carries a
bounded, allowlisted `diagnostics` list and an `error` text; the retry message names
the failed claim's rule context; nothing free-text, no raw reply, no provider message;
leakage/credential checks redact; successful calls keep their event shape; retry,
budget and fail-closed (D0) behaviour is unchanged.
"""
import json

import pytest

from fixtures.b_realdata import DATA, THRESHOLDS, PromptOracle, real_cases
from test_b2_robustness import diagnose, turn
from echo_iov import runner
from echo_iov.agents import agent as agent_mod
from echo_iov.agents.workflow import prepare_case
from echo_iov.data.leakage_guard import check_no_leakage

pytestmark = pytest.mark.skipif(not DATA.exists(), reason="validation dataset not linked")
OK_EVENT_KEYS = {"t", "type", "agent", "phase", "attempt", "duration_s", "prompt_tokens",
                 "completion_tokens", "reasoning_tokens", "status"}
SECRETS = ("SECRET-STATEMENT", "sk-or-v1-abcdef123456", "honest_normal", "Bearer xyz")


@pytest.fixture(scope="module")
def safe():
    by_id = {s["case_id"]: s for s, _ in real_cases(5)}
    return by_id["c_fb3352bb5e"]


def bnca_observation(cid, **kw):
    base = dict(claim_id=f"{cid}:BNCA:1", case_id=cid, agent="BNCA", claim_type="observation",
                hypothesis="none", cause="none", basis="observed", rule_id="R-B2", strength=None,
                rule_outcome="no_congestion_signs", rule_variant=None,
                evidence_ids=[f"{cid}:QUEUE.queue_drop_percent"], statement="Queue drop is low.",
                unevaluable_rules=[])
    return {**base, **kw}


def failed_events(trace, agent):
    return [e for e in trace["events"] if e["type"] == "llm_call" and e["agent"] == agent and e["status"] != "ok"]


def assert_safe(trace):
    text = runner.encoded(trace)
    for s in SECRETS:
        assert s not in text, s
    check_no_leakage(json.loads(text)["events"])


# ------------------------------------------------- valid / invalid observations
@pytest.mark.parametrize("outcome", ["no_congestion_signs", "congestion_signs"])
def test_valid_r_b2_observation_structures_pass_contract_and_guard(safe, outcome):
    cid = safe["case_id"]
    trace, _ = diagnose(safe, faults={("BNCA", "A"): [turn("BNCA", cid, [bnca_observation(cid, rule_outcome=outcome)])]})
    assert trace["result"]["status"] == "completed" and trace["counts"]["retries"] == 0
    r = next(r for c, r in zip(trace["initial_claims"], trace["initial_verifier_results"]) if c["rule_id"] == "R-B2")
    # the verifier still decides truth: only the case's actual outcome is accepted
    expected = "accepted" if outcome == "no_congestion_signs" else "rejected"
    assert r["status"] == expected, r["reasons"]


INVALID = {
    "observation_for_r_b1": (dict(rule_id="R-B1", rule_outcome="low"), "R-B1", "low"),
    "r_b2_null_outcome": (dict(rule_outcome=None), "R-B2", None),
    "r_b2_other_rules_outcome": (dict(rule_outcome="consistent"), "R-B2", "consistent"),
    "r_b2_diagnostic_variant": (dict(rule_variant="full"), "R-B2", "no_congestion_signs"),
    "r_b2_unknown_outcome": (dict(rule_outcome="blocked"), "R-B2", "<unrecognized>"),
}


@pytest.mark.parametrize("label", sorted(INVALID))
def test_invalid_bnca_observation_fails_closed_with_structured_diagnostics(safe, label):
    cid = safe["case_id"]
    change, rule, outcome = INVALID[label]
    bad = turn("BNCA", cid, [bnca_observation(cid, statement="SECRET-STATEMENT", **change)])
    trace, fake = diagnose(safe, faults={("BNCA", "A"): [bad, bad]})
    # fail-closed behaviour unchanged
    assert trace["result"]["decision_row"] == "D0" and trace["result"]["error"]["code"] == "schema_violation"
    assert trace["counts"]["llm_calls"] == len(fake.calls) == 3 and trace["counts"]["retries"] == 1
    events = failed_events(trace, "BNCA")
    assert [e["attempt"] for e in events] == [1, 2]
    for e in events:
        assert e["status"] == "schema_violation" and e["error"]
        d = next(x for x in e["diagnostics"] if x.get("claim_index") == 0)
        assert d["source"] == "schema" and d["loc"].startswith("claims.0")
        assert (d["rule_id"], d["claim_type"], d["rule_outcome"]) == (rule, "observation", outcome)
        assert d["evidence_ids"] == [f"{cid}:QUEUE.queue_drop_percent"] and d["undelivered_evidence_ids"] == []
    assert f"rule_id={rule}, claim_type=observation" in trace["result"]["error"]["message"]
    assert_safe(trace)


def test_retry_feedback_names_the_failed_claim_and_recovers(safe):
    cid = safe["case_id"]
    bad = turn("BNCA", cid, [bnca_observation(cid, rule_id="R-B1", rule_outcome="low")])
    trace, fake = diagnose(safe, faults={("BNCA", "A"): [bad]})
    assert trace["result"]["status"] == "completed" and trace["counts"]["retries"] == 1
    retry_call = [c for c in fake.calls if "You are BNCA" in c["messages"][0]["content"]][1]
    feedback = retry_call["messages"][-1]["content"]
    assert feedback.startswith("Your reply was rejected: ")
    assert "claims.0" in feedback and "[rule_id=R-B1, claim_type=observation, rule_outcome=low]" in feedback
    assert "(R-B1 is never an observation" in feedback


@pytest.mark.parametrize("change,expected", [
    ({"rule_outcome": None}, "(R-B2 observation: rule_outcome must be one of congestion_signs, no_congestion_signs)"),
    ("drop_key", "(R-B2 observation: the rule_outcome key is missing; rule_outcome must be one of "
                 "congestion_signs, no_congestion_signs)"),
])
def test_retry_feedback_lists_allowed_outcomes_from_the_contract(safe, change, expected):
    """The live BNCA failure: the R-B2 observation omits rule_outcome. The retry message
    states the contract (contracts.OBSERVATION_OUTCOMES) without weakening validation."""
    cid = safe["case_id"]
    claim = bnca_observation(cid)
    if change == "drop_key":
        del claim["rule_outcome"]
    else:
        claim.update(change)
    trace, fake = diagnose(safe, faults={("BNCA", "A"): [turn("BNCA", cid, [claim])]})
    assert trace["result"]["status"] == "completed" and trace["counts"]["retries"] == 1
    retry_call = [c for c in fake.calls if "You are BNCA" in c["messages"][0]["content"]][1]
    assert expected in retry_call["messages"][-1]["content"]
    first = failed_events(trace, "BNCA")[0]
    assert first["status"] == "schema_violation" and expected in first["error"]
    assert_safe(trace)


# ------------------------------------------------- fabricated IDs and guard path
def test_fabricated_missing_input_is_refused_and_recorded(safe):
    cid = safe["case_id"]
    fake_id = f"{cid}:LINK.summary"
    gap = dict(claim_id=f"{cid}:MFAA:1", case_id=cid, agent="MFAA", claim_type="evidence_gap",
               hypothesis="none", cause="none", basis="observed", rule_id="R-M1", strength=None,
               rule_outcome=None, rule_variant=None, evidence_ids=[], statement="SECRET-STATEMENT",
               unevaluable_rules=[dict(rule_id="R-M1", missing_inputs=[fake_id])])
    oracle = PromptOracle(prepare_case(safe), THRESHOLDS, mfaa_requests=())
    trace, _ = diagnose(safe, faults={("MFAA", "A"): [turn("MFAA", cid, [gap])] * 2}, oracle=oracle)
    assert trace["result"]["decision_row"] == "D0" and trace["result"]["error"]["code"] == "schema_violation"
    for e in failed_events(trace, "MFAA"):
        d = next(x for x in e["diagnostics"] if x.get("claim_index") == 0)
        assert d["source"] == "guard" and d["rule_id"] == "R-M1" and d["claim_type"] == "evidence_gap"
        assert d["undelivered_missing_inputs"] == [fake_id]
    assert_safe(trace)


def test_invalid_challenge_records_challenge_context(safe):
    """FULL Phase B: an invalid dispute_type is a schema failure with challenge context."""
    cid = safe["case_id"]
    bad = json.dumps(dict(agent="FAA", case_id=cid, action="challenge", challenge=dict(
        challenge_id=f"{cid}:FAA:ch1", target_claim_id=f"{cid}:BNCA:1", dispute_type="bogus",
        disputed_rule="R-B1", evidence_ids=[f"{cid}:DERIVED.wd_loss_ratio"], rationale="SECRET-STATEMENT")))
    trace, _ = diagnose(safe, "FULL", faults={("FAA", "B"): [bad, bad]})
    assert trace["result"]["decision_row"] == "D0" and trace["result"]["error"]["code"] == "schema_violation"
    events = [e for e in failed_events(trace, "FAA") if e["phase"] == "B"]
    assert len(events) == 2
    d = events[0]["diagnostics"][0]
    assert d["loc"].startswith("challenge") and d["dispute_type"] == "<unrecognized>"
    assert d["disputed_rule"] == "R-B1" and d["evidence_ids"] == [f"{cid}:DERIVED.wd_loss_ratio"]
    assert_safe(trace)


# ------------------------------------------------- redaction and bounds
def test_unrecognized_oversized_and_malformed_values_are_marked_not_echoed(safe):
    cid = safe["case_id"]
    weird = bnca_observation(cid, rule_id="R-ZZ" + "x" * 500, claim_type=12345, rule_outcome=["a"] * 50,
                             evidence_ids=["not an id " * 40, 7] + [f"{cid}:DERIVED.x{i}" for i in range(30)],
                             statement="SECRET-STATEMENT")
    weird["unexpected_" + "k" * 200] = "SECRET-STATEMENT"
    trace, _ = diagnose(safe, faults={("BNCA", "A"): [turn("BNCA", cid, [weird])] * 2})
    assert trace["result"]["decision_row"] == "D0"
    for e in failed_events(trace, "BNCA"):
        for d in e["diagnostics"]:
            for v in d.values():
                if isinstance(v, str):
                    assert len(v) <= 240
                if isinstance(v, list):
                    assert len(v) <= agent_mod.MAX_IDS
            if d.get("claim_index") == 0:
                assert d["rule_id"] == "<unrecognized>" and d["claim_type"] == "<unrecognized>"
                assert d["rule_outcome"] == "<unrecognized>" and d["malformed_evidence_ids"] == 2
        assert len(e["diagnostics"]) <= agent_mod.MAX_DIAGNOSTICS
        assert all("k" * 50 not in d["loc"] for d in e["diagnostics"])
    assert_safe(trace)


def test_label_and_credential_text_is_redacted():
    assert agent_mod._safe_text("token sk-or-v1-abcdef123456") == agent_mod.REDACTED
    assert agent_mod._safe_text("Authorization: Bearer abc") == agent_mod.REDACTED
    assert agent_mod._safe_text("label honest_normal here") == agent_mod.REDACTED
    assert agent_mod._safe_text("x" * 1000) == "x" * agent_mod.MAX_TEXT
    assert agent_mod._scrub([{"error": "malicious_blackhole"}]) == [{"redacted": True}]
    assert agent_mod._scrub([{"ids": ["c_0000000000:WD_DIRECT.honest_normal"]}]) == [{"redacted": True}]
    assert agent_mod._enum("rule_outcome", "honest_normal") == agent_mod.UNRECOGNIZED


def test_label_shaped_evidence_id_in_a_reply_is_redacted_end_to_end(safe):
    cid = safe["case_id"]
    bad = turn("BNCA", cid, [bnca_observation(cid, rule_outcome=None,
                                              evidence_ids=[f"{cid}:WD_DIRECT.honest_normal"])])
    trace, _ = diagnose(safe, faults={("BNCA", "A"): [bad, bad]})
    for e in failed_events(trace, "BNCA"):
        assert e["diagnostics"] == [{"redacted": True}]
    assert "honest_normal" not in runner.encoded(trace["events"])


# ------------------------------------------------- unchanged success path
@pytest.mark.parametrize("config", ["A1", "FULL"])
def test_successful_calls_keep_their_event_shape(safe, config):
    trace, _ = diagnose(safe, config)
    assert trace["result"]["status"] == "completed"
    calls = [e for e in trace["events"] if e["type"] == "llm_call"]
    assert calls and all(set(e) == OK_EVENT_KEYS for e in calls)


def test_model_unavailable_records_type_only(safe):
    trace, _ = diagnose(safe, faults={("FAA", "A"): [RuntimeError("provider said SECRET-STATEMENT")] * 2})
    events = failed_events(trace, "FAA")
    assert [e["status"] for e in events] == ["model_unavailable"] * 2
    assert all(e["error"] == "client raised RuntimeError" and e["diagnostics"] == [] for e in events)
    assert_safe(trace)
