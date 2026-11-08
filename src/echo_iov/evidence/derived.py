"""Derived features, computed in Python (never by the LLM).

Every function returns a DerivedValue. A missing result carries a reason and
a value of None. It is never converted to 0.
Formulas follow DATASET_SCHEMA.md section 7.
"""

from dataclasses import dataclass
from typing import Optional, Union

# Reasons follow TEAM_INTERFACES.md section 6.
INPUT_MISSING = "input_missing"
ZERO_DENOMINATOR = "zero_denominator"
FIELD_ABSENT = "field_absent"
NULL_VALUE = "null_value"

EMPTY_LIST = "empty_list"


@dataclass(frozen=True)
class DerivedValue:
    """Result of one derived feature: either a value or a reason it is missing."""
    value: Optional[Union[float, bool, str]]
    missing_reason: Optional[str] = None

    @property
    def available(self) -> bool:
        return self.value is not None


def wd_loss_ratio(received: Optional[int], forwarded: Optional[int]) -> DerivedValue:
    """Local watchdog loss: 1 - forwarded / received.

    received:  packets_overheard_received (watchdog saw them arrive at the node)
    forwarded: packets_overheard_forwarded (watchdog saw the node send them on)
    """
    if received is None or forwarded is None:
        return DerivedValue(None, INPUT_MISSING)
    if received == 0:
        return DerivedValue(None, ZERO_DENOMINATOR)
    return DerivedValue(1 - forwarded / received)

def e2e_loss_ratio(upstream_sent: Optional[int],
                   downstream_received: Optional[int]) -> DerivedValue:
    """End-to-end loss: 1 - downstream_received / upstream_sent.

    Can be NEGATIVE when downstream_received > upstream_sent. We do not clamp
    it; counters_consistent() flags that situation instead.
    """
    if upstream_sent is None or downstream_received is None:
        return DerivedValue(None, INPUT_MISSING)
    if upstream_sent == 0:
        return DerivedValue(None, ZERO_DENOMINATOR)
    return DerivedValue(1 - downstream_received / upstream_sent)


def counters_consistent(upstream_sent: Optional[int],
                        downstream_received: Optional[int]) -> DerivedValue:
    """True if the next hop did not receive more than was sent toward the node.

    No division here, so sent = 0 is fine (0 <= 0 is consistent).
    """
    if upstream_sent is None or downstream_received is None:
        return DerivedValue(None, INPUT_MISSING)
    return DerivedValue(downstream_received <= upstream_sent)


def recon_gap(e2e: DerivedValue, wd: DerivedValue) -> DerivedValue:
    """e2e_loss_ratio - wd_loss_ratio.

    Takes two DerivedValue objects (not raw numbers) so that a missing input
    propagates as missing instead of being treated as 0.
    """
    if not e2e.available or not wd.available:
        return DerivedValue(None, INPUT_MISSING)
    return DerivedValue(e2e.value - wd.value)

def sample_mean(samples: Optional[list]) -> DerivedValue:
    """Mean of a list of numbers. Used for queue and RSSI series."""
    if samples is None:
        return DerivedValue(None, INPUT_MISSING)
    if len(samples) == 0:
        return DerivedValue(None, EMPTY_LIST)
    return DerivedValue(sum(samples) / len(samples))


def sample_range(samples: Optional[list]) -> DerivedValue:
    """max - min of a list of numbers. Needs at least 2 samples."""
    if samples is None:
        return DerivedValue(None, INPUT_MISSING)
    if len(samples) == 0:
        return DerivedValue(None, EMPTY_LIST)
    if len(samples) < 2:
        return DerivedValue(None, INPUT_MISSING)
    return DerivedValue(max(samples) - min(samples))


def _circular_diff(a: float, b: float) -> float:
    """Smallest angle between two headings in degrees (0 to 180)."""
    d = abs(a - b) % 360
    return min(d, 360 - d)


def heading_change_max(headings: Optional[list]) -> DerivedValue:
    """Largest circular change between consecutive heading samples (degrees)."""
    if headings is None:
        return DerivedValue(None, INPUT_MISSING)
    if len(headings) == 0:
        return DerivedValue(None, EMPTY_LIST)
    if len(headings) < 2:
        return DerivedValue(None, INPUT_MISSING)
    changes = [_circular_diff(a, b) for a, b in zip(headings, headings[1:])]
    return DerivedValue(max(changes))

def sample_values(items: Optional[list]) -> Optional[list]:
    """Turn [{'t_s': .., 'value': ..}, ...] into [value, ...].

    - None stays None (key absent).
    - Items with a missing/None value are skipped, never replaced by 0.
    - Time offsets are dropped.
    """
    if items is None:
        return None
    values = []
    for item in items:
        if isinstance(item, dict) and item.get("value") is not None:
            values.append(item["value"])
    return values

def indep_n_reports(reports: Optional[list]) -> DerivedValue:
    """Number of independent watchdog reports. An empty list means the group is missing."""
    if reports is None:
        return DerivedValue(None, FIELD_ABSENT)
    if len(reports) == 0:
        return DerivedValue(None, EMPTY_LIST)
    return DerivedValue(len(reports))


def indep_loss_mean(reports: Optional[list]) -> DerivedValue:
    """Mean loss (1 - fwd/rx) over reports that have rx > 0."""
    if reports is None:
        return DerivedValue(None, FIELD_ABSENT)
    if len(reports) == 0:
        return DerivedValue(None, EMPTY_LIST)
    losses = []
    for rep in reports:
        r = wd_loss_ratio(rep.get("packets_overheard_received"),
                          rep.get("packets_overheard_forwarded"))
        if r.available:          # unusable reports are skipped, never counted as 0
            losses.append(r.value)
    if not losses:
        return DerivedValue(None, INPUT_MISSING)
    return DerivedValue(sum(losses) / len(losses))


def indep_diff(indep: DerivedValue, wd: DerivedValue) -> DerivedValue:
    """|indep_loss_mean - wd_loss_ratio|. Missing if either input is missing."""
    if not indep.available or not wd.available:
        return DerivedValue(None, INPUT_MISSING)
    return DerivedValue(abs(indep.value - wd.value))


def raw_value(container: Optional[dict], key: str) -> DerivedValue:
    """Pass a raw field through, keeping 'absent' and 'null' distinct from real values."""
    if container is None or key not in container:
        return DerivedValue(None, FIELD_ABSENT)
    if container[key] is None:
        return DerivedValue(None, NULL_VALUE)
    return DerivedValue(container[key])