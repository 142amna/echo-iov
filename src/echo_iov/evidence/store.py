"""Evidence store: turns one agent case into EvidenceRecord objects.

Follows TEAM_INTERFACES.md section 6. Missing stays missing (value None plus
a reason), never 0. No labels are read here.
"""

from dataclasses import dataclass, asdict
from typing import Optional

from echo_iov.evidence.derived import DerivedValue, raw_value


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