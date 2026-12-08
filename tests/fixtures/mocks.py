"""TEST DOUBLES for the deterministic components. Never real system results.

They implement echo_iov.agents.interfaces only so the agent workflow can be
tested before the real verifier / challenge resolver / coordinator are on
main. Their outputs follow the TEAM_INTERFACES section 10 shapes but their
decisions are scripted and meaningless.
"""

MOCK_NOTE = "MOCK test double; not a real diagnosis."


class MockVerifier:
    name = "MOCK-verifier"

    def __init__(self, status_by_claim=None, raise_error=False):
        self.status_by_claim = status_by_claim or {}
        self.raise_error = raise_error
        self.calls = []

    def verify_claims(self, claims, *, visible_ids, case_evidence, submitting_agents=None, thresholds=None):
        self.calls.append({"claims": claims, "visible_ids": visible_ids})
        if self.raise_error:
            raise RuntimeError("mock verifier failure")
        out = []
        for c in claims:
            seen = visible_ids[c["agent"]]
            status = self.status_by_claim.get(
                c["claim_id"],
                "accepted" if set(c["evidence_ids"]) <= seen else "rejected")
            ok = status in ("accepted", "accepted_downgraded")
            out.append({"target_id": c["claim_id"], "target_type": "claim", "status": status,
                        "reasons": [MOCK_NOTE], "checks_failed": [] if ok else ["V2"],
                        "validated_evidence_ids": list(c["evidence_ids"]) if ok else [],
                        "effective_strength": c["strength"] if ok else None,
                        "duplicate_of": None, "overlap_families": [],
                        "challenge_outcome": None})
        return out


class MockResolver:
    name = "MOCK-resolver"

    def __init__(self, outcome="not_confirmed"):
        self.outcome = outcome
        self.calls = []

    def resolve(self, challenges, *, claims, claim_results, visible_ids, case_evidence,
                submitting_agents=None, claim_submitting_agents=None,
                initial_visible_ids=None, shown_claim_ids=None, thresholds=None):
        self.calls.append(challenges)
        out = []
        by_id = {r["target_id"]: r for r in claim_results}
        for ch in challenges:
            out.append({"target_id": ch["challenge_id"], "target_type": "challenge",
                        "status": "accepted", "reasons": [MOCK_NOTE], "checks_failed": [],
                        "validated_evidence_ids": [], "effective_strength": None,
                        "duplicate_of": None, "overlap_families": [],
                        "challenge_outcome": self.outcome})
            if self.outcome == "confirmed_downgrade":
                out.append({**by_id[ch["target_claim_id"]], "status": "accepted_downgraded",
                            "effective_strength": "weak", "reasons": [MOCK_NOTE]})
        return out


class MockCoordinator:
    name = "MOCK-coordinator"

    def __init__(self):
        self.calls = []

    def coordinate(self, claims, verifier_results, *, case_evidence, trace_id,
                   execution_error=None, submitting_agents=None, initial_visible_ids=None,
                   initial_verifier_results=None, thresholds=None):
        self.calls.append({"claims": claims, "results": verifier_results,
                           "error": execution_error})
        failed = execution_error is not None
        return {"case_id": case_evidence["case_id"],
                "status": "execution_failed" if failed else "completed",
                "diagnosis": None if failed else "inconclusive",
                "decision_row": "D0" if failed else "MOCK",
                "decision_basis": [], "evidence_ids": [], "justification": MOCK_NOTE,
                "strongest_alternative": None, "uncertainty_reason": "none",
                "benign_untested": [], "agent_disagreement": False,
                "error": execution_error, "trace_id": trace_id}
