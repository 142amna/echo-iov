"""Synthetic Stage 7 decisions and one-case integration; no dataset/models."""
from copy import deepcopy
from dataclasses import replace
import pytest
from test_stage4 import fixture
from test_stage5 import make_context, proposal, verify
from echo_iov.coordinator import Coordinator, _decide
from echo_iov.rules.catalog import evaluate_all
from echo_iov.rules.config import Thresholds
from echo_iov.rules_only import RulesOnlyAdapter


def coordinate(ctx, claims, results=None, **kw):
    results = verify(ctx, *claims) if results is None else results
    return Coordinator(ctx.thresholds).coordinate(claims, results, case_evidence=ctx.case,
        trace_id='synthetic-stage7', submitting_agents=[c['agent'] for c in claims],
        initial_visible_ids=ctx.visible_ids, initial_verifier_results=deepcopy(results),
        thresholds=ctx.thresholds, **kw)


@pytest.mark.parametrize('kwargs,row', [
    ({'fw':0,'delivered':0,'reports':[]},'D3'), ({'fw':2,'delivered':2,'reports':[]},'D3'),
    ({'fw':8,'delivered':8},'D4'), ({'up':-95},'D4'),
    ({'rx':0,'fw':0,'sent':None,'delivered':None,'up':None,'down':None},'D5'),
    ({'fw':5,'delivered':5},'D6'),
    ({'fw':0,'delivered':0,'reports':[{'packets_overheard_received':8,'packets_overheard_forwarded':8}]},'D1')])
def test_rules_only_rows(kwargs,row):
    out=RulesOnlyAdapter(Thresholds()).run_case(fixture(**kwargs))
    assert out['result']['decision_row']==row, out['result']
    assert all(r['status'] in ('accepted','accepted_downgraded') for r in out['verifier_results'])
    assert out['counts']==dict(llm_calls=0,challenges=0,tool_calls=0)
    assert not out['result']['agent_disagreement']
    assert out['producer']=='stage7-rules-only' and not out['challenges']


def isolation(*,strong=True,benign=True,disagree=False,families=('overheard_forwarding','end_to_end_delivery'),missing=False):
    ctx=make_context(fixture(fw=0,delivered=0))
    claims=[proposal(ctx,'R-M1'),proposal(ctx,'R-B1')]
    results=verify(ctx,*claims)
    for i,strength in enumerate(('strong' if strong else 'moderate','moderate')):
        results[i].update(status='accepted',effective_strength=strength,diagnostic_eligible=True,
                          diagnostic_families=list(families),duplicate_of=None)
    if not benign: results[1].update(status='rejected',diagnostic_eligible=False)
    rules={r['rule_id']:r for r in evaluate_all(context=ctx)}
    rules['R-F3'].update(status='does_not_hold' if disagree else 'holds',outcome='disagree' if disagree else 'agree')
    if missing: rules['R-B4'].update(status='not_evaluable',blockers={'missing-id':'field_absent'})
    return claims,results,rules


@pytest.mark.parametrize('options,row', [({},'D2'),({'disagree':True},'D1'),
    ({'benign':False},'D3'),({'benign':False,'families':('overheard_forwarding','history')},'D6'),
    ({'strong':False},'D6'),({'strong':False,'missing':True},'D5')])
def test_table_precedence_fault_isolation(options,row):
    claims,results,rules=isolation(**options)
    out=_decide(claims,results,rules,case_id='c_four',trace_id='fault',disagreement=True)
    assert out['decision_row']==row


def test_failure_overrides_and_empty_results():
    ctx=make_context()
    out=coordinate(ctx,[],execution_error={'code':'timeout','message':'required turn'})
    assert out['decision_row']=='D0' and out['diagnosis'] is None and out['evidence_ids']==[]
    assert out['strongest_alternative']['best_claim_id'] is None
    assert coordinate(ctx,[])['decision_row']=='D6'
    missing=make_context(fixture(rx=0,fw=0))
    assert coordinate(missing,[])['decision_row']=='D5'


def test_initial_disagreement_survives_truth_rejection_and_not_b2():
    ctx=make_context(fixture(up=-95))
    claims=[proposal(ctx,'R-B1'),proposal(ctx,'R-M1')]
    claims[1]['rule_variant']='full'
    out=coordinate(ctx,claims)
    assert out['decision_row']=='D4' and out['agent_disagreement']
    assert not coordinate(ctx,claims,producer='stage7-rules-only')['agent_disagreement']


def test_caps_families_duplicates_and_permutations():
    ctx=make_context(fixture(fw=0,delivered=0,reports=[]))
    claims=[proposal(ctx,'R-M1',n=2),proposal(ctx,'R-M1',n=1),proposal(ctx,'R-M3',n=3)]
    out=coordinate(ctx,claims)
    assert out['decision_row']=='D3' and out['decision_basis']==['c_four:MFAA:1']
    assert coordinate(ctx,list(reversed(claims)))==out
    results=verify(ctx,*claims)
    results[1]['effective_strength']='weak'
    results[0]['effective_strength']='weak'
    assert coordinate(ctx,claims,results)['decision_row']=='D6'
    # Fabricated family labels cannot replace missing current corroboration.
    ctx=make_context(fixture(fw=0,delivered=None,sent=None))
    claims=[proposal(ctx,'R-M1')]; results=verify(ctx,*claims)
    results[0].update(effective_strength='strong',diagnostic_families=['overheard_forwarding','end_to_end_delivery'])
    assert coordinate(ctx,claims,results)['decision_row']=='D0'


def test_final_reduction_and_snapshot_independence():
    ctx=make_context(fixture(fw=0,delivered=0)); claims=[proposal(ctx,'R-M1')]
    initial=verify(ctx,*claims); final=deepcopy(initial)
    final[0].update(status='rejected',effective_strength=None)
    snapshot=deepcopy(initial)
    out=Coordinator(ctx.thresholds).coordinate(claims,final,case_evidence=ctx.case,trace_id='x',
        submitting_agents=['MFAA'],initial_visible_ids=ctx.visible_ids,
        initial_verifier_results=initial,thresholds=ctx.thresholds)
    assert out['decision_row']=='D6' and initial==snapshot


def test_metadata_mismatches_and_hidden_proof():
    ctx=make_context(fixture(fw=0,delivered=0)); claims=[proposal(ctx,'R-M1')]; results=verify(ctx,*claims)
    base=dict(case_evidence=ctx.case,trace_id='x',submitting_agents=['MFAA'],
        initial_visible_ids=ctx.visible_ids,initial_verifier_results=results,thresholds=ctx.thresholds)
    for changes in ({'submitting_agents':['BNCA']},{'thresholds':replace(ctx.thresholds)},
                    {'initial_verifier_results':[]},{'initial_visible_ids':{'MFAA':[]}}):
        assert Coordinator(ctx.thresholds).coordinate(claims,results,**(base|changes))['decision_row']=='D0'


def test_optional_missing_history_and_watchdogs_do_not_trigger_d5():
    ctx=make_context(fixture(fw=5,delivered=5,reports=[],rep=None,por=None))
    assert coordinate(ctx,[])['decision_row']=='D6'
    out=RulesOnlyAdapter(replace(ctx.thresholds,use_history=False)).run_case(ctx.case)
    assert not any(c['rule_id']=='R-M3' for c in out['claims'])


def test_benign_precedes_missing_and_strongest_weak_alternative():
    ctx=make_context(fixture(up=-95,speed=None,head=None,rc=None,rep=0))
    claims=[proposal(ctx,'R-B1'),proposal(ctx,'R-M3')]
    out=coordinate(ctx,claims)
    assert out['decision_row']=='D4' and out['benign_untested']==['mobility_route_instability']
    assert out['strongest_alternative']['best_claim_id']==claims[1]['claim_id']


def test_scripted_real_components_full_and_a1():
    from echo_iov.agents.workflow import run_case
    from echo_iov.agents.llm_client import FakeLLM
    from echo_iov.agents.synthetic import synthetic_full_evidence
    from echo_iov.agents.policy import resolve_thresholds
    from echo_iov.claim_verification import ClaimVerifier
    from echo_iov.challenge_resolution import ChallengeResolver
    from fixtures.replies import phase_a,phase_b,BNCA_LINK
    from test_agents_workflow import BUDGETS
    t=resolve_thresholds(); case=synthetic_full_evidence()
    for config in ('FULL','A1'):
        replies=[phase_a('FAA'),phase_a('BNCA',[BNCA_LINK]),phase_a('MFAA')]
        if config=='FULL': replies += [phase_b('FAA'),phase_b('MFAA')]
        class Never:
            name='never-A1'
            def resolve(self,*args,**kw): raise AssertionError('A1 must bypass resolver')
        out=run_case(case,llm=FakeLLM(replies),verifier=ClaimVerifier(t),
            resolver=ChallengeResolver(t) if config=='FULL' else Never(),coordinator=Coordinator(t),
            budgets=BUDGETS,thresholds=t,config=config)
        assert out['result']['decision_row']=='D4',out['result']
        assert out['components']['coordinator']=='stage7-coordinator'
        assert out['initial_verifier_results']==out['verifier_results']

@pytest.mark.parametrize('rid,kwargs', [('R-M1',{'fw':0,'sent':None,'delivered':None}),
    ('R-M2',{'fw':3,'delivered':3,'up':None,'down':None}),('R-M3',{'rep':0})])
def test_degraded_history_never_accuse(rid,kwargs):
    ctx=make_context(fixture(**kwargs)); claims=[proposal(ctx,rid)]
    out=coordinate(ctx,claims)
    assert out['decision_row'] in ('D5','D6')
    assert out['diagnosis']=='inconclusive'


def test_alternative_ties_and_repeated_watchdogs():
    ctx=make_context(fixture(up=-95,q=100,p=90))
    claims=[proposal(ctx,'R-B3',n=2),proposal(ctx,'R-B1',n=1)]
    out=coordinate(ctx,claims)
    assert out['decision_basis']==['c_four:BNCA:1']
    assert coordinate(ctx,list(reversed(claims)))==out
    ctx=make_context(fixture(fw=0,sent=None,delivered=None,reports=[
        {'packets_overheard_received':8,'packets_overheard_forwarded':0}]*5))
    c=proposal(ctx,'R-M1');out=coordinate(ctx,[c])
    assert out['decision_row']=='D5'


def test_b2_gap_invalid_input_and_leakage_failure():
    case=fixture(rx=0,fw=0,sent=None,delivered=None)
    adapter=RulesOnlyAdapter(Thresholds())
    out=adapter.run_case(case)
    gaps=[c for c in out['claims'] if c['claim_type']=='evidence_gap']
    assert gaps and all(c['strength'] is None and c['unevaluable_rules'] for c in gaps)
    assert out==adapter.run_case(case)
    case['ground_truth']='forbidden'
    assert adapter.run_case(case)['result']['decision_row']=='D0'


def test_authoritative_f3_without_agent_observation_and_evidence_ids():
    ctx=make_context(fixture(fw=0,delivered=0))
    claim=proposal(ctx,'R-M1');out=coordinate(ctx,[claim])
    f3=next(r for r in evaluate_all(context=ctx) if r['rule_id']=='R-F3')
    assert out['decision_row']=='D1' and out['decision_basis']==[claim['claim_id']]
    assert set(f3['required_evidence']) <= set(out['evidence_ids'])
    assert out['evidence_ids']==sorted(set(out['evidence_ids']))
    assert out['trace_id']=='synthetic-stage7' and len(out['justification'])<=400


def test_scripted_challenge_real_coordinator_and_failure():
    from echo_iov.agents.workflow import run_case
    from echo_iov.agents.llm_client import FakeLLM
    from echo_iov.agents.synthetic import synthetic_full_evidence, CASE_ID
    from echo_iov.agents.policy import resolve_thresholds
    from echo_iov.claim_verification import ClaimVerifier
    from echo_iov.challenge_resolution import ChallengeResolver
    from fixtures.replies import phase_a,phase_b,BNCA_LINK
    from test_agents_workflow import BUDGETS
    t=resolve_thresholds();case=synthetic_full_evidence()
    request={'tool':'get_evidence_group','args':{'group':'LINK','detail':'summary'},'reason':'Inspect link'}
    ch={'challenge_id':f'{CASE_ID}:MFAA:ch1','target_claim_id':BNCA_LINK['claim_id'],
        'dispute_type':'source_reliability','disputed_rule':'R-B1',
        'evidence_ids':[f'{CASE_ID}:DERIVED.rssi_down_mean'],'rationale':'Reported reliability.'}
    replies=[phase_a('FAA'),phase_a('BNCA',[BNCA_LINK]),phase_a('MFAA',requests=[request]),
             phase_a('MFAA'),phase_b('FAA'),phase_b('MFAA','challenge',ch)]
    class Faulty(ClaimVerifier):
        def verify_claims(self,*args,**kw):
            results=super().verify_claims(*args,**kw)
            results[0]['effective_strength']='strong'
            return results
    for verifier in (ClaimVerifier(t),Faulty(t,name='SYNTHETIC-fault')):
        out=run_case(case,llm=FakeLLM(list(replies)),verifier=verifier,resolver=ChallengeResolver(t),
            coordinator=Coordinator(t),budgets=BUDGETS,thresholds=t)
        assert out['result']['decision_row']=='D4',out['result']
        assert out['verifier_results'][0]['effective_strength']=='moderate'
        assert out['verifier_results'][-1]['challenge_outcome']==('confirmed_downgrade' if isinstance(verifier,Faulty) else 'not_confirmed')
    failed=run_case(case,llm=FakeLLM(['invalid','invalid']),verifier=ClaimVerifier(t),
        resolver=ChallengeResolver(t),coordinator=Coordinator(t),budgets=BUDGETS,thresholds=t)
    assert failed['result']['decision_row']=='D0' and failed['result']['error']

@pytest.mark.parametrize('rid', ['R-F1','R-F2','R-B1','R-B3','R-B4','R-M1','R-M2'])
def test_each_named_key_can_trigger_d5_isolation(rid):
    ctx=make_context(fixture(fw=5,delivered=5))
    rules={r['rule_id']:r for r in evaluate_all(context=ctx)}
    rules[rid].update(status='not_evaluable',blockers={'c_four:missing':'invalid_input'})
    out=_decide([],[],rules,case_id='c_four',trace_id='keys',disagreement=False)
    assert out['decision_row']=='D5' and out['evidence_ids']==['c_four:missing']
    assert 'unusable' in out['justification']
