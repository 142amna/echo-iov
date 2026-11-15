import json

import pytest

from echo_iov.agents import prompts
from echo_iov.agents.roles import ROLES
from echo_iov.data.leakage_guard import LeakageError
from echo_iov.evidence.views import view_for
from echo_iov.agents.synthetic import CASE_ID, synthetic_full_evidence


def _payload(msgs):
    text = msgs[-1]["content"]
    return json.loads(text.split("Case data (JSON):\n", 1)[1])


@pytest.mark.parametrize("agent", ["FAA", "BNCA", "MFAA"])
def test_phase_a_shows_exactly_the_default_view(agent):
    full = synthetic_full_evidence()
    view = view_for(agent, full["evidence"])
    msgs = prompts.phase_a_messages(ROLES[agent], case_id=CASE_ID, window_duration_s=12,
                                    manifest=full["manifest"], evidence=view,
                                    max_tool_calls=2)
    p = _payload(msgs)
    assert {e["evidence_id"] for e in p["your_evidence"]} == {r.evidence_id for r in view}
    assert {r["rule_id"] for r in p["your_rules"]} == ROLES[agent].rule_ids
    assert msgs[0]["role"] == "system" and agent in msgs[0]["content"]


def test_public_thresholds_but_no_private_rule_results_in_prompt():
    full = synthetic_full_evidence()
    msgs = prompts.phase_a_messages(ROLES["MFAA"], case_id=CASE_ID, window_duration_s=12,
                                    manifest=full["manifest"],
                                    evidence=view_for("MFAA", full["evidence"]),
                                    max_tool_calls=2)
    payload = _payload(msgs)
    from echo_iov.agents.policy import resolve_thresholds
    t = resolve_thresholds()
    assert payload['rule_policy']['thresholds']['rssi_weak']=={'value':t.rssi_weak,'unit':'dBm'}
    assert payload['rule_policy']['config_id']==t.config_id
    assert 'rule_results' not in payload


def test_mfaa_view_excludes_queue_and_link_values():
    full = synthetic_full_evidence()
    msgs = prompts.phase_a_messages(ROLES["MFAA"], case_id=CASE_ID, window_duration_s=12,
                                    manifest=full["manifest"],
                                    evidence=view_for("MFAA", full["evidence"]),
                                    max_tool_calls=2)
    ids = {e["evidence_id"] for e in _payload(msgs)["your_evidence"]}
    assert not any(".rssi_" in i or "queue_" in i for i in ids)
    assert set(_payload(msgs)["requestable"]) == {"EXT_WATCHDOGS", "QUEUE", "LINK"}


def test_faa_has_no_requestable_groups():
    full = synthetic_full_evidence()
    msgs = prompts.phase_a_messages(ROLES["FAA"], case_id=CASE_ID, window_duration_s=12,
                                    manifest=full["manifest"],
                                    evidence=view_for("FAA", full["evidence"]),
                                    max_tool_calls=2)
    assert _payload(msgs)["requestable"] == {}


def test_leaky_evidence_blocked():
    leaky = [{"evidence_id": "x", "group": "QUEUE", "field": "f", "provenance": "reported",
              "value": "honest_congestion_full_queue", "unit": None,
              "availability": "present", "missing_reason": None}]
    with pytest.raises(LeakageError):
        prompts.phase_a_messages(ROLES["BNCA"], case_id=CASE_ID, window_duration_s=12,
                                 manifest={}, evidence=leaky, max_tool_calls=0)


def test_phase_b_lists_only_given_claims():
    full = synthetic_full_evidence()
    claims = [{"claim_id": f"{CASE_ID}:BNCA:1", "agent": "BNCA", "rule_id": "R-B1",
               "status": "accepted"}]
    msgs = prompts.phase_b_messages(ROLES["MFAA"], case_id=CASE_ID,
                                    evidence=view_for("MFAA", full["evidence"]),
                                    others_verified=claims)
    assert _payload(msgs)["verified_claims_of_other_agents"] == claims
    assert "ch1" in msgs[-1]["content"]
