"""Bounded Stage 6: immutable initial snapshot, authoritative checks, no upgrades.

Envelope owners, delivery sets and shown targets are trusted caller metadata.
Claim/challenge text is never an authentication source. No evidence is fetched.
"""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import re

from echo_iov.claim_verification import (
    ACCEPTED, STRENGTH, _account, _dependencies, _positive_families, _shape, verify_batch,
)
from echo_iov.rules.catalog import Invocation, RULES
from echo_iov.rules.config import Thresholds
from echo_iov.rules.context import DecisionContext

ROLES = ('FAA', 'BNCA', 'MFAA')
DISPUTES = {'rule_condition_false', 'omitted_evidence',
            'missing_required_evidence', 'source_reliability'}
FIELDS = {'challenge_id', 'target_claim_id', 'dispute_type', 'disputed_rule',
          'evidence_ids', 'rationale', 'agent'}


def eligible(claim, result):
    return (claim['claim_type'] in ('benign_explanation', 'malicious_pattern')
            and result['status'] in ACCEPTED and not result.get('duplicate_of')
            and result.get('effective_strength') in STRENGTH)


def _proofs(rule):
    return [set(p) for p in rule['alternative_evidence']] + (
        [set(rule['required_evidence'])] if rule['required_evidence'] else [])


def _references(rule):
    return set(rule['blockers']).union(*_proofs(rule))


def _key(claim, rule):
    return (claim['hypothesis'], claim['cause'], claim['rule_id'], rule['variant'],
            rule['outcome'], tuple(sorted(set(claim['evidence_ids']))))


@dataclass(frozen=True)
class ChallengeResolver:
    thresholds: Thresholds
    name: str = 'stage6-challenge-resolver'

    def __post_init__(self):
        if not isinstance(self.thresholds, Thresholds):
            raise ValueError('validated Thresholds required')

    def resolve(self, challenges, *, claims, claim_results, visible_ids,
                case_evidence, submitting_agents, claim_submitting_agents,
                initial_visible_ids, shown_claim_ids, thresholds=None,
                config='FULL', phase='B'):
        if thresholds is not None and thresholds is not self.thresholds:
            raise ValueError('agents, verifier and resolver must share threshold instance')
        if (type(challenges) is not list or not isinstance(submitting_agents, (list, tuple))
                or len(challenges) != len(submitting_agents)
                or any(a not in ROLES for a in submitting_agents)):
            raise ValueError('one trusted submitting agent per challenge required')
        if (type(claims) is not list or not all(_shape(c) for c in claims)
                or len({c['claim_id'] for c in claims}) != len(claims)):
            raise ValueError('unique well-shaped initial claims required')
        if (type(claim_results) is not list or len(claims) != len(claim_results)
                or [r.get('target_id') for r in claim_results] != [c['claim_id'] for c in claims]
                or any(r.get('target_type') != 'claim' for r in claim_results)):
            raise ValueError('ordered initial claim results required')
        if not all(a in visible_ids and a in initial_visible_ids and a in shown_claim_ids for a in ROLES):
            raise ValueError('complete trusted delivery and shown-target metadata required')
        if any(not set(initial_visible_ids[a]) <= set(visible_ids[a]) for a in ROLES):
            raise ValueError('initial delivery cannot be lost or replaced')
        context = DecisionContext(case_evidence, initial_visible_ids, self.thresholds)
        # Reuse V1-V8 and preparation checks, with ORIGINAL target delivery/owners.
        checked = verify_batch(claims, context=context, submitting_agents=claim_submitting_agents)
        for c, owner, result in zip(claims, claim_submitting_agents, claim_results):
            if c['agent'] != owner or c['case_id'] != case_evidence['case_id']:
                raise ValueError('initial claim envelope mismatch')
            if result.get('status') not in (*ACCEPTED, 'rejected', 'unevaluable'):
                raise ValueError('invalid initial verification status')
            if result['status'] in ACCEPTED and c['claim_type'] in ('benign_explanation', 'malicious_pattern'):
                if result.get('effective_strength') not in STRENGTH:
                    raise ValueError('diagnostic initial strength required')
        invocation = Invocation(context)
        rules = [invocation.rule(c['rule_id']) if c['rule_id'] in RULES else None for c in claims]
        by_id = {c['claim_id']: i for i, c in enumerate(claims)}
        initial = deepcopy(claim_results)
        final = deepcopy(initial)
        ids, submissions = defaultdict(list), defaultdict(set)
        for i, (ch, owner) in enumerate(zip(challenges, submitting_agents)):
            if not isinstance(ch, dict) or type(ch.get('challenge_id')) is not str:
                raise ValueError('identifiable challenge required')
            ids[ch['challenge_id']].append(i)
            submissions[owner].add(ch['challenge_id'])
        conflicts = {cid for cid, indices in ids.items() if any(
            challenges[i] != challenges[indices[0]] or submitting_agents[i] != submitting_agents[indices[0]]
            for i in indices)}
        effects = defaultdict(list)
        output = []
        for ch, owner in zip(challenges, submitting_agents):
            out = dict(target_id=ch['challenge_id'], target_type='challenge', status='rejected',
                       challenge_outcome='invalid', reasons=[], checks_failed=[],
                       validated_evidence_ids=[], effective_strength=None, diagnostic_families=[],
                       diagnostic_eligible=False, duplicate_of=None, overlap_families=[],
                       family_representatives={})
            errors = []
            if (set(ch) != FIELDS or any(type(ch.get(k)) is not str for k in FIELDS - {'evidence_ids'})
                    or type(ch.get('evidence_ids')) is not list
                    or not all(type(e) is str for e in ch.get('evidence_ids', []))):
                errors.append('invalid_challenge_shape')
            if len(submissions[owner]) > 1:
                errors.append('challenge_limit_exceeded')
                out['protocol_issue'] = 'schema_violation'
            if ch['challenge_id'] in conflicts:
                errors.append('conflicting_challenge_id')
                out['protocol_issue'] = 'schema_violation'
            if config != 'FULL' or phase != 'B': errors.append('wrong_config_or_phase')
            if not errors:
                if (ch['agent'] != owner or not re.fullmatch(
                        re.escape(f"{context.case['case_id']}:{owner}:ch") + r'[1-9][0-9]*', ch['challenge_id'])):
                    errors.append('challenger_identity_mismatch')
                if ch['dispute_type'] not in DISPUTES: errors.append('invalid_dispute_type')
                index = by_id.get(ch['target_claim_id'])
                if index is None or not eligible(claims[index], initial[index]):
                    errors.append('ineligible_target')
                elif claims[index]['agent'] == owner:
                    errors.append('self_challenge')
                elif ch['target_claim_id'] not in shown_claim_ids[owner]:
                    errors.append('target_not_shown')
                if index is not None:
                    c = claims[index]
                    if ch['disputed_rule'] not in {c['rule_id'], *_dependencies(c['rule_id'])}:
                        errors.append('unrelated_disputed_rule')
            if not errors:
                cited = set(ch['evidence_ids'])
                disputed = invocation.rule(ch['disputed_rule'])
                target = rules[index]
                relevant = _references(disputed) | invocation.operand_reads[ch['disputed_rule']]
                # Source objections may name the delivered source behind a summary.
                def ancestors(eid):
                    for parent in context.evidence_by_id[eid].derived_from:
                        if parent not in relevant:
                            relevant.add(parent); ancestors(parent)
                for eid in list(relevant):
                    if eid in context.evidence_by_id: ancestors(eid)
                # Omitted target citations remain relevant to proof/access objections.
                if ch['disputed_rule'] == c['rule_id']:
                    relevant.update(c['evidence_ids'])
                    relevant.update(e for a in c['unevaluable_rules'] for e in a['missing_inputs'])
                if not cited: errors.append('challenge_requires_evidence')
                if any(e not in context.evidence_by_id or e not in visible_ids[owner] for e in cited):
                    errors.append('evidence_not_delivered_or_unknown')
                if cited - relevant: errors.append('irrelevant_challenge_evidence')
                out['validated_evidence_ids'] = sorted(cited & relevant & set(visible_ids[owner]) & context.evidence_by_id.keys())
            if errors:
                out['reasons'] = sorted(set(errors)); out['checks_failed'] = ['C1']
            else:
                outcome, reason, cap = _effect(ch, cited, c, initial[index], checked[index],
                                               target, disputed, context,
                                               invocation.operand_reads[c['rule_id']])
                out.update(status='accepted', challenge_outcome=outcome, reasons=[reason])
                if outcome in ('confirmed_reject', 'confirmed_downgrade'):
                    effects[_key(c, target)].append((outcome, reason, cap))
                    out['consistency_defect'] = True
            output.append(out)
        # All objections compare with INITIAL state; reject wins, otherwise min cap.
        for i, (c, r) in enumerate(zip(claims, final)):
            if r['status'] not in ACCEPTED or rules[i] is None: continue
            corrections = effects.get(_key(c, rules[i]), [])
            if not corrections: continue
            r['reasons'] = sorted(set(r['reasons']) | {reason for _, reason, _ in corrections})
            if any(outcome == 'confirmed_reject' for outcome, _, _ in corrections):
                r.update(status='rejected', effective_strength=None, diagnostic_families=[], diagnostic_eligible=False)
            else:
                cap = min([r['effective_strength'], c['strength']] + [cap for _, _, cap in corrections], key=STRENGTH.__getitem__)
                if cap != r['effective_strength']:
                    r['status'] = 'accepted_downgraded'
                r.update(effective_strength=cap,
                         diagnostic_families=_positive_families(context, c, rules[i]))
        if effects:
            for c, r in zip(claims, final):
                r.update(duplicate_of=None, overlap_families=[], family_representatives={},
                         diagnostic_eligible=r['status'] in ACCEPTED and c['claim_type'] in ('benign_explanation', 'malicious_pattern'))
            _account(claims, final, rules)
        # Return accounting changes too, even where status/strength did not change.
        return output + [r for before, r in zip(initial, final) if before != r]


def _effect(ch, cited, claim, initial, checked, target, disputed, context, operand_ids):
    kind = ch['dispute_type']
    unchanged = ('not_confirmed', 'already_accounted_for_or_not_proven', None)
    # A complete decisive contradiction must be supplied, not a lone unrelated ID.
    contradiction = (target['status'] == 'does_not_hold'
                     and any(p and p <= cited for p in _proofs(target))
                     and any(p and p <= cited for p in _proofs(disputed)))
    mismatch = (target['status'] == 'holds' and claim.get('rule_variant') is not None
                and claim['rule_variant'] != target['variant']
                and ch['disputed_rule'] == claim['rule_id']
                and any(p and p <= cited for p in _proofs(target)))
    if kind in ('rule_condition_false', 'omitted_evidence') and contradiction:
        return 'confirmed_reject', 'mandatory_condition_false', None
    if kind == 'rule_condition_false' and mismatch:
        return 'confirmed_reject', 'mandatory_variant_mismatch', None
    cap = target['strength_cap']
    lower = cap in STRENGTH and STRENGTH[cap] < STRENGTH[initial['effective_strength']]
    if kind == 'source_reliability':
        # The catalog owns reliability caps; free-text allegations have no effect.
        def reported_source(eid):
            record = context.evidence_by_id[eid]
            return record.provenance in ('reported', 'chain') or any(reported_source(p) for p in record.derived_from)
        reliability_evidence = any(reported_source(e) for e in cited)
        if checked['status'] in ACCEPTED and lower and reliability_evidence:
            return 'confirmed_downgrade', 'authoritative_reliability_cap', cap
        return unchanged
    if kind == 'omitted_evidence' and lower and target['status'] == 'holds':
        if any(p and p <= cited for p in _proofs(target)):
            return 'confirmed_downgrade', 'recomputed_variant_cap', cap
    if kind == 'missing_required_evidence':
        required = _references(target)
        annotations = {e for a in claim['unevaluable_rules'] for e in a['missing_inputs']}
        delivered = context.visible_ids[claim['agent']]
        proof_missing = not any(p <= set(claim['evidence_ids']) & delivered for p in _proofs(target))
        blockers_missing = not set(target['blockers']) <= (set(claim['evidence_ids']) | annotations) & delivered
        proven = bool(cited & (required - (set(claim['evidence_ids']) & delivered)))
        proven = proven or bool(cited & set(target['blockers']))
        unavailable = {eid for eid in operand_ids if eid not in context.evidence_by_id
                       or context.evidence_by_id[eid].availability != 'present'}
        proven = proven or bool(cited & unavailable)
        if proven:
            if target['status'] == 'not_evaluable' or proof_missing or blockers_missing:
                return 'confirmed_reject', 'challenge_missing_required_evidence', None
            if lower and target['variant'] in ('local_only', 'no_external', 'benign_checks_missing'):
                return 'confirmed_downgrade', 'missing_evidence_variant_cap', cap
    return unchanged
