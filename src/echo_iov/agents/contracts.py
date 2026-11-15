"""PROVISIONAL Pydantic models for agent outputs.

Copied field-for-field from docs/TEAM_INTERFACES.md (schema_version 0.1):
section 2 (enums), section 3 (ID formats) and section 9 (agent outputs).
Replace with imports from the shared src/echo_iov/schemas.py once it exists.
Do not add fields here that the team contract does not have.
"""

import re
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "0.1"

# ---- Section 2 enums (exact strings) ----
AgentId = Literal["FAA", "BNCA", "MFAA", "SINGLE"]
Group = Literal["WD_DIRECT", "EXT_COUNTERS", "EXT_WATCHDOGS", "QUEUE", "LINK",
                "MOBILITY", "HISTORY", "DERIVED"]
Strength = Literal["weak", "moderate", "strong"]
ClaimType = Literal["observation", "benign_explanation", "malicious_pattern",
                    "evidence_gap"]
Hypothesis = Literal["benign", "malicious_consistent", "none"]
Cause = Literal["normal_operation", "link_degradation", "queue_congestion",
                "mobility_route_instability", "blackhole_pattern",
                "unexplained_partial_loss", "adverse_history", "none"]
Basis = Literal["observed", "inferred"]
DisputeType = Literal["rule_condition_false", "omitted_evidence",
                      "missing_required_evidence", "source_reliability"]
# Section 7: tool names an agent may write in a request. The backend
# (evidence/tools.py) still decides what is actually allowed.
ToolName = Literal["list_evidence", "get_evidence_group", "evaluate_rule"]

STATEMENT_MAX = 300  # section 9.2


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def claim_id_ok(claim_id: str, case_id: str, agent: str) -> bool:
    """Section 3: claim_id = '{case_id}:{AGENT}:{n}', n counts from 1."""
    return re.fullmatch(re.escape(f"{case_id}:{agent}:") + r"[1-9][0-9]*", claim_id) is not None


def challenge_id_ok(challenge_id: str, case_id: str, agent: str) -> bool:
    """Section 3: challenge_id = '{case_id}:{AGENT}:ch{n}'."""
    return re.fullmatch(re.escape(f"{case_id}:{agent}:ch") + r"[1-9][0-9]*", challenge_id) is not None


# ---- Section 9.2 Claim ----
class UnevaluableRule(_Strict):
    rule_id: str
    missing_inputs: list[str]


class Claim(_Strict):
    claim_id: str
    case_id: str
    agent: AgentId
    claim_type: ClaimType
    hypothesis: Hypothesis
    cause: Cause
    basis: Basis
    rule_id: str
    strength: Strength
    evidence_ids: list[str]
    statement: str = Field(max_length=STATEMENT_MAX)
    unevaluable_rules: list[UnevaluableRule]

    @model_validator(mode="after")
    def _ids(self):
        if not claim_id_ok(self.claim_id, self.case_id, self.agent):
            raise ValueError("claim_id must be '{case_id}:{agent}:{n}'")
        return self


# ---- Section 9.1 Phase A turn output ----
class EvidenceRequest(_Strict):
    tool: ToolName
    args: dict[str, str] = Field(default_factory=dict)
    reason: str


class PhaseAOutput(_Strict):
    agent: AgentId
    case_id: str
    evidence_requests: list[EvidenceRequest]
    claims: list[Claim]

    @model_validator(mode="after")
    def _same_case(self):
        for c in self.claims:
            if c.case_id != self.case_id or c.agent != self.agent:
                raise ValueError("every claim must carry this turn's case_id and agent")
        return self


# ---- Section 9.3 Phase B turn output ----
class Challenge(_Strict):
    challenge_id: str
    target_claim_id: str
    dispute_type: DisputeType
    disputed_rule: str
    evidence_ids: list[str]
    rationale: str


class PhaseBOutput(_Strict):
    agent: AgentId
    case_id: str
    action: Literal["no_action", "challenge"]
    challenge: Optional[Challenge] = None
    reason: Optional[str] = None

    @model_validator(mode="after")
    def _shape(self):
        if self.action == "challenge":
            if self.challenge is None:
                raise ValueError("action 'challenge' needs a challenge object")
            if not challenge_id_ok(self.challenge.challenge_id, self.case_id, self.agent):
                raise ValueError("challenge_id must be '{case_id}:{agent}:ch{n}'")
        elif self.challenge is not None:
            raise ValueError("action 'no_action' must have challenge: null")
        return self
