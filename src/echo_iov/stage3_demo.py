"""Standalone C slice demonstration, not D's pipeline/trace or a baseline runner."""
import argparse
import json
from math import isclose
from dataclasses import asdict
from pathlib import Path
from echo_iov.data.leakage_guard import check_no_leakage
from echo_iov.evidence.store import build_case_evidence
from echo_iov.evidence.views import view_for
from echo_iov.rules.context import DecisionContext
from echo_iov.rules.engine import evaluate_rule
from echo_iov.verifier import verify_claims
from echo_iov.coordinator import coordinate


def synthetic_case(rx=8, fwd=4, up=-85, down=-60):
    def samples(v):
        return [] if v is None else [{'t_s': 0, 'value': v}]
    return build_case_evidence({'case_id': 'c_synthetic', 'window_duration_s': 12, 'raw': {'raw_sources': {
        'watchdog_direct_observation': {'packets_overheard_received': rx, 'packets_overheard_forwarded': fwd},
        'node_or_neighbor_query': {'reported_link_quality_window': {
            'upstream_to_monitored_rssi_dbm_samples': samples(up),
            'monitored_to_downstream_rssi_dbm_samples': samples(down)}}}}})


def delivered_context(case):
    # These lists are the actual demonstration delivery, not backend.log inference.
    delivered = {a: view_for(a, case['evidence']) for a in ('FAA', 'BNCA', 'MFAA')}
    check_no_leakage({a: [r.to_dict() for r in records] for a, records in delivered.items()})
    return DecisionContext(case, {a: {r.evidence_id for r in records} for a, records in delivered.items()})


def handwritten_claim(context, n=1, evidence_id=None, strength='moderate'):
    cid = context.case['case_id']
    return dict(claim_id=f'{cid}:BNCA:{n}', case_id=cid, agent='BNCA',
                claim_type='benign_explanation', hypothesis='benign', cause='link_degradation',
                basis='inferred', rule_id='R-B1', strength=strength,
                evidence_ids=[evidence_id or f'{cid}:DERIVED.rssi_up_mean'],
                statement='Reported RSSI supports a possible weak-link explanation.', unevaluable_rules=[])


def demonstrate(case, source, four_claims=False):
    context = delivered_context(case)
    rule = evaluate_rule(case, 'R-B1', context=context)
    proof = next(iter(rule['required_evidence']), None)
    claims = [handwritten_claim(context, evidence_id=proof)]
    if four_claims:
        claims += [handwritten_claim(context, 2, f"{case['case_id']}:DERIVED.fabricated"),
                   handwritten_claim(context, 3, f"{case['case_id']}:WD_DIRECT.packets_overheard_received"),
                   handwritten_claim(context, 4, strength='strong')]
    results = verify_claims(claims, context=context)
    return dict(source=source, thresholds=asdict(context.thresholds),
                rules=[evaluate_rule(case, r, context=context) for r in ('R-F1', 'R-B1')],
                claims=claims, verification=results,
                decision=coordinate(claims, results, context=context))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train-file', type=Path)
    parser.add_argument('--samples-dir', type=Path, help='Match supplied role views to TRAIN, then use regenerated authoritative evidence')
    args = parser.parse_args()
    if args.samples_dir and not args.train_file:
        parser.error('--samples-dir requires --train-file for authoritative reconstruction')
    outputs = [demonstrate(synthetic_case(), 'synthetic fixture', True)]
    if args.train_file:
        if args.train_file.name != 'medium_train_sft.jsonl':
            parser.error('only medium_train_sft.jsonl is permitted')
        # Adapter boundary: scoring tuple member is immediately discarded, never sent to C.
        from echo_iov.data.loader import parse_record
        with args.train_file.open(encoding='utf-8') as stream:
            safe = parse_record(next(stream), args.train_file.name)[0]
        check_no_leakage(safe)
        outputs.append(demonstrate(build_case_evidence(safe), 'first real TRAIN case; restricted output, not a correctness score'))
    if args.samples_dir:
        pending = {}
        for path in sorted(args.samples_dir.glob('*.json')):
            doc = json.loads(path.read_text(encoding='utf-8'))
            check_no_leakage(doc)
            pending[doc['case_id']] = (path.name, doc)
        with args.train_file.open(encoding='utf-8') as stream:
            for line in stream:
                safe = parse_record(line, args.train_file.name)[0]
                if safe['case_id'] not in pending:
                    continue
                name, doc = pending.pop(safe['case_id'])
                full = build_case_evidence(safe)
                expected = {a: [r.to_dict() for r in view_for(a, full['evidence'])]
                            for a in ('FAA', 'BNCA', 'MFAA')}
                # Exported Python means may differ by tiny float rounding. This
                # comparison audits exports only; rule comparisons use no epsilon.
                for a, records in expected.items():
                    supplied = {r['evidence_id']: r for r in doc['views'][a]}
                    if set(supplied) != {r['evidence_id'] for r in records}:
                        raise ValueError('sample view ID coverage mismatch')
                    for record in records:
                        other = supplied[record['evidence_id']]
                        if set(record) != set(other):
                            raise ValueError('sample record shape mismatch')
                        for key, value in record.items():
                            if value == other[key]:
                                continue
                            if not (key == 'value' and type(value) in (int, float) and
                                    type(other[key]) in (int, float) and
                                    isclose(value, other[key], rel_tol=1e-14, abs_tol=1e-12)):
                                raise ValueError('sample differs from authoritative TRAIN record')
                outputs.append(demonstrate(full, name + ': TRAIN-matched role views; regenerated authoritative evidence'))
                if not pending:
                    break
        if pending:
            raise ValueError('sample case IDs not found in TRAIN')
    print(json.dumps(outputs, indent=2))


if __name__ == '__main__':
    main()
