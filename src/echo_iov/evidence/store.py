"""Evidence store: turns one agent case into EvidenceRecord objects.

Follows TEAM_INTERFACES.md section 6. Missing stays missing (value None plus
a reason), never 0. No labels are read here.
"""

from dataclasses import dataclass, asdict
from typing import Optional

from echo_iov.evidence.derived import (
    DerivedValue, raw_value, sample_values, FIELD_ABSENT, EMPTY_LIST,
    wd_loss_ratio, e2e_loss_ratio, counters_consistent, recon_gap,
    sample_mean, sample_range, heading_change_max,
    indep_n_reports, indep_loss_mean, indep_diff,
)


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    case_id: str
    group: str
    field: str
    kind: str                      # "observed" or "derived"
    provenance: str                # direct, counter, independent, reported, chain, derived
    family: Optional[str]          # None = counts as no family (see Decision 1)
    value: object                  # number, string, list, or None when missing
    unit: Optional[str]
    availability: str              # "present" or "missing"
    missing_reason: Optional[str]
    derived_from: tuple = ()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["derived_from"] = list(self.derived_from)
        return d


def make_record(case_id: str, group: str, field: str, dv: DerivedValue, *,
                kind: str, provenance: str, family: Optional[str],
                unit: Optional[str] = None, derived_from: tuple = ()) -> EvidenceRecord:
    """Build one record. The ID is '{case_id}:{GROUP}.{field}'."""
    return EvidenceRecord(
        evidence_id=f"{case_id}:{group}.{field}",
        case_id=case_id,
        group=group,
        field=field,
        kind=kind,
        provenance=provenance,
        family=family,
        value=dv.value,
        unit=unit,
        availability="present" if dv.available else "missing",
        missing_reason=dv.missing_reason,
        derived_from=derived_from,
    )


def build_wd_direct(case: dict) -> list:
    """WD_DIRECT group: what the local watchdog overheard (provenance 'direct')."""
    case_id = case["case_id"]
    container = case["raw"]["raw_sources"].get("watchdog_direct_observation")
    fields = [
        ("packets_overheard_received", "packets"),
        ("packets_overheard_forwarded", "packets"),
        ("avg_forwarding_delay_ms", "ms"),
    ]
    return [
        make_record(case_id, "WD_DIRECT", name, raw_value(container, name),
                    kind="observed", provenance="direct",
                    family="overheard_forwarding", unit=unit)
        for name, unit in fields
    ]

def _src(case: dict) -> dict:
    return case["raw"]["raw_sources"]


def _series(container, key: str) -> DerivedValue:
    """A {t_s, value} list as plain values. Absent key / empty list stay missing."""
    if container is None or key not in container or container[key] is None:
        return DerivedValue(None, FIELD_ABSENT)
    vals = sample_values(container[key])
    if not vals:
        return DerivedValue(None, EMPTY_LIST)
    return DerivedValue(vals)


def build_ext_counters(case: dict) -> list:
    cid = case["case_id"]
    c = _src(case).get("other_watchdog_query")
    return [
        make_record(cid, "EXT_COUNTERS", name, raw_value(c, name),
                    kind="observed", provenance="counter",
                    family="end_to_end_delivery", unit="packets")
        for name in ("upstream_sent_counter", "downstream_received_counter")
    ]


def build_ext_watchdogs(case: dict) -> list:
    cid = case["case_id"]
    c = _src(case).get("other_watchdog_query")
    reports = None if c is None else c.get("watchdog_reports")
    if reports is None:
        dv = DerivedValue(None, FIELD_ABSENT)
    elif len(reports) == 0:
        dv = DerivedValue(None, EMPTY_LIST)
    else:
        dv = DerivedValue(reports)
    return [make_record(cid, "EXT_WATCHDOGS", "watchdog_reports", dv,
                        kind="observed", provenance="independent",
                        family="overheard_forwarding")]


def build_queue(case: dict) -> list:
    cid = case["case_id"]
    c = (_src(case).get("node_or_neighbor_query") or {}).get("monitored_node_report")
    return [
        make_record(cid, "QUEUE", "queue_occupancy_percent_samples",
                    _series(c, "queue_occupancy_percent_samples"),
                    kind="observed", provenance="reported",
                    family="reported_conditions", unit="percent"),
        make_record(cid, "QUEUE", "queue_drop_percent",
                    raw_value(c, "queue_drop_percent"),
                    kind="observed", provenance="reported",
                    family="reported_conditions", unit="percent"),
    ]


def build_link(case: dict) -> list:
    cid = case["case_id"]
    s = _src(case)
    rep = (s.get("node_or_neighbor_query") or {}).get("reported_link_quality_window")
    wd = s.get("watchdog_direct_observation")
    return [
        make_record(cid, "LINK", "upstream_to_monitored_rssi_dbm_samples",
                    _series(rep, "upstream_to_monitored_rssi_dbm_samples"),
                    kind="observed", provenance="reported",
                    family="reported_conditions", unit="dBm"),
        make_record(cid, "LINK", "monitored_to_downstream_rssi_dbm_samples",
                    _series(rep, "monitored_to_downstream_rssi_dbm_samples"),
                    kind="observed", provenance="reported",
                    family="reported_conditions", unit="dBm"),
        make_record(cid, "LINK", "watchdog_measured_rssi_from_node_dbm_samples",
                    _series(wd, "watchdog_measured_rssi_from_node_dbm_samples"),
                    kind="observed", provenance="direct",
                    family=None, unit="dBm"),
    ]


def build_mobility(case: dict) -> list:
    cid = case["case_id"]
    s = _src(case)
    mob = (s.get("protocol_message") or {}).get("advertised_mobility_window")
    wd = s.get("watchdog_direct_observation")
    return [
        make_record(cid, "MOBILITY", "observed_route_change_count",
                    raw_value(wd, "observed_route_change_count"),
                    kind="observed", provenance="direct",
                    family=None, unit="count"),
        make_record(cid, "MOBILITY", "speed_samples_mps",
                    _series(mob, "speed_samples_mps"),
                    kind="observed", provenance="reported",
                    family="reported_conditions", unit="m/s"),
        make_record(cid, "MOBILITY", "heading_samples_deg",
                    _series(mob, "heading_samples_deg"),
                    kind="observed", provenance="reported",
                    family="reported_conditions", unit="deg"),
    ]


def build_history(case: dict) -> list:
    cid = case["case_id"]
    c = _src(case).get("blockchain_read")
    return [
        make_record(cid, "HISTORY", name, raw_value(c, name),
                    kind="observed", provenance="chain", family="history")
        for name in ("historical_reputation_score", "historical_por_summary")
    ]

def _raw_list(rec):
    """Value of an EvidenceRecord as a list, or None if missing."""
    return rec.value if rec.availability == "present" else None


def build_derived(case: dict, observed: dict) -> list:
    """DERIVED group. `observed` maps field name -> EvidenceRecord from the
    observed builders, so derived values reuse exactly what agents can see."""
    cid = case["case_id"]

    def eid(group, field):
        return f"{cid}:{group}.{field}"

    def val(field):
        r = observed[field]
        if r.availability == "present":
            return r.value
        # An empty list must stay an empty list so the derived function
        # reports "empty_list" instead of "field_absent".
        return [] if r.missing_reason == "empty_list" else None

    wd = wd_loss_ratio(val("packets_overheard_received"),
                       val("packets_overheard_forwarded"))
    e2e = e2e_loss_ratio(val("upstream_sent_counter"),
                         val("downstream_received_counter"))
    cons = counters_consistent(val("upstream_sent_counter"),
                               val("downstream_received_counter"))
    gap = recon_gap(e2e, wd)
    reports = val("watchdog_reports")
    indep = indep_loss_mean(reports)
    n_rep = indep_n_reports(reports)
    diff = indep_diff(indep, wd)

    wd_in = (eid("WD_DIRECT", "packets_overheard_received"),
             eid("WD_DIRECT", "packets_overheard_forwarded"))
    ctr_in = (eid("EXT_COUNTERS", "upstream_sent_counter"),
              eid("EXT_COUNTERS", "downstream_received_counter"))
    rep_in = (eid("EXT_WATCHDOGS", "watchdog_reports"),)

    spec = [
        ("wd_loss_ratio", wd, "overheard_forwarding", "ratio", wd_in),
        ("e2e_loss_ratio", e2e, "end_to_end_delivery", "ratio", ctr_in),
        ("counters_consistent", cons, "end_to_end_delivery", None, ctr_in),
        ("recon_gap", gap, None, "ratio",
         (eid("DERIVED", "e2e_loss_ratio"), eid("DERIVED", "wd_loss_ratio"))),
        ("indep_n_reports", n_rep, "overheard_forwarding", "count", rep_in),
        ("indep_loss_mean", indep, "overheard_forwarding", "ratio", rep_in),
        ("indep_diff", diff, None, "ratio",
         (eid("DERIVED", "indep_loss_mean"), eid("DERIVED", "wd_loss_ratio"))),
        ("queue_occ_mean", sample_mean(val("queue_occupancy_percent_samples")),
         "reported_conditions", "percent",
         (eid("QUEUE", "queue_occupancy_percent_samples"),)),
        ("rssi_up_mean", sample_mean(val("upstream_to_monitored_rssi_dbm_samples")),
         "reported_conditions", "dBm",
         (eid("LINK", "upstream_to_monitored_rssi_dbm_samples"),)),
        ("rssi_down_mean", sample_mean(val("monitored_to_downstream_rssi_dbm_samples")),
         "reported_conditions", "dBm",
         (eid("LINK", "monitored_to_downstream_rssi_dbm_samples"),)),
        ("rssi_wd_mean", sample_mean(val("watchdog_measured_rssi_from_node_dbm_samples")),
         None, "dBm",
         (eid("LINK", "watchdog_measured_rssi_from_node_dbm_samples"),)),
        ("speed_range", sample_range(val("speed_samples_mps")),
         "reported_conditions", "m/s", (eid("MOBILITY", "speed_samples_mps"),)),
        ("heading_change_max", heading_change_max(val("heading_samples_deg")),
         "reported_conditions", "deg", (eid("MOBILITY", "heading_samples_deg"),)),
    ]
    return [
        make_record(cid, "DERIVED", name, dv, kind="derived", provenance="derived",
                    family=fam, unit=unit, derived_from=src)
        for name, dv, fam, unit, src in spec
    ]

OBSERVED_BUILDERS = {
    "WD_DIRECT": build_wd_direct,
    "EXT_COUNTERS": build_ext_counters,
    "EXT_WATCHDOGS": build_ext_watchdogs,
    "QUEUE": build_queue,
    "LINK": build_link,
    "MOBILITY": build_mobility,
    "HISTORY": build_history,
}


def build_case_evidence(case: dict) -> dict:
    """All evidence for one case: records plus a per-group manifest.

    Returns {"case_id", "window_duration_s", "manifest", "evidence"}.
    evidence is a list of EvidenceRecord (observed first, then derived).
    This is the FULL view. Role views for agents filter it later.
    """
    observed_records = []
    manifest = {}
    for group, builder in OBSERVED_BUILDERS.items():
        recs = builder(case)
        observed_records.extend(recs)
        manifest[group] = ("present"
                           if any(r.availability == "present" for r in recs)
                           else "missing")
    by_field = {r.field: r for r in observed_records}
    derived_records = build_derived(case, by_field)
    return {
        "case_id": case["case_id"],
        "window_duration_s": case["window_duration_s"],
        "manifest": manifest,
        "evidence": observed_records + derived_records,
    }