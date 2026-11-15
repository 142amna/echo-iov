"""Public rule settings only; never expose calibration audits or case evidence."""
from echo_iov.agents.config import ROOT
from echo_iov.rules.config import Thresholds, load_thresholds


def resolve_thresholds(thresholds=None):
    if thresholds is None:
        return load_thresholds(ROOT / 'config' / 'thresholds.yaml')
    if not isinstance(thresholds, Thresholds):
        raise ValueError('expected validated Stage 4 Thresholds, not an arbitrary artifact')
    return thresholds


def public_rule_policy(thresholds):
    t = resolve_thresholds(thresholds)
    units = {'loss_low':'ratio','loss_mod':'ratio','loss_high':'ratio',
             'recon':'ratio','agree':'ratio','rssi_weak':'dBm','qo':'percent','qd':'percent',
             'expl':'dimensionless','rc':'changes/window','spd':'m/s','head':'deg','rep':'ratio'}
    return {'config_id':t.config_id,'use_history':t.use_history,
            'thresholds':{k:{'value':getattr(t,k),'unit':unit} for k,unit in units.items()},
            'limitations':['Queue loss explanation is a provisional compatible-denominator heuristic.',
                          'Mobility and history are weak indicators; caps are not probabilities.']}
