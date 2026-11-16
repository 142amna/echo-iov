"""C-local Stage 3 D0/D4/D5/D6 coordinator; no malicious decision path."""
from echo_iov.rules.engine import evaluate_rule
from echo_iov.verifier import verify_claims


def coordinate(claims, final_results, *, context, execution_error=None):
    out = dict(case_id=context.case['case_id'], status='completed', diagnosis='inconclusive',
               decision_row='D6', decision_basis=[], evidence_ids=[], uncertainty_reason='weak_support',
               justification='No sufficiently strong verified support in the two-rule slice.',
               strongest_alternative={'hypothesis': 'malicious_consistent', 'best_claim_id': None,
                                      'note': 'Malicious rules are outside this slice.'},
               benign_untested=['queue_congestion', 'mobility_route_instability', 'normal_operation'],
               agent_disagreement=False, error=None, trace_id=context.trace_id,
               outside_slice_rules=['R-F2', 'R-F3', 'R-B2', 'R-B3', 'R-B4', 'R-B5', 'R-M1', 'R-M2', 'R-M3'])
    try:
        if execution_error is not None:
            out.update(status='execution_failed', diagnosis=None, decision_row='D0',
                       uncertainty_reason='none', error=execution_error,
                       justification='Decision prevented by execution failure.')
            return out
        # Bind results to these claims/context; do not permit forged accepted results.
        ids = [c.get('claim_id') for c in claims if isinstance(c, dict)]
        if len(ids) != len(claims) or any(not isinstance(i, str) for i in ids) or len(set(ids)) != len(ids):
            raise ValueError('missing or duplicate claim identity in slice submission')
        verified = verify_claims(claims, context=context)
        if final_results != verified:
            raise ValueError('verification results do not match current claims/context')
        rules = [evaluate_rule(context.case, r, context=context) for r in ('R-F1', 'R-B1')]
        eligible = sorted((r for r in verified if r['status'] in ('accepted', 'accepted_downgraded') and
                           r['effective_strength'] == 'moderate'), key=lambda r: r['target_id'])
        if eligible:
            best = eligible[0]
            out.update(diagnosis='benign', decision_row='D4', uncertainty_reason='none',
                       decision_basis=[best['target_id']], evidence_ids=best['validated_evidence_ids'],
                       justification='Verified reported weak-link explanation; moderate cap. No qualifying malicious support exists in this slice; malicious rules remain untested.')
        elif any(r['status'] == 'not_evaluable' for r in rules):
            out.update(decision_row='D5', uncertainty_reason='missing_evidence',
                       evidence_ids=sorted({i for r in rules for i in r['missing_inputs']}),
                       justification='R-F1 or R-B1 inputs unavailable or unusable; missing does not exclude a cause.')
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        out.update(status='execution_failed', diagnosis=None, decision_row='D0',
                   decision_basis=[], evidence_ids=[], uncertainty_reason='none',
                   error={'code': 'schema_violation', 'message': str(exc)},
                   justification='Prepared input/configuration or verification contract prevents a decision.')
    return out
