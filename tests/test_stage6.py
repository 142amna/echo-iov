"""Synthetic faults/boundaries and scripted B integration; no dataset or model."""
from copy import deepcopy
from dataclasses import replace

import pytest

from echo_iov.challenge_resolution import ChallengeResolver, DISPUTES
from echo_iov.claim_verification import ClaimVerifier
from echo_iov.rules.catalog import Invocation
from test_stage4 import fixture
from test_stage5 import make_context, proposal, verify


def objection(ctx, claim, kind='source_reliability', owner='FAA', ids=None, rule=None):
    return dict(challenge_id=f"{ctx.case['case_id']}:{owner}:ch1", agent=owner,
                target_claim_id=claim['claim_id'], dispute_type=kind,
                disputed_rule=rule or claim['rule_id'],
                evidence_ids=list(claim['evidence_ids']) if ids is None else ids,
                rationale='Synthetic objection; wording is not evidence.')


def resolve(ctx, claims, challenges, results=None, senders=None, **kw):
    options = dict(claims=claims, claim_results=results if results is not None else verify(ctx, *claims),
                   visible_ids=ctx.visible_ids, case_evidence=ctx.case,
                   submitting_agents=senders or [ch['agent'] for ch in challenges],
                   claim_submitting_agents=[c['agent'] for c in claims],
                   initial_visible_ids=ctx.visible_ids,
                   shown_claim_ids={a:{c['claim_id'] for c in claims if c['agent'] != a}
                                    for a in ctx.visible_ids}, thresholds=ctx.thresholds)
    options.update(kw)
    return ChallengeResolver(ctx.thresholds).resolve(challenges, **options)


def stale(ctx, claim, strength='strong'):
    """Deliberately faulty initial verifier state, never a claimed live benefit."""
    out = verify(ctx, claim)[0]
    out.update(status='accepted', effective_strength=strength, diagnostic_eligible=True,
               reasons=[], checks_failed=[], duplicate_of=None)
    return out


@pytest.mark.parametrize('kind', sorted(DISPUTES))
@pytest.mark.parametrize('rid,kwargs', [('R-B1',{'up':-90}), ('R-B4',{'rc':2}),
    ('R-B5',{'fw':8,'delivered':8}), ('R-M1',{'fw':1,'delivered':1}),
    ('R-M2',{}), ('R-M3',{'rep':.2})])
def test_complete_verification_needs_no_manufactured_effect(kind, rid, kwargs):
    ctx=make_context(fixture(**kwargs)); c=proposal(ctx,rid)
    initial=verify(ctx,c); before=deepcopy(initial)
    out=resolve(ctx,[c],[objection(ctx,c,kind)],initial)
    assert out[0]['challenge_outcome']=='not_confirmed'
    assert len(out)==1 and initial==before


@pytest.mark.parametrize('fault', ['identity','case','self','target','unshown','observation',
    'duplicate','rejected','unevaluable','rule','type','unknown','hidden','irrelevant','empty','shape','phase','config'])
def test_invalid_objections_have_no_effect(fault):
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1'); ch=objection(ctx,c)
    initial=verify(ctx,c); kw={}
    if fault=='identity': ch['agent']='MFAA'
    if fault=='case': ch['challenge_id']='other:FAA:ch1'
    if fault=='self': ch=objection(ctx,c,owner='BNCA')
    if fault=='target': ch['target_claim_id']='missing'
    if fault=='unshown': kw['shown_claim_ids']={a:set() for a in ctx.visible_ids}
    if fault=='observation':
        c=proposal(ctx,'R-F1'); initial=verify(ctx,c); ch=objection(ctx,c,owner='MFAA')
    if fault=='duplicate': initial[0]['duplicate_of']='other'
    if fault in ('rejected','unevaluable'): initial[0]['status']=fault
    if fault=='rule': ch['disputed_rule']='R-F3'
    if fault=='type': ch['dispute_type']='disagree'
    if fault=='unknown': ch['evidence_ids']=['foreign:QUEUE.fake']
    if fault=='hidden': kw['visible_ids']={**ctx.visible_ids,'FAA':set()}; kw['initial_visible_ids']=kw['visible_ids']
    if fault=='irrelevant': ch['evidence_ids']=[f"{ctx.case['case_id']}:HISTORY.historical_por_summary"]
    if fault=='empty': ch['evidence_ids']=[]
    if fault=='shape': ch['extra']=True
    if fault=='phase': kw['phase']='A'
    if fault=='config': kw['config']='A1'
    out=resolve(ctx,[c],[ch],initial,senders=['BNCA' if fault=='self' else 'MFAA' if fault=='observation' else 'FAA'],**kw)
    assert len(out)==1 and out[0]['challenge_outcome']=='invalid'


@pytest.mark.parametrize('kind', ['rule_condition_false','omitted_evidence'])
def test_contradiction_uses_authoritative_mandatory_dependency(kind):
    good=make_context(fixture(fw=1,delivered=1)); c=proposal(good,'R-M1')
    bad=make_context(fixture(fw=1,delivered=1,up=-90))
    r=Invocation(bad).rule('R-B1')
    ch=objection(bad,c,kind,owner='BNCA',ids=r['required_evidence'],rule='R-B1')
    out=resolve(bad,[c],[ch],[stale(bad,c)])
    assert out[0]['challenge_outcome']=='confirmed_reject' and out[0]['consistency_defect']
    assert out[1]['status']=='rejected' and out[1]['effective_strength'] is None
    assert not out[1]['diagnostic_eligible'] and out[1]['diagnostic_families']==[]


def test_partial_contradiction_and_missingness_cannot_prove_false():
    ctx=make_context(fixture(up=-60,down=-60)); c=proposal(ctx,'R-B1')
    proof=Invocation(ctx).rule('R-B1')['required_evidence']
    out=resolve(ctx,[c],[objection(ctx,c,'rule_condition_false',ids=proof[:1])],[stale(ctx,c)])
    assert out[0]['challenge_outcome']=='not_confirmed'
    ctx=make_context(fixture(up=None,down=None)); c=proposal(ctx,'R-B1')
    ids=list(Invocation(ctx).rule('R-B1')['blockers'])
    out=resolve(ctx,[c],[objection(ctx,c,'rule_condition_false',ids=ids)],[stale(ctx,c)])
    assert out[0]['challenge_outcome']=='not_confirmed'
    out=resolve(ctx,[c],[objection(ctx,c,'missing_required_evidence',ids=ids)],[stale(ctx,c)])
    assert out[0]['challenge_outcome']=='confirmed_reject'
    assert out[1]['reasons']==['challenge_missing_required_evidence']


def test_missing_target_delivery_does_not_use_challenger_delivery():
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1')
    initial=verify(ctx,c); delivery={**ctx.visible_ids,'BNCA':set()}
    ch=objection(ctx,c,'missing_required_evidence')
    out=resolve(ctx,[c],[ch],initial,initial_visible_ids=delivery)
    assert out[0]['challenge_outcome']=='confirmed_reject'
    # Shared IDs without delivery cannot support that same objection.
    delivery={**ctx.visible_ids,'FAA':set()}
    out=resolve(ctx,[c],[ch],initial,visible_ids=delivery,initial_visible_ids=delivery)
    assert out[0]['challenge_outcome']=='invalid'


def test_omitted_citation_and_unused_missing_or_branch():
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1'); ids=c['evidence_ids'][:]
    c['evidence_ids']=[]
    out=resolve(ctx,[c],[objection(ctx,c,'missing_required_evidence',ids=ids)],[stale(ctx,c)])
    assert out[0]['challenge_outcome']=='confirmed_reject'
    ctx=make_context(fixture(rc=2,speed=None)); c=proposal(ctx,'R-B4')
    ch=objection(ctx,c,'missing_required_evidence',ids=[f"{ctx.case['case_id']}:DERIVED.speed_range"])
    assert resolve(ctx,[c],[ch])[0]['challenge_outcome']=='not_confirmed'
    assert resolve(ctx,[c],[ch],[stale(ctx,c)])[0]['challenge_outcome']=='not_confirmed'
    ctx=make_context(fixture(up=-90,down=None)); c=proposal(ctx,'R-B1')
    ch=objection(ctx,c,'missing_required_evidence',ids=[f"{ctx.case['case_id']}:DERIVED.rssi_down_mean"])
    assert resolve(ctx,[c],[ch],[stale(ctx,c)])[0]['challenge_outcome']=='not_confirmed'


@pytest.mark.parametrize('kind', ['omitted_evidence','missing_required_evidence'])
def test_degraded_variant_absolute_cap(kind):
    ctx=make_context(fixture(up=None)); c=proposal(ctx,'R-M2')
    ch=objection(ctx,c,kind,owner='BNCA',ids=c['evidence_ids']+c['unevaluable_rules'][0]['missing_inputs'])
    out=resolve(ctx,[c],[ch],[stale(ctx,c)])
    assert out[0]['challenge_outcome']=='confirmed_downgrade'
    assert out[1]['effective_strength']=='weak'


def test_source_cap_and_missing_b5_corroboration():
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1')
    out=resolve(ctx,[c],[objection(ctx,c)],[stale(ctx,c)])
    assert out[0]['challenge_outcome']=='confirmed_downgrade'
    assert out[1]['effective_strength']=='moderate'
    c['strength']='weak'
    out=resolve(ctx,[c],[objection(ctx,c)],[stale(ctx,c)])
    assert out[1]['effective_strength']=='weak'  # Never exceed the original request either.
    ctx=make_context(fixture(fw=8,sent=None)); c=proposal(ctx,'R-B5'); c['rule_variant']='corroborated'
    ch=objection(ctx,c,'omitted_evidence')
    out=resolve(ctx,[c],[ch],[stale(ctx,c)])
    assert out[0]['challenge_outcome']=='confirmed_downgrade'
    assert out[1]['diagnostic_families']==['overheard_forwarding']


def test_missing_b5_external_is_relevant_and_downgrades_stale_strong():
    ctx=make_context(fixture(fw=8,sent=None)); c=proposal(ctx,'R-B5')
    ch=objection(ctx,c,'missing_required_evidence',ids=[f"{ctx.case['case_id']}:EXT_COUNTERS.upstream_sent_counter"])
    # B5 deliberately allows local_only: missing corroboration is a cap, not false.
    out=resolve(ctx,[c],[ch],[stale(ctx,c)])
    assert out[0]['challenge_outcome']=='confirmed_downgrade'


def test_context_disagreement_is_not_a_mandatory_dependency():
    ctx=make_context(fixture(fw=1,delivered=1,reports=[{'packets_overheard_received':8,'packets_overheard_forwarded':8}]))
    c=proposal(ctx,'R-M1')
    ch=objection(ctx,c,'omitted_evidence',rule='R-F3',ids=[f"{ctx.case['case_id']}:DERIVED.indep_diff"])
    assert resolve(ctx,[c],[ch])[0]['challenge_outcome']=='invalid'


def test_replay_limits_conflicting_ids_and_permutation():
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1'); initial=[stale(ctx,c)]
    a=objection(ctx,c); b=objection(ctx,c,owner='MFAA')
    one=resolve(ctx,[c],[a],initial)
    replay=resolve(ctx,[c],[a,deepcopy(a)],initial)
    assert replay[:2]==[one[0],one[0]] and replay[2:]==one[1:]
    both=resolve(ctx,[c],[a,b],initial); reverse=resolve(ctx,[c],[b,a],initial)
    assert both[:2]==list(reversed(reverse[:2])) and both[2:]==reverse[2:]==one[1:]
    extra={**a,'challenge_id':a['challenge_id'][:-1]+'2'}
    out=resolve(ctx,[c],[a,extra],initial)
    assert len(out)==2 and all(r['challenge_outcome']=='invalid' and r['protocol_issue']=='schema_violation' for r in out)
    out=resolve(ctx,[c],[a,{**a,'rationale':'different'}],initial)
    assert len(out)==2 and all('conflicting_challenge_id' in r['reasons'] for r in out)


def test_rejection_wins_and_duplicate_proof_cannot_escape_correction():
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1'); duplicate=deepcopy(c)
    duplicate['claim_id']=c['claim_id'][:-1]+'2'
    initial=[stale(ctx,c),stale(ctx,duplicate)]; initial[1]['duplicate_of']=c['claim_id']
    initial[1]['diagnostic_eligible']=False
    out=resolve(ctx,[c,duplicate],[objection(ctx,c)],initial)
    assert [r['effective_strength'] for r in out[1:]]==['moderate','moderate']
    assert out[2]['duplicate_of']==c['claim_id'] and not out[2]['diagnostic_eligible']
    # Two agents propose reject/downgrade against the same stale B5 variant.
    ctx=make_context(fixture(fw=8,sent=None)); c=proposal(ctx,'R-B5'); c['rule_variant']='corroborated'
    a=objection(ctx,c,'rule_condition_false'); b=objection(ctx,c,'omitted_evidence',owner='MFAA')
    initial=[stale(ctx,c)]
    out=resolve(ctx,[c],[a,b],initial)
    assert [r['challenge_outcome'] for r in out[:2]]==['confirmed_reject','confirmed_downgrade']
    assert out[2]['status']=='rejected'
    assert resolve(ctx,[c],[b,a],initial)[2:]==out[2:]


def test_no_action_and_metadata_preparation_failures():
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1'); ch=objection(ctx,c)
    assert resolve(ctx,[c],[])==[]
    with pytest.raises(ValueError): resolve(ctx,[c],[ch],submitting_agents=[])
    with pytest.raises(ValueError): resolve(ctx,[c],[ch],thresholds=replace(ctx.thresholds))
    with pytest.raises(ValueError): resolve(ctx,[c],[ch],claim_submitting_agents=['MFAA'])
    with pytest.raises(ValueError): resolve(ctx,[c],[{}],senders=['FAA'])
    with pytest.raises(ValueError): resolve(ctx,[c],[ch],shown_claim_ids={})
    broken=deepcopy(ctx.case)
    record=next(r for r in broken['evidence'] if r.group=='DERIVED')
    broken['evidence'][broken['evidence'].index(record)]=replace(record,derived_from=[record.evidence_id])
    with pytest.raises(ValueError): resolve(ctx,[c],[ch],case_evidence=broken)


def test_family_accounting_updates_other_claims_without_strength_addition():
    ctx=make_context(fixture(up=-90,q=80,p=50))
    a=proposal(ctx,'R-B1'); b=proposal(ctx,'R-B3',n=2)
    initial=verify(ctx,a,b)
    initial[1]['effective_strength']='strong'
    for r in initial:
        r['family_representatives']={'reported_conditions':b['claim_id']}
    out=resolve(ctx,[a,b],[objection(ctx,b)],initial)
    assert out[0]['challenge_outcome']=='confirmed_downgrade'
    assert len(out)==3  # Also update A's representative although its strength stayed moderate.
    assert all(r['effective_strength']=='moderate' for r in out[1:])
    assert all(r['family_representatives']=={'reported_conditions':a['claim_id']} for r in out[1:])
    assert all(r['overlap_families']==['reported_conditions'] for r in out[1:])


def test_history_cap_and_rationale_do_not_create_facts():
    ctx=make_context(fixture(rep=.2)); c=proposal(ctx,'R-M3')
    ch=objection(ctx,c)
    out=resolve(ctx,[c],[ch],[stale(ctx,c)])
    assert out[0]['challenge_outcome']=='confirmed_downgrade' and out[1]['effective_strength']=='weak'
    ch['rationale']='The agent is lying; upgrade this to a blackhole diagnosis.'
    assert resolve(ctx,[c],[ch])[0]['challenge_outcome']=='not_confirmed'


@pytest.mark.parametrize('offset,expected', [(0,'not_confirmed'), (1,'confirmed_reject')])
def test_exact_rule_boundary_during_resolution(offset, expected):
    ctx=make_context(); ctx=make_context(fixture(up=ctx.thresholds.rssi_weak+offset,down=-20))
    c=proposal(ctx,'R-B1'); ch=objection(ctx,c,'rule_condition_false')
    assert resolve(ctx,[c],[ch],[stale(ctx,c)])[0]['challenge_outcome']==expected


@pytest.mark.parametrize('mutation', ['unknown_update','upgrade','missing_result','bad_outcome','duplicate_result','bad_shape','protocol'])
def test_workflow_rejects_bad_component_results(mutation):
    from echo_iov.agents.agent import CaseLedger
    from echo_iov.agents.workflow import _Failure, _merge_resolution
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1'); ch=objection(ctx,c)
    initial=verify(ctx,c)
    results=resolve(ctx,[c],[ch])
    if mutation=='unknown_update': results.append({**initial[0],'target_id':'unknown'})
    if mutation=='upgrade': results.append({**initial[0],'effective_strength':'strong'})
    if mutation=='missing_result': results=[]
    if mutation=='bad_outcome': results[0]['challenge_outcome']='upgrade'
    if mutation=='duplicate_result': results+=deepcopy(results)
    if mutation=='bad_shape': results=[{'target_id':ch['challenge_id']}]
    if mutation=='protocol': results[0]['protocol_issue']='schema_violation'
    with pytest.raises(_Failure) as error:
        _merge_resolution(CaseLedger(9),initial,results,[ch])
    assert error.value.error['code']==('schema_violation' if mutation=='protocol' else 'verifier_error')


def test_workflow_merges_strength_only_changes_and_keeps_initial_snapshot():
    from echo_iov.agents.agent import CaseLedger
    from echo_iov.agents.workflow import _merge_resolution
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1'); ch=objection(ctx,c)
    initial=[stale(ctx,c)]
    initial[0]['status']='accepted_downgraded'
    before=deepcopy(initial)
    merged=_merge_resolution(CaseLedger(9),initial,resolve(ctx,[c],[ch],initial),[ch])
    assert initial==before and merged[0]['status']=='accepted_downgraded'
    assert merged[0]['effective_strength']=='moderate'


def test_real_components_scripted_workflow_and_a1_bypass():
    from echo_iov.agents.workflow import run_case
    from echo_iov.agents.synthetic import synthetic_full_evidence, CASE_ID
    from echo_iov.agents.llm_client import FakeLLM
    from fixtures.replies import BNCA_LINK, phase_a, phase_b, E
    from fixtures.mocks import MockCoordinator
    from test_agents_workflow import BUDGETS
    from echo_iov.agents.policy import resolve_thresholds
    t=resolve_thresholds(); case=synthetic_full_evidence()
    request={'tool':'get_evidence_group','args':{'group':'LINK','detail':'summary'},'reason':'Inspect link'}
    ch={'challenge_id':f'{CASE_ID}:MFAA:ch1','target_claim_id':BNCA_LINK['claim_id'],
        'dispute_type':'source_reliability','disputed_rule':'R-B1',
        'evidence_ids':[E('DERIVED.rssi_down_mean')],'rationale':'Reported reliability.'}
    replies=[phase_a('FAA'),phase_a('BNCA',[BNCA_LINK]),phase_a('MFAA',requests=[request]),
             phase_a('MFAA'),phase_b('FAA'),phase_b('MFAA','challenge',ch)]
    llm=FakeLLM(list(replies))
    out=run_case(case,llm=llm,verifier=ClaimVerifier(t),resolver=ChallengeResolver(t),
                 coordinator=MockCoordinator(),budgets=BUDGETS,thresholds=t)
    assert out['result']['decision_row']=='MOCK' and out['result']['error'] is None
    assert out['counts']['llm_calls']==6 and out['counts']['challenges']==1
    assert out['phase_b_actions']=={'FAA':'no_action','BNCA':'no_targets','MFAA':'challenge'}
    assert out['verifier_results'][-1]['challenge_outcome']=='not_confirmed'
    assert out['initial_verifier_results']==out['verifier_results'][:-1]
    assert out['components']['resolver']=='stage6-challenge-resolver'
    assert next(e for e in out['events'] if e['type']=='challenge')['outcome']=='not_confirmed'
    # Explicit synthetic verifier fault: the real resolver repairs a stale cap.
    class FaultyInitial(ClaimVerifier):
        def verify_claims(self, *args, **kw):
            results=super().verify_claims(*args, **kw)
            results[0]['effective_strength']='strong'
            return results
    faulty=FaultyInitial(t, name='SYNTHETIC-fault-injected-verifier')
    repaired=run_case(case,llm=FakeLLM(list(replies)),verifier=faulty,resolver=ChallengeResolver(t),
                      coordinator=MockCoordinator(),budgets=BUDGETS,thresholds=t)
    assert repaired['initial_verifier_results'][0]['effective_strength']=='strong'
    assert repaired['verifier_results'][0]['effective_strength']=='moderate'
    assert repaired['verifier_results'][-1]['challenge_outcome']=='confirmed_downgrade'
    assert repaired['result']['error'] is None
    failed=run_case(case,llm=FakeLLM(list(replies)),verifier=ClaimVerifier(t),
                    resolver=ChallengeResolver(replace(t)),coordinator=MockCoordinator(),
                    budgets=BUDGETS,thresholds=t)
    assert failed['result']['decision_row']=='D0'
    assert failed['result']['error']['code']=='verifier_error'
    assert failed['initial_verifier_results'][0]['effective_strength']=='moderate'
    # A1 never calls a resolver, and preserves initial results.
    class Never:
        name='never'
        def resolve(self,*args,**kw): raise AssertionError('A1 resolver called')
    out=run_case(case,llm=FakeLLM([phase_a('FAA'),phase_a('BNCA',[BNCA_LINK]),phase_a('MFAA')]),
                 verifier=ClaimVerifier(t),resolver=Never(),coordinator=MockCoordinator(),
                 budgets=BUDGETS,thresholds=t,config='A1')
    assert out['initial_verifier_results']==out['verifier_results'] and not out['challenges']
