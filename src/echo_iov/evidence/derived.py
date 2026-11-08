"""Derived features, computed in Python (never by the LLM).

Every function returns a DerivedValue. A missing result carries a reason and
a value of None. It is never converted to 0.
Formulas follow DATASET_SCHEMA.md section 7.
"""

from dataclasses import dataclass
from typing import Optional

# Reasons follow TEAM_INTERFACES.md section 6.
INPUT_MISSING = "input_missing"
ZERO_DENOMINATOR = "zero_denominator"


@dataclass(frozen=True)
class DerivedValue:
    """Result of one derived feature: either a value or a reason it is missing."""
    value: Optional[float]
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