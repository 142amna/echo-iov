"""Stage 5 entry point with the preserved Stage 3 B1 demo compatibility path."""
import re
from echo_iov.rules.engine import evaluate_rule, link_operands

KEYS = {'claim_id', 'case_id', 'agent', 'claim_type', 'hypothesis', 'cause', 'basis',
        'rule_id', 'strength', 'evidence_ids', 'statement', 'unevaluable_rules'}
STRENGTH = {'weak': 0, 'moderate': 1, 'strong': 2}


def verify_claims(claims, *, context, submitting_agent='BNCA', submitting_agents=None):
    from echo_iov.rules.config import Thresholds
    if isinstance(context.thresholds, Thresholds):
        from echo_iov.claim_verification import verify_batch
        return verify_batch(claims, context=context, submitting_agents=submitting_agents)
    return verify_stage3_claims(claims, context=context, submitting_agent=submitting_agent)


def verify_stage3_claims(claims, *, context, submitting_agent='BNCA'):
    """submitting_agent is authenticated caller metadata, never read from claim text."""
    results = []
    for c in claims:
        out = dict(target_id=c.get('claim_id') if isinstance(c, dict) else None,
                   target_type='claim', status='rejected', reasons=[], checks_failed=[],
                   validated_evidence_ids=[], effective_strength=None, duplicate_of=None,
                   overlap_families=[], challenge_outcome=None)
        def fail(reason, check, status='rejected'):
            out.update(status=status, reasons=[reason], checks_failed=[check])
        shape = (isinstance(c, dict) and set(c) == KEYS and
                 all(isinstance(c[k], str) for k in KEYS - {'evidence_ids', 'unevaluable_rules'}) and
                 isinstance(c['evidence_ids'], list) and all(isinstance(i, str) for i in c['evidence_ids']) and
                 c['unevaluable_rules'] == [] and c['strength'] in STRENGTH and len(c['statement']) <= 300)
        if not shape:
            fail('invalid_slice_claim_shape', 'V1')
        elif (c['case_id'] != context.case['case_id'] or c['agent'] != submitting_agent or
              not re.fullmatch(re.escape(f"{c['case_id']}:{c['agent']}:") + r'[1-9][0-9]*', c['claim_id'])):
            fail('case_or_agent_identity', 'V1')
        elif c['rule_id'] != 'R-B1' or c['agent'] != 'BNCA':
            fail('rule_outside_slice_or_wrong_owner', 'V3')
        elif any(i not in context.evidence_by_id for i in c['evidence_ids']):
            fail('unknown_or_wrong_case_evidence', 'V2')
        elif any(i not in context.visible_ids.get(submitting_agent, ()) for i in c['evidence_ids']):
            fail('evidence_not_delivered', 'V2')
        elif (c['claim_type'], c['hypothesis'], c['cause'], c['basis']) != ('benign_explanation', 'benign', 'link_degradation', 'inferred'):
            fail('incorrect_conclusion_or_basis', 'V5/V8')
        else:
            rule = evaluate_rule(context.case, 'R-B1', context=context)
            candidates = {r.evidence_id for r, valid in link_operands(context) if valid and r.value <= context.thresholds.rssi_weak}
            relevant = {f"{context.case['case_id']}:DERIVED.{field}" for field in ('rssi_up_mean', 'rssi_down_mean')}
            if any(i not in relevant for i in c['evidence_ids']):
                fail('irrelevant_citation', 'V2')
            elif not c['evidence_ids']:
                fail('missing_required_citation', 'V2', 'unevaluable')
            elif rule['status'] != 'holds':
                fail('rule_' + rule['status'], 'V4', 'unevaluable' if rule['status'] == 'not_evaluable' else 'rejected')
            elif not set(c['evidence_ids']) <= candidates:
                fail('citation_not_a_weak_link_proof', 'V2')
            else:
                capped = c['strength'] == 'strong'
                out.update(status='accepted_downgraded' if capped else 'accepted',
                           reasons=['strength_capped_moderate_reported_only'] if capped else [],
                           effective_strength='moderate' if capped else c['strength'],
                           validated_evidence_ids=sorted(set(c['evidence_ids'])))
        results.append(out)
    return results
