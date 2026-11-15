"""Role configurations for FAA, BNCA and MFAA.

One Agent class serves all three roles; only this data differs.
Rule descriptions follow docs/FINAL_ARCHITECTURE.md section 6 and the agent
table in section 7.1. They use the field names of the evidence store and give
no threshold values and no rule outcomes: agents propose, the deterministic
verifier checks.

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
                 "Size of the local loss. Uses wd_loss_ratio. Gives one band: low, "
                 "intermediate, elevated or high. Observation only; supports no "
                 "hypothesis. Not evaluable if packets_overheard_received is missing or 0."),
        RuleInfo("R-F2", "none", "none",
                 "Do local and end-to-end loss agree? Uses wd_loss_ratio, e2e_loss_ratio, "
                 "recon_gap and counters_consistent. Outcomes: consistent (small "
                 "recon_gap), gap (more loss downstream than seen locally) or "
                 "counters_inconsistent. Not evaluable if either loss figure is missing."),
        RuleInfo("R-F3", "none", "none",
                 "Does an independent watchdog agree with the local one? Uses indep_diff. "
                 "Holds when the difference is small; does_not_hold means observers "
                 "disagree. Not evaluable without a usable independent report."),
    ),
    must_not=("give or suggest a diagnosis",
              "write benign_explanation or malicious_pattern claims"),
)

BNCA = Role(
    agent="BNCA",
    question="Can ordinary network conditions explain the observed loss?",
    claim_types=frozenset({"benign_explanation", "evidence_gap"}),
    causes=frozenset({"normal_operation", "link_degradation", "queue_congestion",
                      "mobility_route_instability", "none"}),
    rules=(
        RuleInfo("R-B1", "link_degradation", "moderate",
                 "Weak link. Holds when the weaker of rssi_up_mean and rssi_down_mean "
                 "(reported) is at or below the weak-RSSI threshold."),
        RuleInfo("R-B2", "none", "none",
                 "Signs of congestion. Holds when both queue_occ_mean and "
                 "queue_drop_percent are high. Observation only; supports no cause alone."),
        RuleInfo("R-B3", "queue_congestion", "moderate",
                 "Queue congestion explains the loss. Holds when R-B2 holds AND "
                 "queue_drop_percent/100 is a large enough share of wd_loss_ratio."),
        RuleInfo("R-B4", "mobility_route_instability", "weak",
                 "Mobility/route instability. Holds when any of "
                 "observed_route_change_count, speed_range or heading_change_max is high. "
                 "Least reliable rule."),
        RuleInfo("R-B5", "normal_operation", "strong",
                 "Normal operation. Holds when wd_loss_ratio is low. Strong only if "
                 "e2e_loss_ratio is also low and counters_consistent is true; otherwise "
                 "moderate."),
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
                 "Loss band (R-F1) is high AND local/end-to-end loss are consistent "
                 "(R-F2) AND the weak-link (R-B1) and congestion (R-B2/R-B3) checks were "
                 "evaluated and do not hold. Without end-to-end counters: cap moderate."),
        RuleInfo("R-M2", "unexplained_partial_loss", "strong",
                 "Loss band (R-F1) is elevated AND R-F2 consistent AND weak-link (R-B1), "
                 "queue (R-B3) and mobility (R-B4) checks were evaluated and do not hold. "
                 "Aggregate pattern only; not per-flow detection. If any benign check "
                 "is not evaluable: cap weak."),
        RuleInfo("R-M3", "adverse_history", "weak",
                 "Adverse history. Holds when historical_reputation_score is low or "
                 "historical_por_summary is previous_warning or previous_dispute. "
                 "Weak prior only; can never support a malicious conclusion alone."),
    ),
    must_not=("claim a malicious pattern from loss alone",
              "count a benign check that is not evaluable as ruled out",
              "give a final diagnosis"),
)

ROLES = {r.agent: r for r in (FAA, BNCA, MFAA)}
