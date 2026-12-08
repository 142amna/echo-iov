"""C-local Stage 4 settings. JSON syntax is valid YAML; stdlib loading only."""
from dataclasses import dataclass, fields
import json
from echo_iov.rules.context import DemoThresholds, numeric


@dataclass(frozen=True)
class Thresholds(DemoThresholds):
    recon: float = .1
    agree: float = .1
    qo: float = 80
    qd: float = 10
    expl: float = .5
    rc: int = 2
    spd: float = 5
    head: float = 45
    rep: float = .4
    b0: float = 1
    b0_enabled: bool = False
    use_history: bool = True
    config_id: str = 'stage4-provisional'

    def __post_init__(self):
        super().__post_init__()
        for name, lo, hi, strict in [('recon',0,1,False),('agree',0,1,False),
                ('qo',0,100,False),('qd',0,100,False),('expl',0,1,True),
                ('spd',0,float('inf'),True),('head',0,180,True),
                ('rep',0,1,False),('b0',0,1,False)]:
            v = getattr(self,name)
            if not numeric(v) or not (lo < v <= hi if strict else lo <= v <= hi):
                raise ValueError('invalid threshold: '+name)
        if type(self.rc) is not int or self.rc < 1:
            raise ValueError('rc must be an integer >=1 changes/window')
        if type(self.use_history) is not bool or type(self.b0_enabled) is not bool:
            raise ValueError('configuration switches must be Boolean')
        if not isinstance(self.config_id,str) or not self.config_id:
            raise ValueError('config_id required')


def load_thresholds(path):
    with open(path,encoding='utf-8') as f:
        artifact=json.load(f)
    values=artifact['thresholds']
    if set(values) != {f.name for f in fields(Thresholds)}:
        raise ValueError('threshold configuration keys must match exactly')
    return Thresholds(**values)


def b0_prediction(loss, thresholds):
    """Predicate only; D owns the eventual baseline runner."""
    if not thresholds.b0_enabled or not numeric(loss) or not 0 <= loss <= 1:
        return 'inconclusive'
    return 'malicious_consistent' if loss > thresholds.b0 else 'benign'
