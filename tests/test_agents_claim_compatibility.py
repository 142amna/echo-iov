"""B-C claim-shape compatibility only; not authoritative claim verification."""
import json
import pytest
from pydantic import ValidationError
from echo_iov.agents.contracts import Claim, COMPATIBILITY_REVISION
from echo_iov.agents.workflow import _shown_claim
from fixtures.replies import BNCA_LINK, E, claim, phase_a
from test_agents_agent import make_agent


@pytest.mark.parametrize('rule,outcome', [('R-F1','high'),('R-F2','reverse_gap'),
    ('R-F3','disagree'),('R-B2','no_congestion_signs')])
def test_observations_have_structured_outcome_and_no_strength(rule,outcome):
    role='BNCA' if rule=='R-B2' else 'FAA'
    c=Claim.model_validate(claim(role,1,rule_id=rule,rule_outcome=outcome))
    assert c.strength is None and c.hypothesis==c.cause=='none' and c.basis=='observed'


@pytest.mark.parametrize('change', [{'strength':'weak'},{'rule_outcome':None},
    {'rule_outcome':'agree'},{'rule_variant':'full'},{'basis':'inferred'},
    {'hypothesis':'benign'},{'cause':'link_degradation'}])
def test_observation_shape_drift_rejected(change):
    with pytest.raises(ValidationError): Claim.model_validate(claim('FAA',1,**change))


def test_strength_null_is_explicit_and_legacy_diagnostic_is_still_valid():
    c=claim('FAA',1); del c['strength']
    with pytest.raises(ValidationError): Claim.model_validate(c)
    legacy={k:v for k,v in BNCA_LINK.items() if k not in ('rule_outcome','rule_variant')}
    assert Claim.model_validate(legacy).strength=='moderate'
    with pytest.raises(ValidationError): Claim.model_validate({**legacy,'strength':None})


@pytest.mark.parametrize('change',[{'strength':'moderate'},{'rule_outcome':'high'},{'rule_variant':'full'}])
def test_gap_asserts_no_conclusion(change):
    with pytest.raises(ValidationError):
        Claim.model_validate(claim('MFAA',1,claim_type='evidence_gap',rule_id='R-M1',**change))


@pytest.mark.parametrize('rule,variant', [('R-B5','corroborated'),('R-B5','local_only'),
    ('R-M1','full'),('R-M1','no_external'),('R-M2','full'),('R-M2','benign_checks_missing')])
def test_named_diagnostic_variants_are_structured(rule,variant):
    role='BNCA' if rule=='R-B5' else 'MFAA'
    c=claim(role,1,claim_type='benign_explanation' if role=='BNCA' else 'malicious_pattern',
        hypothesis='benign' if role=='BNCA' else 'malicious_consistent',cause='normal_operation' if role=='BNCA' else
        'blackhole_pattern' if rule=='R-M1' else 'unexplained_partial_loss',basis='inferred',rule_id=rule,rule_variant=variant)
    assert Claim.model_validate(c).rule_variant==variant
    for bad in (None,'standard','invented'):
        with pytest.raises(ValidationError): Claim.model_validate({**c,'rule_variant':bad})


def test_b2_observation_allowed_but_no_b2_diagnosis():
    c=claim('BNCA',1,rule_id='R-B2',rule_outcome='congestion_signs',
        evidence_ids=[E('DERIVED.queue_occ_mean'),E('QUEUE.queue_drop_percent')])
    agent,_,_,_=make_agent('BNCA',[phase_a('BNCA',[c])])
    assert agent.run_phase_a().ok
    bad={**BNCA_LINK,'rule_id':'R-B2','cause':'queue_congestion'}
    agent,_,_,_=make_agent('BNCA',[phase_a('BNCA',[bad])]*2)
    res=agent.run_phase_a()
    assert not res.ok and 'requires claim_type observation' in res.error['message']


def test_bnca_cannot_observe_other_rules():
    bad=claim('BNCA',1,rule_id='R-F1')
    agent,_,_,_=make_agent('BNCA',[phase_a('BNCA',[bad])]*2)
    assert not agent.run_phase_a().ok


def test_proposed_outcome_is_not_authoritative_evaluation():
    # F1 "high" passes shape/access guards even if measurements would classify otherwise.
    # Stage 5 must reject a false category; no runtime rule is evaluated here.
    c=claim('FAA',1,rule_outcome='high')
    agent,_,_,_=make_agent('FAA',[phase_a('FAA',[c])])
    assert agent.run_phase_a().ok
    shown=_shown_claim(c,{'status':'accepted','effective_strength':None,
        'validated_evidence_ids':c['evidence_ids']})
    assert shown['rule_outcome']=='high' and shown['effective_strength'] is None


def test_prompt_and_schema_describe_new_shape():
    agent,fake,_,_=make_agent('FAA',[phase_a('FAA',[claim('FAA',1)])])
    assert agent.run_phase_a().ok
    text=json.dumps(fake.calls[0]['messages'])
    assert 'strength null' in text and 'rule_outcome' in text and 'rule_variant' in text
    assert COMPATIBILITY_REVISION=='bc-claims-1'
