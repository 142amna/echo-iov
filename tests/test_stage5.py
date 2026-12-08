"""Synthetic verification faults and scripted B integration; no dataset/models."""
from copy import deepcopy
from dataclasses import replace
import pytest

from test_stage4 import fixture
from echo_iov.rules.config import Thresholds
from echo_iov.rules.context import DecisionContext
from echo_iov.rules.catalog import Invocation
from echo_iov.claim_verification import ClaimVerifier, verify_batch, CAUSES, OBS
from echo_iov.verifier import verify_claims


def make_context(case=None, thresholds=None):
    case=case or fixture()
    ids={r.evidence_id for r in case['evidence']}
    return DecisionContext(case,{a:ids for a in ('FAA','BNCA','MFAA')},thresholds or Thresholds())


def proposal(ctx,rid,n=1,*,gap=False):
    r=Invocation(ctx).rule(rid)
    owner='FAA' if rid.startswith('R-F') else 'BNCA' if rid.startswith('R-B') else 'MFAA'
    obs=rid in OBS
    c=dict(claim_id=f"{ctx.case['case_id']}:{owner}:{n}",case_id=ctx.case['case_id'],agent=owner,
        claim_type='evidence_gap' if gap else 'observation' if obs else 'benign_explanation' if owner=='BNCA' else 'malicious_pattern',
        hypothesis='none' if obs or gap else 'benign' if owner=='BNCA' else 'malicious_consistent',
        cause='none' if obs or gap else CAUSES[rid], basis='observed' if obs or gap else 'inferred',
        rule_id=rid,strength=None if obs or gap else 'strong',
        rule_outcome=r['outcome'] if obs and not gap else None,
        rule_variant=r['variant'] if not obs and not gap else None,
        evidence_ids=list(r['required_evidence']),statement='Synthetic claim; wording has no authority.',unevaluable_rules=[])
    if r['blockers']:
        c['unevaluable_rules']=[dict(rule_id=rid,missing_inputs=sorted(r['blockers']))]
    return c


def verify(ctx,*claims,senders=None):
    return verify_claims(list(claims),context=ctx,
        submitting_agents=senders or [c['agent'] for c in claims])


@pytest.mark.parametrize('rid,kwargs,variant,cap',[
    ('R-F1',{},None,None),('R-F2',{},None,None),('R-F3',{},None,None),
    ('R-F3',{'reports':[{'packets_overheard_received':8,'packets_overheard_forwarded':8}]},None,None),
    ('R-B2',{},None,None),('R-B2',{'q':80,'p':10},None,None),
    ('R-B1',{'up':-90},'standard','moderate'),('R-B3',{'q':80,'p':25},'standard','moderate'),
    ('R-B4',{'rc':2},'standard','weak'),('R-B4',{'speed':(0,5)},'standard','weak'),
    ('R-B5',{'fw':8,'delivered':8},'corroborated','strong'),
    ('R-B5',{'fw':8,'sent':None},'local_only','moderate'),
    ('R-M1',{'fw':1,'delivered':1},'full','strong'),
    ('R-M1',{'fw':1,'sent':None},'no_external','moderate'),
    ('R-M2',{},'full','strong'),('R-M2',{'up':None},'benign_checks_missing','weak'),
    ('R-M3',{'rep':.4},'standard','weak'),('R-M3',{'por':'previous_warning'},'standard','weak')])
def test_catalog_shapes_and_variants(rid,kwargs,variant,cap):
    ctx=make_context(fixture(**kwargs)); c=proposal(ctx,rid)
    result=verify(ctx,c)[0]
    assert result['status'] in ('accepted','accepted_downgraded'),result
    assert result['effective_strength']==cap
    if cap is None: assert not result['diagnostic_eligible'] and result['diagnostic_families']==[]
    if rid in ('R-M1','R-M2') and variant=='full':
        assert result['diagnostic_families']==['end_to_end_delivery','overheard_forwarding']


@pytest.mark.parametrize('field,value,check',[
    ('cause','normal_operation','V5'),('hypothesis','malicious_consistent','V5'),
    ('basis','observed','V8'),('strength',None,'V1'),('strength','extreme','V1'),
    ('statement','x'*301,'V1'),('evidence_ids','bad','V1'),('unevaluable_rules',{},'V1'),
    ('agent','FAA','V1'),('rule_id','R-Z1','V3'),('rule_id','R-M1','V3'),
    ('case_id','other','V1'),('claim_id','bad','V1'),('claim_type','observation','V1'),
    ('rule_variant','corroborated','V5'),('rule_outcome','high','V5')])
def test_checks_reject_faults(field,value,check):
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1'); c[field]=value
    r=verify(ctx,c,senders=['BNCA'])[0]
    assert r['status']=='rejected' and check in r['checks_failed']
    assert r['effective_strength'] is None and r['diagnostic_families']==[]


@pytest.mark.parametrize('kind,status', [('unknown','rejected'),('othercase','rejected'),
    ('hidden','rejected'),('irrelevant','rejected'),('empty','unevaluable'),('partial','unevaluable')])
def test_proof_faults(kind,status):
    ctx=make_context(fixture(q=80,p=25)); c=proposal(ctx,'R-B3')
    if kind=='unknown': c['evidence_ids']=['c_four:DERIVED.fake']
    if kind=='othercase': c['evidence_ids']=['other:DERIVED.wd_loss_ratio']
    if kind=='hidden': ctx.visible_ids['BNCA']=frozenset()
    if kind=='irrelevant': c['evidence_ids'].append('c_four:HISTORY.historical_por_summary')
    if kind=='empty': c['evidence_ids']=[]
    if kind=='partial': c['evidence_ids']=c['evidence_ids'][:1]
    r=verify(ctx,c)[0]
    assert r['status']==status and r['effective_strength'] is None


def test_wrong_observation_band_and_negative_observation():
    ctx=make_context(); c=proposal(ctx,'R-F1'); c['rule_outcome']='high'
    assert verify(ctx,c)[0]['status']=='rejected'
    b=proposal(ctx,'R-B2')
    assert b['rule_outcome']=='no_congestion_signs'
    assert verify(ctx,b)[0]['status']=='accepted'


@pytest.mark.parametrize('rid,kwargs',[('R-F1',{'rx':0,'fw':0}),('R-F2',{'sent':None}),
    ('R-F3',{'reports':[]}),('R-B1',{'up':None}),('R-B2',{'q':80,'p':None}),
    ('R-B3',{'q':80,'p':None}),('R-B4',{'rc':None}),('R-B5',{'rx':0,'fw':0}),
    ('R-M1',{'fw':1,'sent':-1}),('R-M2',{'up':float('nan')}),('R-M3',{'rep':None})])
def test_real_gaps_and_invalid_operands(rid,kwargs):
    ctx=make_context(fixture(**kwargs)); c=proposal(ctx,rid,gap=True)
    r=verify(ctx,c)[0]
    assert r['status']=='accepted',r
    assert r['effective_strength'] is None and not r['diagnostic_eligible']
    c['unevaluable_rules'][0]['missing_inputs']=[]
    assert verify(ctx,c)[0]['status']=='rejected'


def test_false_gap_disabled_history_and_false_diagnostic():
    ctx=make_context()
    assert verify(ctx,proposal(ctx,'R-B1',gap=True))[0]['status']=='rejected'
    assert verify(ctx,proposal(ctx,'R-B1'))[0]['status']=='rejected'
    off=make_context(thresholds=Thresholds(use_history=False))
    assert verify(off,proposal(off,'R-M3',gap=True))[0]['status']=='rejected'


def test_unknown_diagnostic_has_no_weight():
    ctx=make_context(fixture(up=None)); c=proposal(ctx,'R-B1')
    r=verify(ctx,c)[0]
    assert r['status']=='unevaluable' and r['effective_strength'] is None


def test_hidden_dependency_cannot_be_invented_or_excluded():
    ctx=make_context(); c=proposal(ctx,'R-M2')
    hidden='c_four:DERIVED.speed_range'
    ctx.visible_ids['MFAA']=ctx.visible_ids['MFAA']-{hidden}
    assert verify(ctx,c)[0]['status']=='rejected'
    c['evidence_ids'].remove(hidden)
    assert verify(ctx,c)[0]['status']=='unevaluable'
    ctx=make_context(fixture(up=None)); c=proposal(ctx,'R-M2')
    ctx.visible_ids['MFAA']=ctx.visible_ids['MFAA']-set(c['unevaluable_rules'][0]['missing_inputs'])
    assert verify(ctx,c)[0]['status']=='rejected'
    c['unevaluable_rules']=[]
    assert verify(ctx,c)[0]['status']=='unevaluable'


def test_alternative_proofs_and_caps_from_positive_lineage():
    ctx=make_context(fixture(up=-90,down=-90)); c=proposal(ctx,'R-B1')
    c['evidence_ids']=['c_four:DERIVED.rssi_down_mean']
    ctx.visible_ids['BNCA']=frozenset(c['evidence_ids'])
    r=verify(ctx,c)[0]
    assert r['status']=='accepted_downgraded' and r['effective_strength']=='moderate'
    ctx=make_context(fixture(rc=2,speed=(0,5))); c=proposal(ctx,'R-B4')
    assert verify(ctx,c)[0]['diagnostic_families']==[]
    c['evidence_ids']=['c_four:DERIVED.speed_range']
    assert verify(ctx,c)[0]['diagnostic_families']==['reported_conditions']


def test_batch_duplicates_overlap_and_order():
    ctx=make_context(fixture(up=-90,q=80,p=25))
    a=proposal(ctx,'R-B1',2); b=deepcopy(a); b['claim_id']='c_four:BNCA:1'
    d=proposal(ctx,'R-B3',3)
    forward=verify(ctx,a,b,d); backward=verify(ctx,d,b,a)
    assert {r['target_id']:r for r in forward}=={r['target_id']:r for r in backward}
    assert forward[0]['duplicate_of']==b['claim_id'] and not forward[0]['diagnostic_eligible']
    assert forward[1]['overlap_families']==forward[2]['overlap_families']==['reported_conditions']
    assert forward[1]['family_representatives']==forward[2]['family_representatives']=={'reported_conditions':b['claim_id']}
    b['strength']='weak'
    assert verify(ctx,a,b)[1]['duplicate_of']==a['claim_id']


def test_duplicate_ids_conflict_and_identical_replay():
    ctx=make_context(fixture(up=-90)); a=proposal(ctx,'R-B1'); b=deepcopy(a)
    replay=verify(ctx,a,b)
    assert sum(r['diagnostic_eligible'] for r in replay)==1
    b['statement']='Different body'
    assert all(r['status']=='rejected' for r in verify(ctx,a,b))


def test_cross_role_family_accounting_does_not_add_history_or_exclusions():
    ctx=make_context(fixture(rep=0)); a=proposal(ctx,'R-M2'); b=proposal(ctx,'R-M3',2)
    r=verify(ctx,a,b)
    assert r[0]['diagnostic_families']==['end_to_end_delivery','overheard_forwarding']
    assert r[1]['diagnostic_families']==['history'] and r[1]['effective_strength']=='weak'
    assert r[0]['overlap_families']==r[1]['overlap_families']==[]


def test_metadata_configuration_and_preparation_failures():
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1')
    with pytest.raises(ValueError): verify_batch([c],context=ctx,submitting_agents=None)
    assert verify(ctx,c,senders=['FAA'])[0]['status']=='rejected'
    adapter=ClaimVerifier(ctx.thresholds)
    with pytest.raises(ValueError):
        adapter.verify_claims([c],visible_ids=ctx.visible_ids,case_evidence=ctx.case,
            submitting_agents=['BNCA'],thresholds=replace(ctx.thresholds))
    assert adapter.verify_claims([],visible_ids={},case_evidence=ctx.case,submitting_agents=[])==[]
    for field,changes in [('rssi_up_mean',dict(value=5)),('rssi_up_mean',dict(derived_from=('c_four:DERIVED.rssi_up_mean',)))]:
        case=fixture(up=-90)
        case['evidence']=[replace(r,**changes) if r.field==field else r for r in case['evidence']]
        with pytest.raises(ValueError): verify(make_context(case),c)


def test_annotations_cannot_claim_present_false_or_irrelevant_gaps():
    ctx=make_context(fixture(up=-90)); c=proposal(ctx,'R-B1')
    c['unevaluable_rules']=[dict(rule_id='R-B1',missing_inputs=['c_four:DERIVED.rssi_up_mean'])]
    assert verify(ctx,c)[0]['status']=='rejected'
    c['unevaluable_rules']=[dict(rule_id='R-M3',missing_inputs=[])]
    assert verify(ctx,c)[0]['status']=='rejected'


def test_real_adapter_scripted_workflow_and_duplicate_guard():
    from echo_iov.agents.workflow import run_case
    from echo_iov.agents.llm_client import FakeLLM
    from echo_iov.agents.synthetic import synthetic_full_evidence
    from fixtures.replies import phase_a, claim, BNCA_LINK
    from fixtures.mocks import MockCoordinator
    from echo_iov.agents.config import Budgets
    budgets=Budgets(9,2,1,1,60)
    case=synthetic_full_evidence(); t=Thresholds()
    ctx=DecisionContext(case,{},t); obs=proposal(ctx,'R-F1')
    replies=[phase_a('FAA',[obs]),phase_a('BNCA',[BNCA_LINK]),phase_a('MFAA')]
    out=run_case(case,llm=FakeLLM(replies),verifier=ClaimVerifier(t),coordinator=MockCoordinator(),
                 config='A1',thresholds=t,resolver=None,budgets=budgets)
    assert [r['status'] for r in out['verifier_results']]==['accepted','accepted']
    assert out['components']['verifier']=='stage5-catalog-verifier'
    # The coordinator is explicitly a mock; no full A1 diagnosis is claimed.
    replies=[phase_a('FAA',[obs,obs]),phase_a('BNCA'),phase_a('MFAA')]
    out=run_case(case,llm=FakeLLM(replies),verifier=ClaimVerifier(t),coordinator=MockCoordinator(),
                 config='A1',thresholds=t,resolver=None,budgets=budgets)
    assert out['result']['status']=='execution_failed'
    assert out['result']['error']['code']=='schema_violation'


@pytest.mark.parametrize('rid,kwargs,outcome',[
    ('R-F1',{'fw':7},'low'),('R-F1',{'fw':4},'elevated'),('R-F1',{'fw':1},'high'),
    ('R-F2',{'delivered':2},'consistent'),('R-F2',{'delivered':6},'consistent'),
    ('R-F2',{'delivered':9},'counters_inconsistent'),
    ('R-F3',{'reports':[{'packets_overheard_received':8,'packets_overheard_forwarded':6}]},'agree'),
    ('R-B2',{'q':80,'p':10},'congestion_signs')])
def test_verifier_exact_boundaries(rid,kwargs,outcome):
    ctx=make_context(fixture(**kwargs),Thresholds(recon=.25,agree=.25))
    c=proposal(ctx,rid)
    assert c['rule_outcome']==outcome
    assert verify(ctx,c)[0]['status']=='accepted'


def test_valid_unknown_observation_and_hard_failure_precedence():
    ctx=make_context(fixture(q=80,p=None)); c=proposal(ctx,'R-B2')
    c['rule_outcome']='congestion_signs'
    assert verify(ctx,c)[0]['status']=='unevaluable'
    c['evidence_ids']=['other:DERIVED.queue_occ_mean']
    r=verify(ctx,c)[0]
    assert r['status']=='rejected' and {'V2','V4'}<=set(r['checks_failed'])


def test_trusted_turn_owner_is_independent_of_claim_text():
    from types import SimpleNamespace
    from echo_iov.agents.workflow import AgentLayer
    from echo_iov.agents.synthetic import synthetic_full_evidence
    from echo_iov.agents.llm_client import FakeLLM
    from echo_iov.agents.config import Budgets
    layer=AgentLayer(synthetic_full_evidence(),llm=FakeLLM([]),budgets=Budgets(9,2,1,1,60))
    # Fault injection bypasses the normal agent parser to test the trust boundary.
    forged=SimpleNamespace(agent='MFAA')
    layer.phase_a={'FAA':SimpleNamespace(ok=True,output=SimpleNamespace(claims=[forged]))}
    assert layer.claim_senders==['FAA']


@pytest.mark.parametrize('bad',[None,[],{}, {'claim_id':'x'}, 42])
def test_malformed_individual_claim_is_rejected_without_batch_failure(bad):
    ctx=make_context()
    out=verify_batch([bad],context=ctx,submitting_agents=['FAA'])
    assert out[0]['status']=='rejected' and out[0]['effective_strength'] is None


def test_real_adapter_rejection_does_not_become_execution_failure():
    from echo_iov.agents.workflow import run_case
    from echo_iov.agents.llm_client import FakeLLM
    from echo_iov.agents.synthetic import synthetic_full_evidence
    from echo_iov.agents.config import Budgets
    from fixtures.replies import phase_a
    from fixtures.mocks import MockCoordinator
    case=synthetic_full_evidence(); t=Thresholds()
    c=proposal(DecisionContext(case,{},t),'R-F1'); c['rule_outcome']='high'
    out=run_case(case,llm=FakeLLM([phase_a('FAA',[c]),phase_a('BNCA'),phase_a('MFAA')]),
        verifier=ClaimVerifier(t),coordinator=MockCoordinator(),resolver=None,
        budgets=Budgets(9,2,1,1,60),config='A1',thresholds=t)
    assert out['verifier_results'][0]['status']=='rejected'
    assert out['result']['status']=='completed'
