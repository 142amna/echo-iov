"""Only R-F1 and R-B1. Consume A's values; validate operands/lineage privately."""
from echo_iov.rules.context import numeric
from echo_iov.evidence.derived import sample_mean, wd_loss_ratio

LINKS = (('rssi_up_mean', 'upstream_to_monitored_rssi_dbm_samples'),
         ('rssi_down_mean', 'monitored_to_downstream_rssi_dbm_samples'))


def present(r, unit):
    return r is not None and r.availability == 'present' and r.unit == unit


def checked_derived(context, field, parents, unit, family):
    r = context.record('DERIVED.' + field)
    expected = tuple(f"{context.case['case_id']}:{p}" for p in parents)
    if r is not None and (r.derived_from != expected or r.kind != 'derived' or
                          r.provenance != 'derived' or r.family != family):
        raise ValueError('prepared evidence lineage/provenance mismatch: ' + field)
    return r


def link_operands(context):
    results = []
    for field, source in LINKS:
        raw = context.record('LINK.' + source)
        r = checked_derived(context, field, ['LINK.' + source], 'dBm', 'reported_conditions')
        valid = (present(raw, 'dBm') and raw.provenance == 'reported' and
                 raw.family == 'reported_conditions' and isinstance(raw.value, list) and
                 bool(raw.value) and all(numeric(v) for v in raw.value) and
                 present(r, 'dBm') and numeric(r.value))
        if valid and r.value != sample_mean(raw.value).value:
            raise ValueError("prepared RSSI value disagrees with A lineage")
        results.append((r, valid))
    return results


def evaluate_stage3_rule(case, rule_id, *, context):
    if case is not context.case:
        raise ValueError('case must be the context prepared object')
    t = context.thresholds
    out = dict(rule_id=rule_id, case_id=case['case_id'], status='not_evaluable',
               supports='none', value_summary={}, required_evidence=[], missing_inputs=[],
               strength_cap=None, families=[], explanation='')
    if rule_id == 'R-F1':
        parents = ['WD_DIRECT.packets_overheard_received', 'WD_DIRECT.packets_overheard_forwarded']
        raw = [context.record(p) for p in parents]
        loss = checked_derived(context, 'wd_loss_ratio', parents, 'ratio', 'overheard_forwarding')
        valid_counts = all(present(r, 'packets') and type(r.value) is int and r.value >= 0 for r in raw)
        valid = valid_counts and raw[0].value > 0 and raw[1].value <= raw[0].value
        if valid and present(loss, 'ratio') and numeric(loss.value) and 0 <= loss.value <= 1:
            if loss.value != wd_loss_ratio(raw[0].value, raw[1].value).value:
                raise ValueError('prepared loss disagrees with A lineage')
            v = loss.value
            band = 'low' if v <= t.loss_low else 'intermediate' if v < t.loss_mod else 'elevated' if v < t.loss_high else 'high'
            out.update(status='holds', value_summary={'wd_loss_ratio': v, 'band': band},
                       required_evidence=[loss.evidence_id], families=['overheard_forwarding'],
                       explanation=f'Local observed loss {v} is {band}; observation only, not a diagnosis or trigger.')
        else:
            out.update(missing_inputs=[f"{case['case_id']}:{p}" for p in parents] + [f"{case['case_id']}:DERIVED.wd_loss_ratio"],
                       explanation='Local counters/loss unavailable or invalid (including zero denominator); never imputed to zero.')
    elif rule_id == 'R-B1':
        operands = link_operands(context)
        weak = [r for r, valid in operands if valid and r.value <= t.rssi_weak]
        if weak:
            r = weak[0]
            out.update(status='holds', supports='link_degradation', strength_cap='moderate',
                       required_evidence=[r.evidence_id], families=['reported_conditions'],
                       value_summary={r.field: r.value, 'provenance': 'reported'},
                       explanation=f'Reported {r.field} {r.value} dBm <= {t.rssi_weak} dBm: possible weak-link explanation, not causal proof.')
        elif all(valid for _, valid in operands):
            out.update(status='does_not_hold', required_evidence=[r.evidence_id for r, _ in operands],
                       explanation='Both available reported RSSI means exceed the weak threshold.')
        else:
            out.update(missing_inputs=[f"{case['case_id']}:DERIVED.{field}" for (field, _), (_, valid) in zip(LINKS, operands) if not valid],
                       explanation='No known weak side and at least one unavailable/invalid side; cannot exclude weak link.')
    else:
        raise ValueError('rule outside Stage 3 slice: ' + rule_id)
    return out


def evaluate_rule(case, rule_id, *, context):
    from echo_iov.rules.catalog import evaluate_catalog
    return evaluate_catalog(case, rule_id, context=context)
