"""Role views: which evidence each agent may see (deny by default).

Follows FINAL_ARCHITECTURE.md section 7.2 and the four defaults agreed by the
team. Enforced in Python, not in prompts.
"""

# Field sets (names as used in EvidenceRecord.field)
LOSS_FIGURES = {"wd_loss_ratio", "e2e_loss_ratio", "counters_consistent", "recon_gap"}
INDEP_SUMMARY = {"indep_n_reports", "indep_loss_mean", "indep_diff"}

# Derived summaries per group (summary level)
QUEUE_SUMMARY = {"queue_occ_mean", "queue_drop_percent"}
LINK_SUMMARY = {"rssi_up_mean", "rssi_down_mean", "rssi_wd_mean"}
MOBILITY_SUMMARY = {"speed_range", "heading_change_max", "observed_route_change_count"}

QUEUE_SERIES = {"queue_occupancy_percent_samples"}
LINK_SERIES = {"upstream_to_monitored_rssi_dbm_samples",
               "monitored_to_downstream_rssi_dbm_samples",
               "watchdog_measured_rssi_from_node_dbm_samples"}
MOBILITY_SERIES = {"speed_samples_mps", "heading_samples_deg"}

HISTORY_FIELDS = {"historical_reputation_score", "historical_por_summary"}
WD_RAW = {"packets_overheard_received", "packets_overheard_forwarded",
          "avg_forwarding_delay_ms"}
CTR_RAW = {"upstream_sent_counter", "downstream_received_counter"}

AGENTS = ("FAA", "BNCA", "MFAA")

# Default view: agent -> set of visible field names (any group).
DEFAULT_FIELDS = {
    "FAA": LOSS_FIGURES | WD_RAW | CTR_RAW | INDEP_SUMMARY,
    "BNCA": LOSS_FIGURES | QUEUE_SUMMARY | QUEUE_SERIES
            | LINK_SUMMARY | LINK_SERIES | MOBILITY_SUMMARY | MOBILITY_SERIES,
    # Mobility is needed to check R-M2 without spending a third retrieval call
    # after LINK and QUEUE. Counters support explicit absence/zero-denominator
    # checks; neither grants watchdog reports or raw time series.
    "MFAA": LOSS_FIGURES | HISTORY_FIELDS | MOBILITY_SUMMARY | CTR_RAW,
}

# Requestable via a logged tool call: (agent, group) -> {detail: fields}
REQUESTABLE = {
    ("MFAA", "EXT_WATCHDOGS"): {"summary": INDEP_SUMMARY},
    ("MFAA", "QUEUE"): {"summary": QUEUE_SUMMARY},
    ("MFAA", "LINK"): {"summary": LINK_SUMMARY},
}

# Some derived fields live in group DERIVED; map them to their "home" group so
# get_evidence_group("QUEUE") can find queue_occ_mean.
HOME_GROUP = {
    "wd_loss_ratio": "WD_DIRECT", "e2e_loss_ratio": "EXT_COUNTERS",
    "counters_consistent": "EXT_COUNTERS", "recon_gap": "EXT_COUNTERS",
    "indep_n_reports": "EXT_WATCHDOGS", "indep_loss_mean": "EXT_WATCHDOGS",
    "indep_diff": "EXT_WATCHDOGS",
    "queue_occ_mean": "QUEUE",
    "rssi_up_mean": "LINK", "rssi_down_mean": "LINK", "rssi_wd_mean": "LINK",
    "speed_range": "MOBILITY", "heading_change_max": "MOBILITY",
}


def home_group(record) -> str:
    """The group a record belongs to for permission purposes."""
    return HOME_GROUP.get(record.field, record.group)


def _with_missing_sources(selected: list, evidence: list) -> list:
    """Deliver native missing ancestors, never present private source values.

    Catalog blockers can name a missing source behind a delivered summary.
    These availability records are actual delivery, not reference-only proof.
    """
    by_id = {r.evidence_id: r for r in evidence}
    delivered = {r.evidence_id for r in selected}
    pending = [p for r in selected for p in r.derived_from]
    visited = set()
    while pending:
        eid = pending.pop()
        if eid in visited:
            continue
        visited.add(eid)
        record = by_id.get(eid)
        if record is None:
            continue
        if record.availability == "missing" and record.value is None:
            delivered.add(eid)
        pending.extend(record.derived_from)
    return [r for r in evidence if r.evidence_id in delivered]


def view_for(agent: str, evidence: list) -> list:
    """Default view: records the agent sees without making a request."""
    if agent not in DEFAULT_FIELDS:
        raise ValueError(f"unknown agent: {agent}")
    allowed = DEFAULT_FIELDS[agent]
    selected = [r for r in evidence if r.field in allowed]
    return _with_missing_sources(selected, evidence) if agent == "MFAA" else selected


def can_request(agent: str, group: str, detail: str) -> bool:
    """True if the agent may obtain this group/detail through a tool call."""
    return detail in REQUESTABLE.get((agent, group), {})


def requested_records(agent: str, group: str, detail: str, evidence: list) -> list:
    """Records returned for an allowed request. Raises PermissionError if denied."""
    if not can_request(agent, group, detail):
        raise PermissionError(f"{agent} may not request {group}/{detail}")
    fields = REQUESTABLE[(agent, group)][detail]
    selected = [r for r in evidence if r.field in fields and home_group(r) == group]
    return _with_missing_sources(selected, evidence) if agent == "MFAA" else selected
