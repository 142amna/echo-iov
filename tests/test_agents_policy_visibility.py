"""Public policy, delivery boundaries and total request accounting; synthetic only."""
from dataclasses import replace
import json
import pytest
from echo_iov.agents.policy import resolve_thresholds, public_rule_policy
from echo_iov.agents.agent import CaseLedger, BudgetExceeded
from echo_iov.agents.llm_client import FakeLLM
from echo_iov.agents.workflow import AgentLayer
from echo_iov.agents.synthetic import synthetic_full_evidence, CASE_ID
from echo_iov.agents import prompts
from echo_iov.agents.roles import ROLES
from echo_iov.data.leakage_guard import check_no_leakage
from test_agents_agent import make_agent, BUDGETS, VERIFIED_BNCA
from fixtures.replies import claim, phase_a, phase_b, E


def payload(msgs):
    return json.loads(msgs[-1]['content'].split('Case data (JSON):\n',1)[1])


def challenge(ids):
    return {'challenge_id':f'{CASE_ID}:MFAA:ch1','target_claim_id':VERIFIED_BNCA['claim_id'],
        'dispute_type':'source_reliability','disputed_rule':'R-B1','evidence_ids':ids,
        'rationale':'Inspect reported source reliability.'}


def test_public_projection_excludes_audit_evidence_and_baseline_settings():
    t=resolve_thresholds(); policy=public_rule_policy(t)
    assert set(policy)=={'config_id','use_history','thresholds','limitations'}
    assert len(policy['thresholds'])==13
    assert not {'b0','b0_enabled','selection','source_sha256','evidence','coverage'} & set(policy['thresholds'])
    for name,setting in policy['thresholds'].items():
        assert setting['value']==getattr(t,name) and setting['unit']
    check_no_leakage(policy)
    with pytest.raises(ValueError): public_rule_policy({'thresholds':{},'ground_truth':'not permitted'})


def test_injected_policy_same_in_both_phases_and_summary_history_off():
    t=replace(resolve_thresholds(),use_history=False,config_id='synthetic-policy-off')
    fake=FakeLLM([phase_a('MFAA'),phase_b('MFAA')])
    layer=AgentLayer(synthetic_full_evidence(),llm=fake,budgets=BUDGETS,thresholds=t)
    layer.run_phase_a(agents=('MFAA',))
    layer.agents['MFAA'].run_phase_b([VERIFIED_BNCA])
    policies=[payload(c['messages'])['rule_policy'] for c in fake.calls]
    assert policies==[public_rule_policy(t)]*2
    assert not policies[0]['use_history']
    assert layer.summary()['threshold_config_id']==t.config_id
    assert layer.summary()['compatibility_revision']=='bc-claims-1'


def test_shared_reference_never_grants_value_access_even_after_failed_reply():
    eid=E('DERIVED.rssi_down_mean')
    ch=challenge([eid])
    agent,_,ledger,_=make_agent('MFAA',[phase_b('MFAA','challenge',ch)]*2)
    before=frozenset(agent.visible_ids)
    result=agent.run_phase_b([VERIFIED_BNCA])
    assert not result.ok and 'was not given to MFAA' in result.error['message']
    assert frozenset(agent.visible_ids)==before and eid not in agent.visible_ids
    assert eid in agent.shared_reference_ids and VERIFIED_BNCA['claim_id'] in agent.shared_claim_ids
    assert ledger.counts()['challenges']==0


def test_shown_reference_can_be_targeted_without_challenge_or_extra_access():
    agent,_,_,_=make_agent('MFAA',[phase_b('MFAA')])
    before=set(agent.visible_ids)
    assert agent.run_phase_b([VERIFIED_BNCA]).ok
    assert agent.visible_ids==before and agent.shared_reference_ids


def test_delivered_evidence_makes_challenge_admissible_not_confirmed():
    req={'tool':'get_evidence_group','args':{'group':'LINK','detail':'summary'},'reason':'Inspect link'}
    agent,_,_,_=make_agent('MFAA',[phase_a('MFAA',requests=[req]),phase_a('MFAA'),
        phase_b('MFAA','challenge',challenge([E('DERIVED.rssi_down_mean')]))])
    assert agent.run_phase_a().ok
    assert agent.run_phase_b([VERIFIED_BNCA]).ok
    # Shape/access admissibility only; the real Stage 6 resolver determines any effect.


def test_empty_challenge_requires_no_action():
    agent,_,_,_=make_agent('MFAA',[phase_b('MFAA','challenge',challenge([]))]*2)
    result=agent.run_phase_b([VERIFIED_BNCA])
    assert not result.ok and 'choose no_action' in result.error['message']


def test_initial_delivery_snapshot_and_reference_output():
    observation=claim('FAA',1)
    layer=AgentLayer(synthetic_full_evidence(),budgets=BUDGETS,
        llm=FakeLLM([phase_a('FAA',[observation]),phase_a('MFAA'),phase_b('MFAA')]))
    layer.run_phase_a(agents=('FAA','MFAA'))
    before=dict(layer.phase_a_visible_ids)
    layer.run_phase_b([{'target_id':observation['claim_id'],'status':'accepted',
        'effective_strength':None,'validated_evidence_ids':observation['evidence_ids']}],verified_by='MOCK')
    assert layer.phase_a_visible_ids==before and layer.visible_ids()==before
    out=layer.outputs()['MFAA']
    assert out['shared_claim_ids'] == [] and out['shared_reference_ids'] == []
    assert layer.phase_b_actions() == {'FAA':'no_targets','MFAA':'no_targets'}


@pytest.mark.parametrize('retry', [False,True])
def test_every_actual_request_counts_and_budget_prevents_extra_attempt(retry):
    ledger=CaseLedger(1)
    ledger.take_call(is_retry=False)
    with pytest.raises(BudgetExceeded): ledger.take_call(is_retry=retry)
    assert ledger.llm_calls==1 and ledger.retries==0


def test_retry_is_counted_in_total_and_events():
    ledger=CaseLedger(2)
    agent,fake,_,_=make_agent('FAA',['bad',phase_a('FAA',[claim('FAA',1)])],ledger=ledger)
    assert agent.run_phase_a().ok
    assert ledger.counts()['llm_calls']==len(fake.calls)==2
    assert ledger.counts()['initial_llm_calls']==ledger.counts()['retries']==1
    assert sum(e['type']=='llm_call' for e in ledger.events)==2


def test_budget_blocked_retry_is_not_sent_or_counted():
    ledger=CaseLedger(1)
    agent,fake,_,_=make_agent('FAA',['bad'],ledger=ledger)
    result=agent.run_phase_a()
    assert result.error['code']=='budget_exceeded' and len(fake.calls)==1
    assert ledger.llm_calls==1 and ledger.retries==0


def test_prompt_distinguishes_present_invalid_missing_and_shared_references():
    full=synthetic_full_evidence()
    a=prompts.phase_a_messages(ROLES['MFAA'],case_id=CASE_ID,window_duration_s=12,
        manifest=full['manifest'],evidence=[],max_tool_calls=2)
    b=prompts.phase_b_messages(ROLES['MFAA'],case_id=CASE_ID,evidence=[],others_verified=[])
    assert 'present-but-invalid' in a[-1]['content']
    assert 'not merely an ID mentioned' in b[-1]['content']
    check_no_leakage(a);check_no_leakage(b)
