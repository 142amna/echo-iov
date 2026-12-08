"""C-local Stage 3 context. Inputs are A's prepared native evidence only."""
from dataclasses import dataclass, field
from math import isfinite
from echo_iov.evidence.store import EvidenceRecord


def numeric(value):
    return type(value) in (int, float) and isfinite(value)


@dataclass(frozen=True)
class DemoThresholds:
    # Fixture choices, selected without dataset fitting. Never calibrated.
    loss_low: float = 0.125
    loss_mod: float = 0.5
    loss_high: float = 0.875
    rssi_weak: float = -80.0
    loss_unit: str = 'ratio'
    rssi_unit: str = 'dBm'
    config_id: str = 'stage3-demo-v1-provisional-uncalibrated'

    def __post_init__(self):
        if not all(numeric(v) for v in (self.loss_low, self.loss_mod, self.loss_high, self.rssi_weak)):
            raise ValueError('thresholds must be finite numbers, excluding bool')
        if not 0 <= self.loss_low < self.loss_mod < self.loss_high <= 1:
            raise ValueError('require 0 <= low < mod < high <= 1')
        if self.loss_unit != 'ratio' or self.rssi_unit != 'dBm':
            raise ValueError('threshold units must be ratio and dBm')


@dataclass
class DecisionContext:
    case: dict
    visible_ids: dict
    thresholds: DemoThresholds = field(default_factory=DemoThresholds)
    trace_id: str = 'standalone-stage3'
    evidence_by_id: dict = field(init=False)

    def __post_init__(self):
        records = self.case['evidence']
        self.evidence_by_id = {}
        for r in records:
            if not isinstance(r, EvidenceRecord) or r.case_id != self.case['case_id']:
                raise ValueError('expected same-case native EvidenceRecord')
            if r.evidence_id != f'{r.case_id}:{r.group}.{r.field}' or r.evidence_id in self.evidence_by_id:
                raise ValueError('invalid or duplicate evidence identity')
            self.evidence_by_id[r.evidence_id] = r
        self.visible_ids = {a: frozenset(ids) for a, ids in self.visible_ids.items()}

    def record(self, suffix):
        return self.evidence_by_id.get(f"{self.case['case_id']}:{suffix}")
