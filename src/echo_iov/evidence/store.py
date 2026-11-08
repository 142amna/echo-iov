"""Evidence store: turns one agent case into EvidenceRecord objects.

Follows TEAM_INTERFACES.md section 6. Missing stays missing (value None plus
a reason), never 0. No labels are read here.
"""

from dataclasses import dataclass, asdict
from typing import Optional

from echo_iov.evidence.derived import (
    DerivedValue, raw_value, sample_values, FIELD_ABSENT, EMPTY_LIST,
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