"""Role configurations for FAA, BNCA and MFAA.

One Agent class serves all three roles; only this data differs.
Rule descriptions follow C's implemented Stage 4 catalog. Prompts supply the
frozen numerical policy separately, never private case-specific rule evaluations.
Agents propose; the deterministic verifier checks.

Evidence permissions are NOT defined here. They come from
echo_iov.evidence.views (default views and REQUESTABLE), so there is exactly
one place that decides what each agent may see.
"""

from dataclasses import dataclass

from echo_iov.evidence.views import REQUESTABLE


@dataclass(frozen=True)
class RuleInfo:
    rule_id: str
    supports: str          # Cause enum value, or "none" for observation-only rules
    strength_cap: str      # "weak" | "moderate" | "strong" | "none"
    description: str


@dataclass(frozen=True)
class Role:
    agent: str
    question: str
    claim_types: frozenset
    causes: frozenset
    rules: tuple           # RuleInfo, in catalog order
    must_not: tuple

    @property
    def rule_ids(self) -> frozenset:
        return frozenset(r.rule_id for r in self.rules)

    @property
    def requestable(self) -> dict:
        """group -> list of detail levels this agent may request (from views.py)."""
        out = {}
        for (agent, group), details in REQUESTABLE.items():
            if agent == self.agent:
                out[group] = sorted(details)
        return out


REPORTED_NOTE = ("Claims resting only on reported (node/neighbour-supplied) evidence "
                 "are capped at moderate.")

FAA = Role(
    agent="FAA",
    question=("What did the forwarding evidence show, and is it consistent across "
              "observers and counters?"),
    claim_types=frozenset({"observation", "evidence_gap"}),
    causes=frozenset({"none"}),
    rules=(
        RuleInfo("R-F1", "none", "none",
                 "L=wd_loss_ratio. low if L<=loss_low; intermediate if loss_low<L<loss_mod; "
                 "elevated if loss_mod<=L<loss_high; high if L>=loss_high. Observation only. "
                 "Missing/invalid counters or received=0 make L unavailable, never zero loss."),
        RuleInfo("R-F2", "none", "none",
                 "Valid external integer counts with delivered>sent give counters_inconsistent "
                 "even if local loss is missing. Otherwise valid L/E/C/G required: "
                 "G=recon_gap=E-L; abs(G)<=recon gives consistent; G>recon gives gap; "
                 "G < -recon gives reverse_gap. Zero sent otherwise makes comparison unavailable. Observation only."),
        RuleInfo("R-F3", "none", "none",
                 "indep_diff<=agree gives agree; larger gives disagree. Requires valid local "
                 "loss and at least one usable report. A skips missing/zero-denominator reports; "
                 "any invalid included report makes the rule unavailable, not a filtered rival mean. "
                 "All watchdog reports remain one overheard-forwarding family. Observation only."),
    ),
    must_not=("give or suggest a diagnosis",
              "write benign_explanation or malicious_pattern claims"),
)

BNCA = Role(
    agent="BNCA",
    question="Can ordinary network conditions explain the observed loss?",
    claim_types=frozenset({"benign_explanation", "observation", "evidence_gap"}),
    causes=frozenset({"normal_operation", "link_degradation", "queue_congestion",
                      "mobility_route_instability", "none"}),
    rules=(
        RuleInfo("R-B1", "link_degradation", "moderate",
                 "Either valid reported RSSI mean<=rssi_weak supports a possible weak link. "
                 "Both valid above gives false; one nonweak plus another unavailable is unknown. "
                 "One known weak side suffices. Reported origin; moderate cap, not causal proof."),
        RuleInfo("R-B2", "none", "none",
                 "queue_occ_mean>=qo AND queue_drop_percent>=qd, in percent. Known false "
                 "operand makes conjunction false even if the other is unavailable; otherwise "
                 "missing/invalid inputs remain unknown. Observation only; no congestion diagnosis."),
        RuleInfo("R-B3", "queue_congestion", "moderate",
                 "R-B2 true AND L=wd_loss_ratio>0 AND queue_drop_percent/100>=expl*L. "
                 "B2 false or valid L=0 refutes. Provisional compatible-denominator heuristic: "
                 "queue percentage producer/denominator/truthfulness unresolved; not causal proof. Moderate cap."),
        RuleInfo("R-B4", "mobility_route_instability", "weak",
                 "observed_route_change_count>=rc OR speed_range>=spd OR heading_change_max>=head. "
                 "Any known true suffices; all known false required for false, otherwise unknown. "
                 "Speed range/circular heading change need two surviving valid samples. "
                 "Weak indicator, not confirmed route failure; direct route count adds no family."),
        RuleInfo("R-B5", "normal_operation", "strong",
                 "L<=loss_low supports normal operation. corroborated/strong only if valid "
                 "counters_consistent=true and E<=loss_low; else local_only/moderate, including "
                 "missing, inconsistent or disagreeing external evidence. L>loss_low false; unavailable L unknown."),
    ),
    must_not=("claim a cause whose required evidence is missing",
              "treat missing evidence as ruling a cause out",
              "give a final diagnosis"),
)

MFAA = Role(
    agent="MFAA",
    question=("Is the loss consistent with a malicious forwarding pattern after "
              "benign causes are checked?"),
    claim_types=frozenset({"malicious_pattern", "evidence_gap"}),
    causes=frozenset({"blackhole_pattern", "unexplained_partial_loss",
                      "adverse_history", "none"}),
    rules=(
        RuleInfo("R-M1", "blackhole_pattern", "strong",
                 "F1 high AND B1/B2/B3 all false AND F2 consistent: full/strong aggregate "
                 "blackhole-consistent pattern, not intent. no_external/moderate only when "
                 "external missing/zero denominator alone prevents F2, other prerequisites satisfied. "
                 "Invalid external data never qualifies; known gaps/inconsistency refute. "
                 "Missing benign checks exclude nothing. B4 is not an M1 prerequisite."),
        RuleInfo("R-M2", "unexplained_partial_loss", "strong",
                 "F1 elevated AND F2 consistent AND B1/B3/B4 all false: full/strong. "
                 "benign_checks_missing/weak only if F1/F2 satisfy and benign unknowns are "
                 "solely absent/empty/zero-denominator inputs, with no benign check true. "
                 "Invalid inputs remain unknown, not degraded support. Missing checks exclude "
                 "nothing. Aggregate partial loss only, no per-flow or persistence inference."),
        RuleInfo("R-M3", "adverse_history", "weak",
                 "With use_history=true: historical_reputation_score<=rep OR "
                 "historical_por_summary is previous_warning or previous_dispute. "
                 "Either known adverse branch suffices; both valid nonadverse needed for false. "
                 "use_history=false disables the rule with no support. Weak history prior only; "
                 "never independent current-window proof or standalone accusation."),
    ),
    must_not=("claim a malicious pattern from loss alone",
              "count a benign check that is not evaluable as ruled out",
              "give a final diagnosis"),
)

ROLES = {r.agent: r for r in (FAA, BNCA, MFAA)}
