"""Stage 5 verification over native evidence; no model, scoring or decisions.

Caller identity is a positional sequence supplied by the trusted turn owner.
Preparation/metadata failures raise ValueError; claim failures return results.
"""
from collections import defaultdict
from dataclasses import dataclass
import re

from echo_iov.rules.catalog import Invocation, RULES
from echo_iov.rules.config import Thresholds
from echo_iov.rules.context import DecisionContext

STRENGTH = {'weak': 0, 'moderate': 1, 'strong': 2}
OBS = {'R-F1', 'R-F2', 'R-F3', 'R-B2'}
OUTCOMES = {'R-F1': {'low','intermediate','elevated','high'},
    'R-F2': {'consistent','gap','reverse_gap','counters_inconsistent'},
    'R-F3': {'agree','disagree'}, 'R-B2': {'congestion_signs','no_congestion_signs'}}
VARIANTS = {'R-B5': {'local_only','corroborated'}, 'R-M1': {'full','no_external'},
            'R-M2': {'full','benign_checks_missing'}}
CAUSES = dict(zip(('R-B1','R-B3','R-B4','R-B5','R-M1','R-M2','R-M3'),
    ('link_degradation','queue_congestion','mobility_route_instability','normal_operation',
     'blackhole_pattern','unexplained_partial_loss','adverse_history')))
BASE = {'claim_id','case_id','agent','claim_type','hypothesis','cause','basis',
        'rule_id','strength','evidence_ids','statement','unevaluable_rules'}
OPTIONAL = {'rule_outcome','rule_variant'}
ACCEPTED = {'accepted','accepted_downgraded'}


def _shape(c):
    return (isinstance(c, dict) and BASE <= c.keys() <= BASE | OPTIONAL
        and all(type(c[k]) is str for k in BASE - {'strength','evidence_ids','unevaluable_rules'})
        and c['strength'] in (*STRENGTH, None)
        and all(c.get(k) is None or type(c[k]) is str for k in OPTIONAL)
        and type(c['evidence_ids']) is list and all(type(i) is str for i in c['evidence_ids'])
        and type(c['unevaluable_rules']) is list
        and all(type(a) is dict and set(a)=={'rule_id','missing_inputs'}
            and type(a['rule_id']) is str and type(a['missing_inputs']) is list
            and all(type(i) is str for i in a['missing_inputs']) for a in c['unevaluable_rules'])
        and len(c['statement']) <= 300)


def _lineage(context):
    """Check registry graph once, including hidden ancestors; never expose them."""
    done, active = set(), set()
    def visit(eid):
        if eid in active: raise ValueError('cyclic evidence lineage')
        if eid in done: return
        if eid not in context.evidence_by_id: raise ValueError('missing evidence ancestor')
        record=context.evidence_by_id[eid]
        if record.group=='DERIVED':
            if record.kind!='derived' or record.provenance!='derived':
                raise ValueError('invalid derived evidence identity')
        elif record.kind!='observed' or record.derived_from:
            raise ValueError('invalid source evidence identity')
        active.add(eid)
        for parent in context.evidence_by_id[eid].derived_from: visit(parent)
        active.remove(eid)
        done.add(eid)
    for eid in context.evidence_by_id: visit(eid)


def verify_batch(claims, *, context, submitting_agents):
    if not isinstance(context.thresholds, Thresholds): raise ValueError('Stage 4 thresholds required')
    if type(claims) is not list or not isinstance(submitting_agents, (list,tuple)) or len(claims)!=len(submitting_agents):
        raise ValueError('one trusted submitting agent per claim required')
    if any(a not in ('FAA','BNCA','MFAA') for a in submitting_agents):
        raise ValueError('unknown trusted submitting agent')
    _lineage(context)
    invocation = Invocation(context)
    ids = defaultdict(list)
    for index,c in enumerate(claims):
        if isinstance(c,dict) and type(c.get('claim_id')) is str: ids[c['claim_id']].append(index)
    conflicts = {cid for cid,indices in ids.items() if any(
        claims[i] != claims[indices[0]] or submitting_agents[i] != submitting_agents[indices[0]] for i in indices)}
    results, rules = [], []
    for c,sender in zip(claims,submitting_agents):
        out = dict(target_id=c.get('claim_id') if isinstance(c,dict) else None,
            target_type='claim', status='accepted', reasons=[], checks_failed=[],
            validated_evidence_ids=[], effective_strength=None, diagnostic_families=[],
            duplicate_of=None, overlap_families=[], challenge_outcome=None,
            diagnostic_eligible=False, family_representatives={})
        failures=[]
        def fail(check, reason, status='rejected'):
            failures.append((check,reason,status))
        r=None
        if not _shape(c):
            fail('V1','invalid_claim_shape')
        else:
            rid=c['rule_id']; kind=c['claim_type']; evidence=set(c['evidence_ids'])
            visible=context.visible_ids.get(sender, frozenset())
            if (c['case_id']!=context.case['case_id'] or c['agent']!=sender or
                not re.fullmatch(re.escape(f"{c['case_id']}:{sender}:")+r'[1-9][0-9]*',c['claim_id'])):
                fail('V1','case_or_agent_identity')
            if c['claim_id'] in conflicts: fail('V1','conflicting_duplicate_claim_id')
            owner='FAA' if rid.startswith('R-F') else 'BNCA' if rid.startswith('R-B') else 'MFAA'
            if rid not in RULES or owner!=sender: fail('V3','unknown_rule_or_wrong_owner')
            allowed = ('observation' if rid in OBS else 'benign_explanation' if owner=='BNCA' else 'malicious_pattern')
            if kind not in (allowed,'evidence_gap'): fail('V1','role_or_rule_claim_type')
            nondiagnostic=kind in ('observation','evidence_gap')
            if nondiagnostic:
                if c['strength'] is not None: fail('V1','nondiagnostic_strength_must_be_null')
                if (c['hypothesis'],c['cause'])!=('none','none'): fail('V5','incorrect_conclusion')
            elif c['strength'] is None: fail('V1','diagnostic_strength_required')
            if c['basis']!=('observed' if nondiagnostic else 'inferred'): fail('V8','incorrect_basis')
            annotations=c['unevaluable_rules']
            annotation_ids={i for a in annotations for i in a['missing_inputs']}
            for eid in sorted(evidence | annotation_ids):
                if eid not in context.evidence_by_id: fail('V2','unknown_or_wrong_case_evidence')
                elif eid not in visible: fail('V2','evidence_not_delivered')
            if rid in RULES and owner==sender:
                r=invocation.rule(rid)
                # Blockers are authoritative unavailable operands, not all fields read.
                blockers=set(r['blockers'])
                proofs=[set(p) for p in r['alternative_evidence']]
                if r['required_evidence']: proofs.append(set(r['required_evidence']))
                relevant=set().union(*proofs,blockers)
                for a in annotations:
                    arid=a['rule_id']
                    if arid not in RULES or arid not in {rid,*_dependencies(rid)}:
                        fail('V4','irrelevant_unevaluable_annotation'); continue
                    ar=invocation.rule(arid)
                    if (not ar['blockers'] or set(a['missing_inputs'])!=set(ar['blockers'])
                        or len(a['missing_inputs'])!=len(set(a['missing_inputs']))):
                        fail('V4','incorrect_unevaluable_annotation')
                    elif not set(ar['blockers']) <= visible:
                        fail('V2','annotation_not_delivered')
                if len({a['rule_id'] for a in annotations})!=len(annotations):
                    fail('V1','duplicate_unevaluable_annotation')
                if evidence-relevant: fail('V2','irrelevant_citation')
                out['validated_evidence_ids']=sorted(evidence & relevant & visible & context.evidence_by_id.keys())
                if kind=='evidence_gap':
                    if r['status']!='not_evaluable' or not blockers: fail('V4','rule_has_no_evidence_gap')
                    if c.get('rule_outcome') is not None or c.get('rule_variant') is not None:
                        fail('V5','gap_asserts_conclusion')
                    if not any(a['rule_id']==rid and set(a['missing_inputs'])==blockers for a in annotations):
                        fail('V4','gap_requires_exact_blockers')
                    if not blockers <= visible: fail('V2','gap_blockers_not_delivered','unevaluable')
                else:
                    if r['status']=='not_evaluable': fail('V4','rule_not_evaluable','unevaluable')
                    elif r['status']=='does_not_hold' and rid not in OBS: fail('V4','rule_does_not_hold')
                    if kind=='observation':
                        if c.get('rule_outcome') not in OUTCOMES.get(rid,()): fail('V5','invalid_rule_outcome')
                        if r['status']!='not_evaluable' and c.get('rule_outcome')!=r['outcome']: fail('V5','incorrect_rule_outcome')
                        if c.get('rule_variant') not in (None,'standard'): fail('V5','incorrect_rule_variant')
                    else:
                        expected='benign' if rid.startswith('R-B') else 'malicious_consistent'
                        if (c['hypothesis'],c['cause'])!=(expected,CAUSES.get(rid)): fail('V5','incorrect_conclusion')
                        if c.get('rule_outcome') is not None: fail('V5','diagnostic_asserts_outcome')
                        named=rid in ('R-B5','R-M1','R-M2')
                        if c.get('rule_variant') not in VARIANTS.get(rid,{None,'standard'}):
                            fail('V5','invalid_rule_variant')
                        if ((named and c.get('rule_variant') is None) or
                            (c.get('rule_variant') is not None and r['status']=='holds' and c['rule_variant']!=r['variant'])):
                            fail('V5','incorrect_rule_variant')
                    if r['status']!='not_evaluable':
                        # Missing checks in degraded proofs must also be known to the agent.
                        required_blockers=blockers if r['variant'] in ('no_external','benign_checks_missing') else set()
                        if not any(p <= evidence and required_blockers <= (evidence|annotation_ids) for p in proofs):
                            fail('V2','missing_required_citation','unevaluable')
                        if not required_blockers <= visible: fail('V2','degraded_blockers_not_delivered','unevaluable')
            if failures:
                out['status']='rejected' if any(s=='rejected' for _,_,s in failures) else 'unevaluable'
            elif not nondiagnostic:
                cap=r['strength_cap']
                out['effective_strength']=min((c['strength'],cap),key=STRENGTH.__getitem__)
                if out['effective_strength']!=c['strength']:
                    out['status']='accepted_downgraded'
                    out['reasons']=['strength_capped_'+cap]
                out['diagnostic_families']=_positive_families(context,c,r)
                out['diagnostic_eligible']=True
        if failures:
            ordered=sorted(set(failures))
            out['status']='rejected' if any(s=='rejected' for _,_,s in ordered) else 'unevaluable'
            out['checks_failed']=sorted({k for k,_,_ in ordered})
            out['reasons']=[reason for _,reason,_ in ordered]
        results.append(out); rules.append(r)
    _account(claims,results,rules)
    return results


def _dependencies(rid):
    from echo_iov.rules.catalog import DEPS
    result=set()
    for dep in DEPS.get(rid,[]): result.add(dep); result.update(_dependencies(dep))
    return result


def _positive_families(context,c,r):
    # B4's alternative route-only proof must not inherit reported alternatives.
    if c['rule_id']=='R-B4':
        return sorted({context.evidence_by_id[e].family for e in c['evidence_ids']
                       if context.evidence_by_id[e].family} & set(r['diagnostic_families'] or ['reported_conditions']))
    return sorted(r['diagnostic_families'])


def _account(claims,results,rules):
    groups=defaultdict(list)
    for i,(c,out,r) in enumerate(zip(claims,results,rules)):
        if out['status'] not in ACCEPTED: continue
        key=(c['hypothesis'],c['cause'],c['rule_id'],r['variant'],r['outcome'],tuple(sorted(set(c['evidence_ids']))))
        groups[key].append(i)
    for indices in groups.values():
        best=min(indices,key=lambda i:(-STRENGTH.get(results[i]['effective_strength'],-1),claims[i]['claim_id'],i))
        for i in indices:
            if i!=best:
                results[i]['duplicate_of']=claims[best]['claim_id']
                results[i]['diagnostic_eligible']=False
    retained=[i for i,r in enumerate(results) if r['diagnostic_eligible']]
    buckets=defaultdict(list)
    for i in retained:
        for family in results[i]['diagnostic_families']:
            buckets[claims[i]['hypothesis'],family].append(i)
    representatives={key:claims[min(indices,key=lambda i:(
        -STRENGTH[results[i]['effective_strength']],RULES.index(claims[i]['rule_id']),claims[i]['claim_id']))]['claim_id']
        for key,indices in buckets.items()}
    for i in retained:
        families=set(results[i]['diagnostic_families'])
        results[i]['family_representatives']={f:representatives[claims[i]['hypothesis'],f] for f in sorted(families)}
        results[i]['overlap_families']=sorted(set().union(*(families & set(results[j]['diagnostic_families'])
            for j in retained if i!=j and claims[i]['hypothesis']==claims[j]['hypothesis'])))


@dataclass(frozen=True)
class ClaimVerifier:
    """B component adapter; configuration is injected, never silently loaded."""
    thresholds: Thresholds
    name: str = 'stage5-catalog-verifier'

    def __post_init__(self):
        if not isinstance(self.thresholds,Thresholds): raise ValueError('validated Thresholds required')

    def verify_claims(self,claims,*,visible_ids,case_evidence,submitting_agents=None,thresholds=None):
        if thresholds is not None and thresholds is not self.thresholds:
            raise ValueError('agents and verifier must share the same threshold instance')
        return verify_batch(claims,context=DecisionContext(case_evidence,visible_ids,self.thresholds),
                            submitting_agents=submitting_agents)
