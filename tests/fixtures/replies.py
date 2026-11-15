"""Scripted FakeLLM replies for agent tests (hand-written, synthetic)."""

import json

from echo_iov.agents.synthetic import CASE_ID


def E(suffix):
    return f"{CASE_ID}:{suffix}"


def claim(agent, n, **kw):
    base = {"claim_id": f"{CASE_ID}:{agent}:{n}", "case_id": CASE_ID, "agent": agent,
            "claim_type": "observation", "hypothesis": "none", "cause": "none",
            "basis": "observed", "rule_id": "R-F1", "strength": "moderate",
            "evidence_ids": [E("DERIVED.wd_loss_ratio")],
            "statement": "Local loss is about one quarter.", "unevaluable_rules": []}
    return {**base, **kw}


def phase_a(agent, claims=(), requests=()):
    return json.dumps({"agent": agent, "case_id": CASE_ID,
                       "evidence_requests": list(requests), "claims": list(claims)})


def phase_b(agent, action="no_action", challenge=None):
    return json.dumps({"agent": agent, "case_id": CASE_ID, "action": action,
                       "challenge": challenge})


BNCA_LINK = claim("BNCA", 1, claim_type="benign_explanation", hypothesis="benign",
                  cause="link_degradation", basis="inferred", rule_id="R-B1",
                  evidence_ids=[E("DERIVED.rssi_down_mean")],
                  statement="Downstream RSSI is weak.")
