"""PROVISIONAL Pydantic models for agent outputs.

Based on TEAM_INTERFACES 0.1, with approved B-C integration extensions:
nullable observation/gap strength and structured rule outcome/variant.
See member-c-docs/B_C_APPROVED_RESOLUTIONS_AND_SEQUENCE.md.
Shared schemas.py remains absent; this is not a published shared schema version.
"""

import re
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

SCHEMA_VERSION = "0.1"
COMPATIBILITY_REVISION = "bc-claims-1"

OBSERVATION_OUTCOMES = {
    "R-F1": {"low", "intermediate", "elevated", "high"},
    "R-F2": {"consistent", "gap", "reverse_gap", "counters_inconsistent"},
    "R-F3": {"agree", "disagree"},
    "R-B2": {"congestion_signs", "no_congestion_signs"},
}
DIAGNOSTIC_VARIANTS = {
    "R-B5": {"local_only", "corroborated"},
    "R-M1": {"full", "no_external"},
    "R-M2": {"full", "benign_checks_missing"},
}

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
    strength: Optional[Strength]
    rule_outcome: Optional[Literal["low", "intermediate", "elevated", "high",
        "consistent", "gap", "reverse_gap", "counters_inconsistent", "agree",
        "disagree", "congestion_signs", "no_congestion_signs"]] = None
    rule_variant: Optional[Literal["standard", "local_only", "corroborated",
        "full", "no_external", "benign_checks_missing"]] = None
    evidence_ids: list[str]
    statement: str = Field(max_length=STATEMENT_MAX)
    unevaluable_rules: list[UnevaluableRule]

    @model_validator(mode="after")
    def _ids(self):
        if not claim_id_ok(self.claim_id, self.case_id, self.agent):
            raise ValueError("claim_id must be '{case_id}:{agent}:{n}'")
        if self.claim_type in ("observation", "evidence_gap"):
            if (self.strength, self.hypothesis, self.cause, self.basis) != (None, "none", "none", "observed"):
                raise ValueError("observations/gaps require null strength, none hypothesis/cause and observed basis")
            if self.claim_type == "observation":
                if self.rule_outcome not in OBSERVATION_OUTCOMES.get(self.rule_id, set()):
                    raise ValueError("observation needs a catalogued rule_outcome for its rule")
                if self.rule_variant not in (None, "standard"):
                    raise ValueError("observation variant must be standard or omitted")
            elif self.rule_outcome is not None or self.rule_variant is not None:
                raise ValueError("a gap cannot assert a rule outcome or diagnostic variant")
        else:
            expected = "benign" if self.claim_type == "benign_explanation" else "malicious_consistent"
            if self.strength is None or self.hypothesis != expected or self.cause == "none" or self.basis != "inferred":
                raise ValueError("diagnostic claims need a strength request, matching hypothesis/cause and inferred basis")
            if self.rule_outcome is not None:
                raise ValueError("diagnostic claims use rule_variant, not observation outcomes")
            allowed = DIAGNOSTIC_VARIANTS.get(self.rule_id)
            if allowed and self.rule_variant not in allowed:
                raise ValueError("this diagnostic rule requires an explicit catalogued rule_variant")
            if not allowed and self.rule_variant not in (None, "standard"):
                raise ValueError("diagnostic variant must be standard or omitted for this rule")
        return self


# ---- Section 9.1 Phase A turn output ----
class EvidenceRequest(_Strict):
    tool: ToolName
    # Required, with named keys in the provider schema: a free-form object let the
    # live model omit args, which silently became {} and the request failed.
    args: dict[str, str] = Field(json_schema_extra={
        "properties": {"group": {"type": "string"}, "detail": {"type": "string"}},
        "required": ["group", "detail"], "additionalProperties": False})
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
