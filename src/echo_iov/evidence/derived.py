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


@dataclass(frozen=True)
class DerivedValue:
    """Result of one derived feature: either a value or a reason it is missing."""
    value: Optional[Union[float, bool]]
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