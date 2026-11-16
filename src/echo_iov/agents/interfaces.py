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
                      case_evidence: dict, submitting_agents: list,
                      thresholds) -> list:
        """Pass 1. One VerifierResult (target_type 'claim') per claim, same order.

        visible_ids: agent -> frozenset of evidence IDs that agent received
        (default view + granted tool results), needed for check V2.
        case_evidence: build_case_evidence() output for this case.
        submitting_agents: trusted turn owners in claim order, independent of text.
        thresholds: the identical frozen instance used to construct the agents.
        """


class ChallengeResolver(Protocol):
    name: str

    def resolve(self, challenges: list, *, claims: list, claim_results: list,
                visible_ids: dict, case_evidence: dict, submitting_agents: list,
                claim_submitting_agents: list, initial_visible_ids: dict,
                shown_claim_ids: dict, thresholds) -> list:
        """Pass 2. Returns VerifierResults: one per challenge (target_type
        'challenge', challenge_outcome set) plus a fresh result for every claim
        whose status, strength or accounting changed. A challenge can never raise a claim's strength.

        challenges: section 9.3 challenge dicts, each with an added 'agent' key.
        submitting_agents / claim_submitting_agents: trusted turn owners in order.
        initial_visible_ids: frozen Phase A delivery, used to recheck targets.
        visible_ids / shown_claim_ids: actual challenger delivery and shown targets.
        thresholds: identical frozen instance shared with agents and verifier.
        """


class Coordinator(Protocol):
    name: str

    def coordinate(self, claims: list, verifier_results: list, *, case_evidence: dict,
                   trace_id: str, execution_error: Optional[dict] = None,
                   submitting_agents=None, initial_visible_ids=None,
                   initial_verifier_results=None, thresholds=None) -> dict:
        """Deterministic decision table -> CoordinatorResult (section 10.2).
        Owners are trusted Phase A envelopes; initial_visible_ids is frozen delivery.
        initial_verifier_results is the independent pre-challenge snapshot.
        thresholds must be the identical injected instance. These are required
        for successful real coordination; external adapters must accept them.
        With execution_error set it must return status 'execution_failed', row D0."""
