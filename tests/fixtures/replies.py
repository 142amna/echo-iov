"""Scripted FakeLLM replies for agent tests (hand-written, synthetic)."""

import json

from echo_iov.agents.synthetic import CASE_ID


def E(suffix):
    return f"{CASE_ID}:{suffix}"


def claim(agent, n, **kw):
    base = {"claim_id": f"{CASE_ID}:{agent}:{n}", "case_id": CASE_ID, "agent": agent,
            "claim_type": "observation", "hypothesis": "none", "cause": "none",
            "basis": "observed", "rule_id": "R-F1", "strength": None,
            "rule_outcome": "intermediate", "rule_variant": None,
            "evidence_ids": [E("DERIVED.wd_loss_ratio")],
            "statement": "Local loss is about one quarter.", "unevaluable_rules": []}
    result = {**base, **kw}
    if result['claim_type'] in ('benign_explanation', 'malicious_pattern'):
        if 'strength' not in kw: result['strength'] = 'moderate'
        if 'rule_outcome' not in kw: result['rule_outcome'] = None
        if 'rule_variant' not in kw:
            result['rule_variant'] = {'R-B5':'local_only','R-M1':'full','R-M2':'full'}.get(result['rule_id'])
    elif result['claim_type'] == 'evidence_gap':
        if 'rule_outcome' not in kw: result['rule_outcome'] = None
    return result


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
