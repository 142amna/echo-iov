"""Interfaces the agent workflow needs from the deterministic components.

The real implementations (rules, verifier, challenge resolver, coordinator)
are owned outside the agents package and are not yet on main. The workflow
receives objects matching these Protocols, so connecting the real code later
needs only a thin adapter; agent code does not change.

All inputs and outputs are plain dicts in the TEAM_INTERFACES.md shapes:
  claims            -> section 9.2 Claim dicts
  verifier results  -> section 10.1 VerifierResult dicts
  coordinator       -> section 10.2 CoordinatorResult dict
Each implementation has a `name`, recorded in every run so a test double's
output can never be mistaken for a real diagnosis.
"""

from typing import Optional, Protocol


class Verifier(Protocol):
    name: str

    def verify_claims(self, claims: list, *, visible_ids: dict,
                      case_evidence: dict) -> list:
        """Pass 1. One VerifierResult (target_type 'claim') per claim, same order.

        visible_ids: agent -> frozenset of evidence IDs that agent received
        (default view + granted tool results), needed for check V2.
        case_evidence: build_case_evidence() output for this case.
        """


class ChallengeResolver(Protocol):
    name: str

    def resolve(self, challenges: list, *, claims: list, claim_results: list,
                visible_ids: dict, case_evidence: dict) -> list:
        """Pass 2. Returns VerifierResults: one per challenge (target_type
        'challenge', challenge_outcome set) plus a fresh result for every claim
        whose status changed. A challenge can never raise a claim's strength.

        challenges: section 9.3 challenge dicts, each with an added 'agent' key.
        """


class Coordinator(Protocol):
    name: str

    def coordinate(self, claims: list, verifier_results: list, *, case_evidence: dict,
                   trace_id: str, execution_error: Optional[dict] = None) -> dict:
        """Deterministic decision table -> CoordinatorResult (section 10.2).
        With execution_error set it must return status 'execution_failed', row D0."""
