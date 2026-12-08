"""Contract models accept the TEAM_INTERFACES section 9 examples and reject drift."""

import pytest
from pydantic import ValidationError

from echo_iov.agents.contracts import Claim, PhaseAOutput, PhaseBOutput

CID = "c_7f3a9b21c4"

# Section 9.2 example, verbatim.
CLAIM = {
    "claim_id": f"{CID}:BNCA:1", "case_id": CID, "agent": "BNCA",
    "claim_type": "benign_explanation", "hypothesis": "benign",
    "cause": "link_degradation", "basis": "inferred", "rule_id": "R-B1",
    "strength": "moderate", "evidence_ids": [f"{CID}:DERIVED.rssi_down_mean"],
    "statement": "Downstream link RSSI is weak, a plausible cause of the observed loss.",
    "unevaluable_rules": [{"rule_id": "R-B2", "missing_inputs": []}],
}


def test_section_9_2_claim_valid():
    assert Claim.model_validate(CLAIM).rule_id == "R-B1"


def test_section_9_1_phase_a_valid():
    out = PhaseAOutput.model_validate({
        "agent": "BNCA", "case_id": CID,
        "evidence_requests": [{"tool": "get_evidence_group",
                               "args": {"group": "MOBILITY", "detail": "series"},
                               "reason": "Link looks weak; check whether movement explains it."}],
        "claims": [CLAIM]})
    assert out.evidence_requests[0].args["group"] == "MOBILITY"


def test_evidence_request_args_are_required_and_named_in_provider_schema():
    # Regression (c_4a0cb2e1be, gpt-oss-120b): with a free-form optional args object the
    # live MFAA replied {"tool": "get_evidence_group", "reason": ...}; args silently
    # became {}, the tool call failed, and R-M1 could never cite LINK/QUEUE evidence.
    schema = PhaseAOutput.model_json_schema()["$defs"]["EvidenceRequest"]
    assert "args" in schema["required"]
    assert set(schema["properties"]["args"]["required"]) == {"group", "detail"}
    with pytest.raises(ValidationError):
        PhaseAOutput.model_validate({
            "agent": "MFAA", "case_id": CID, "claims": [],
            "evidence_requests": [{"tool": "get_evidence_group", "reason": "Need link data"}]})


def test_section_9_3_phase_b_valid():
    out = PhaseBOutput.model_validate({
        "agent": "MFAA", "case_id": CID, "action": "challenge",
        "challenge": {"challenge_id": f"{CID}:MFAA:ch1",
                      "target_claim_id": f"{CID}:BNCA:2",
                      "dispute_type": "rule_condition_false", "disputed_rule": "R-B3",
                      "evidence_ids": [f"{CID}:QUEUE.queue_drop_percent"],
                      "rationale": "Queue drop is only a small share of the observed loss."}})
    assert out.challenge.dispute_type == "rule_condition_false"


def test_no_action_valid():
    out = PhaseBOutput.model_validate({"agent": "FAA", "case_id": CID,
                                       "action": "no_action", "challenge": None})
    assert out.challenge is None


@pytest.mark.parametrize("change", [
    {"extra_field": 1},                       # unknown key
    {"cause": "malicious"},                   # synonym, not an enum value
    {"strength": "high"},                     # no low/medium/high scale
    {"statement": "x" * 301},                 # too long
    {"claim_id": f"{CID}:FAA:1"},             # agent mismatch in ID
    {"claim_id": f"{CID}:BNCA:0"},            # n counts from 1
])
def test_claim_drift_rejected(change):
    with pytest.raises(ValidationError):
        Claim.model_validate({**CLAIM, **change})


def test_claim_from_other_turn_rejected():
    with pytest.raises(ValidationError):
        PhaseAOutput.model_validate({"agent": "MFAA", "case_id": CID,
                                     "evidence_requests": [], "claims": [CLAIM]})


def test_challenge_requires_object_and_id_format():
    with pytest.raises(ValidationError):
        PhaseBOutput.model_validate({"agent": "FAA", "case_id": CID, "action": "challenge"})
    with pytest.raises(ValidationError):
        PhaseBOutput.model_validate({
            "agent": "FAA", "case_id": CID, "action": "challenge",
            "challenge": {"challenge_id": f"{CID}:MFAA:ch1", "target_claim_id": "x",
                          "dispute_type": "omitted_evidence", "disputed_rule": "R-F2",
                          "evidence_ids": [], "rationale": "r"}})


def test_no_action_with_challenge_rejected():
    with pytest.raises(ValidationError):
        PhaseBOutput.model_validate({
            "agent": "FAA", "case_id": CID, "action": "no_action",
            "challenge": {"challenge_id": f"{CID}:FAA:ch1", "target_claim_id": "x",
                          "dispute_type": "omitted_evidence", "disputed_rule": "R-F2",
                          "evidence_ids": [], "rationale": "r"}})
