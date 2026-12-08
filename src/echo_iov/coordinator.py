"""Stage 7 ordered decisions; native evidence and trusted envelopes only."""
from copy import deepcopy
from dataclasses import dataclass

from echo_iov.claim_verification import ACCEPTED, STRENGTH, _account, verify_batch
from echo_iov.rules.catalog import Invocation, RULES, corroborated_blackhole_proof
from echo_iov.rules.config import Thresholds
from echo_iov.rules.context import DecisionContext

KEY_RULES = ('R-F1', 'R-F2', 'R-B1', 'R-B3', 'R-B4', 'R-M1', 'R-M2')
CURRENT = {'overheard_forwarding', 'end_to_end_delivery'}


def _empty_alternative():
    return dict(hypothesis='malicious_consistent', best_claim_id=None,
                note='No accepted diagnostic claim.')


def _failure(case_id, trace_id, error):
    return dict(case_id=case_id, status='execution_failed', diagnosis=None,
                decision_row='D0', decision_basis=[], evidence_ids=[],
                uncertainty_reason='none', justification=f"Decision prevented by {error['code']}.",
                strongest_alternative=_empty_alternative(), benign_untested=[],
                agent_disagreement=False, error=error, trace_id=trace_id)


def _decide(claims, results, rules, *, case_id, trace_id, disagreement, blackhole_evidence=()):
    """Pure table over validated, final accounting. Isolation tests may inject faults."""
    pairs = [(c, r) for c, r in zip(claims, results)
             if r['status'] in ACCEPTED and r.get('diagnostic_eligible')
             and not r.get('duplicate_of')]
    def order(pair):
        c, r = pair
        return (-STRENGTH[r['effective_strength']], RULES.index(c['rule_id']), c['claim_id'])
    pairs.sort(key=order)
    benign = [p for p in pairs if p[0]['rule_id'] in ('R-B1', 'R-B3', 'R-B5')
              and STRENGTH[p[1]['effective_strength']] >= 1]
    malicious = [p for p in pairs if p[0]['hypothesis'] == 'malicious_consistent'
                 and STRENGTH[p[1]['effective_strength']] >= 1]
    strong = [p for p in malicious if p[0]['rule_id'] in ('R-M1', 'R-M2')
              and p[1]['effective_strength'] == 'strong']
    corroborated = [p for p in strong if CURRENT <= set(p[1]['diagnostic_families'])]
    missing = [rid for rid in KEY_RULES if rules[rid]['status'] == 'not_evaluable'
               and rules[rid]['blockers']]
    untested = [cause for rid, cause in (('R-B1', 'link_degradation'),
               ('R-B3', 'queue_congestion'), ('R-B4', 'mobility_route_instability'))
               if rules[rid]['status'] == 'not_evaluable']
    selected, extra = [], set()
    diagnosis, reason = 'inconclusive', 'weak_support'
    if strong and rules['R-F3']['status'] == 'does_not_hold' and rules['R-F3']['outcome'] == 'disagree':
        row, reason = 'D1', 'observer_disagreement'
        selected = [strong[0]] + [(c, r) for c, r in zip(claims, results)
                    if c['rule_id'] == 'R-F3' and r['status'] in ACCEPTED
                    and not r.get('duplicate_of') and c.get('rule_outcome') == 'disagree']
        extra.update(rules['R-F3']['required_evidence'])
        explanation = 'Independent-watchdog disagreement remains alongside strong malicious-pattern support; inconclusive.'
    elif strong and benign:
        row, reason, selected = 'D2', 'conflicting_verified_claims', [strong[0], benign[0]]
        explanation = 'Strong malicious-pattern and at least moderate benign support conflict.'
    elif corroborated and not benign:
        row, diagnosis, reason, selected = 'D3', 'malicious_consistent', 'none', [corroborated[0]]
        explanation = f"Strong {selected[0][0]['cause']} support has local and delivery-counter corroboration; no moderate benign claim remains. Consistent with a pattern, not proof of intent."
    elif blackhole_evidence:
        row, diagnosis, reason = 'D7', 'malicious_consistent', 'none'
        extra.update(blackhole_evidence)
        explanation = (
            'Corroborated blackhole pattern meets the frozen local loss, end-to-end loss, '
            'and reported queue-drop thresholds. Counter reconciliation and watchdog '
            'agreement support the diagnosis.')
    elif benign and not malicious:
        row, diagnosis, reason, selected = 'D4', 'benign', 'none', [benign[0]]
        explanation = f"Verified {selected[0][0]['cause']} support; no moderate or strong malicious claim remains."
    elif missing:
        row, reason = 'D5', 'missing_evidence'
        selected = [(c, r) for c, r in zip(claims, results)
                    if c['claim_type'] == 'evidence_gap' and r['status'] in ACCEPTED
                    and not r.get('duplicate_of')]
        extra.update(e for rid in missing for e in rules[rid]['blockers'])
        explanation = 'Required checks unavailable or unusable: ' + ', '.join(missing) + '; missing is not exclusion.'
    else:
        row = 'D6'
        selected = [next(p for p in pairs if p[0]['hypothesis'] == h)
                    for h in ('benign', 'malicious_consistent')
                    if any(p[0]['hypothesis'] == h for p in pairs)]
        explanation = 'No sufficiently strong, unconflicted support under the decision table.'
    if untested:
        explanation += ' Untested: ' + ', '.join(untested) + '.'
    alternative = _empty_alternative()
    if pairs or blackhole_evidence:
        reference = diagnosis if diagnosis != 'inconclusive' else pairs[0][0]['hypothesis']
        opposite = 'benign' if reference == 'malicious_consistent' else 'malicious_consistent'
        candidate = next((p for p in pairs if p[0]['hypothesis'] == opposite), None)
        alternative = dict(hypothesis=opposite, best_claim_id=candidate[0]['claim_id'] if candidate else None,
                           note='Strongest retained opposite-hypothesis claim.' if candidate else 'No accepted opposite-hypothesis diagnostic claim.')
    return dict(case_id=case_id, status='completed', diagnosis=diagnosis, decision_row=row,
                decision_basis=sorted({c['claim_id'] for c, _ in selected}),
                evidence_ids=sorted(extra | {e for _, r in selected for e in r['validated_evidence_ids']}),
                uncertainty_reason=reason, justification=explanation,
                strongest_alternative=alternative, benign_untested=untested,
                agent_disagreement=disagreement, error=None, trace_id=trace_id)


@dataclass(frozen=True)
class Coordinator:
    thresholds: Thresholds
    name: str = 'stage7-coordinator'
    use_corroborated_blackhole: bool = False

    def __post_init__(self):
        if not isinstance(self.thresholds, Thresholds):
            raise ValueError('validated Thresholds required')

    def coordinate(self, claims, verifier_results, *, case_evidence, trace_id,
                   execution_error=None, submitting_agents=None, initial_visible_ids=None,
                   initial_verifier_results=None, thresholds=None, producer='agents'):
        case_id = case_evidence.get('case_id')
        if execution_error is not None:
            return _failure(case_id, trace_id, execution_error)
        try:
            if thresholds is not self.thresholds:
                raise ValueError('coordinator must share the identical threshold instance')
            if producer not in ('agents', 'stage7-rules-only'):
                raise ValueError('unknown trusted producer')
            if len({c['claim_id'] for c in claims}) != len(claims):
                raise ValueError('unique claim IDs required')
            context = DecisionContext(case_evidence, initial_visible_ids, self.thresholds, trace_id)
            checked = verify_batch(claims, context=context, submitting_agents=submitting_agents)
            initial = initial_verifier_results
            if (not isinstance(initial, list) or len(initial) != len(claims)
                    or any(r.get('target_type') != 'claim' or r.get('target_id') != c['claim_id']
                           for c, r in zip(claims, initial))):
                raise ValueError('ordered frozen initial results required')
            final = [r for r in verifier_results if r.get('target_type') == 'claim']
            if len(final) != len(claims) or [r.get('target_id') for r in final] != [c['claim_id'] for c in claims]:
                raise ValueError('ordered final claim results required')
            safe = deepcopy(checked)
            for c, fresh, before, after, result in zip(claims, checked, initial, final, safe):
                if after['status'] not in (*ACCEPTED, 'rejected', 'unevaluable'):
                    raise ValueError('invalid final status')
                if before['status'] not in ACCEPTED and after != before:
                    raise ValueError('initial rejection/unevaluable result cannot change')
                if after['status'] in ACCEPTED:
                    if fresh['status'] not in ACCEPTED or before['status'] not in ACCEPTED:
                        raise ValueError('unsupported final acceptance')
                    if after['validated_evidence_ids'] != fresh['validated_evidence_ids']:
                        raise ValueError('final evidence mismatch')
                    strength = after['effective_strength']
                    if strength is not None and (strength not in STRENGTH or
                        any(s not in STRENGTH or STRENGTH[strength] > STRENGTH[s]
                            for s in (fresh['effective_strength'], before['effective_strength']))):
                        raise ValueError('final strength exceeds authoritative or initial cap')
                    if strength is None and fresh['effective_strength'] is not None:
                        raise ValueError('diagnostic strength required')
                    result.update(status=after['status'], effective_strength=strength)
                else:
                    if after.get('effective_strength') is not None:
                        raise ValueError('rejected/unevaluable result has diagnostic strength')
                    result.update(status=after['status'], effective_strength=None, diagnostic_families=[], diagnostic_eligible=False)
                result.update(duplicate_of=None, overlap_families=[], family_representatives={})
            invocation = Invocation(context)
            rule_list = [invocation.rule(c['rule_id']) if c['rule_id'] in RULES else None for c in claims]
            _account(claims, safe, rule_list)
            rules = {rid: invocation.rule(rid) for rid in RULES}
            blackhole_evidence = (
                corroborated_blackhole_proof(invocation, rules)
                if self.use_corroborated_blackhole and producer == 'agents' else ())
            # Shape validity is distinct from truth/citation rejection. Authenticate using envelope owners.
            from echo_iov.agents.contracts import Claim
            hypotheses = []
            for c, owner in zip(claims, submitting_agents):
                try:
                    Claim.model_validate(c)
                except ValueError:
                    continue
                if (c['agent'] == owner and c['case_id'] == case_id
                        and c['claim_type'] in ('benign_explanation', 'malicious_pattern')):
                    hypotheses.append((owner, c['hypothesis']))
            disagreement = producer == 'agents' and any(a != b and h != k for a, h in hypotheses for b, k in hypotheses)
            return _decide(claims, safe, rules, case_id=case_id, trace_id=trace_id,
                           disagreement=disagreement, blackhole_evidence=blackhole_evidence)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            return _failure(case_id, trace_id, dict(code='schema_violation', message=str(exc)))


def coordinate(claims, final_results, *, context, execution_error=None, **metadata):
    """Preserve the original DemoThresholds demonstration explicitly."""
    if not isinstance(context.thresholds, Thresholds):
        from echo_iov.stage3_coordinator import coordinate as stage3
        return stage3(claims, final_results, context=context, execution_error=execution_error)
    return Coordinator(context.thresholds).coordinate(claims, final_results,
        case_evidence=context.case, trace_id=context.trace_id, thresholds=context.thresholds,
        initial_visible_ids=context.visible_ids, execution_error=execution_error, **metadata)
