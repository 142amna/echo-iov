"""Scoring-side label mapping. Agent-side code must never import this file."""

LABEL_MAP = {
    "malicious_blackhole": "malicious_consistent",
    "malicious_selective_forwarding": "malicious_consistent",
    "honest_normal": "benign",
    "honest_link_degradation": "benign",
    "honest_congestion_full_queue": "benign",
    "uncertain_needs_more_evidence": "inconclusive",
}


def map_label(true_behavior: str) -> str:
    """Map a dataset label to one of our three diagnoses.

    Raises KeyError for an unknown label, so a typo or a new label
    in the data is noticed instead of silently mis-scored.
    """
    return LABEL_MAP[true_behavior]