"""Synthetic Stage 3 software checks, not scientific evaluation."""
from dataclasses import replace
import pytest
from echo_iov.stage3_demo import synthetic_case, delivered_context, handwritten_claim
from echo_iov.rules.context import DemoThresholds, DecisionContext
from echo_iov.rules.engine import evaluate_rule
from echo_iov.verifier import verify_claims
from echo_iov.coordinator import coordinate
from echo_iov.evidence.store import build_case_evidence


def rule(case, name):
    return evaluate_rule(case, name, context=delivered_context(case))


@pytest.mark.parametrize('fwd,band', [(8,'low'),(7,'low'),(6,'intermediate'),(4,'elevated'),(2,'elevated'),(1,'high'),(0,'high')])
def test_loss_boundaries(fwd, band):
    r = rule(synthetic_case(fwd=fwd), 'R-F1')
    assert r['value_summary']['band'] == band
    assert r['supports'] == 'none' and r['strength_cap'] is None


@pytest.mark.parametrize('rx,fwd', [(0,0),(0,1),(-1,0),(8,9),(8,-1),(8,1.5),(True,0),(8,True),(None,0),(8,None),(float('inf'),0),(8,float('nan'))])
def test_invalid_counts_are_unknown(rx,fwd):
    r = rule(synthetic_case(rx=rx,fwd=fwd), 'R-F1')
    assert r['status'] == 'not_evaluable' and 'band' not in r['value_summary']


@pytest.mark.parametrize('up,down,status', [(-80,-60,'holds'),(-60,-80,'holds'),(-60,-60,'does_not_hold'),(-85,None,'holds'),(None,-85,'holds'),(-60,None,'not_evaluable'),(None,None,'not_evaluable'),(0,0,'does_not_hold'),(float('nan'),-85,'holds'),(True,None,'not_evaluable')])
def test_link_partial_and_equality(up,down,status):
    assert rule(synthetic_case(up=up,down=down),'R-B1')['status'] == status


def test_available_samples_reuse_a():
    case = build_case_evidence({'case_id':'c_partial','window_duration_s':12,'raw':{'raw_sources':{
        'node_or_neighbor_query':{'reported_link_quality_window':{
            'upstream_to_monitored_rssi_dbm_samples':[None,{}, {'value':None},{'value':-90},{'value':-70}]}}}}})
    assert rule(case,'R-B1')['value_summary']['rssi_up_mean'] == -80


@pytest.mark.parametrize('changes', [dict(loss_low=.7,loss_mod=.5),dict(loss_high=2),dict(rssi_weak=True),dict(loss_unit='percent'),dict(rssi_unit='dbm'),dict(rssi_weak=float('nan'))])
def test_bad_configuration(changes):
    with pytest.raises(ValueError): DemoThresholds(**changes)


@pytest.mark.parametrize('kind,status,reason', [('valid','accepted',None),('fabricated','rejected','unknown_or_wrong_case_evidence'),('unseen','rejected','evidence_not_delivered'),('strong','accepted_downgraded','strength_capped_moderate_reported_only'),('irrelevant','rejected','irrelevant_citation'),('empty','unevaluable','missing_required_citation'),('wrongcase','rejected','unknown_or_wrong_case_evidence')])
def test_citations(kind,status,reason):
    ctx = delivered_context(synthetic_case())
    c = handwritten_claim(ctx)
    if kind == 'fabricated': c['evidence_ids'] = ['c_synthetic:DERIVED.fake']
    if kind == 'unseen': c['evidence_ids'] = ['c_synthetic:WD_DIRECT.packets_overheard_received']
    if kind == 'strong': c['strength'] = 'strong'
    if kind == 'irrelevant': c['evidence_ids'] = ['c_synthetic:DERIVED.queue_occ_mean']
    if kind == 'empty': c['evidence_ids'] = []
    if kind == 'wrongcase': c['evidence_ids'] = ['c_other:DERIVED.rssi_up_mean']
    result = verify_claims([c],context=ctx)[0]
    assert result['status'] == status
    if reason: assert reason in result['reasons']
    assert result['effective_strength'] == ('moderate' if status.startswith('accepted') else None)


@pytest.mark.parametrize('key,value', [('agent','FAA'),('rule_id','R-M1'),('hypothesis','malicious_consistent'),('cause','normal_operation'),('basis','observed'),('strength','extreme'),('evidence_ids','bad')])
def test_bad_claims(key,value):
    ctx = delivered_context(synthetic_case())
    c = handwritten_claim(ctx); c[key] = value
    assert verify_claims([c],context=ctx)[0]['effective_strength'] is None


def test_alternative_downstream_proof_and_actual_delivery():
    ctx = delivered_context(synthetic_case(up=-90,down=-85))
    eid = 'c_synthetic:DERIVED.rssi_down_mean'
    c = handwritten_claim(ctx,evidence_id=eid)
    assert verify_claims([c],context=ctx)[0]['status'] == 'accepted'
    ctx.visible_ids['BNCA'] = frozenset()
    assert verify_claims([c],context=ctx)[0]['status'] == 'rejected'


@pytest.mark.parametrize('case,claims_enabled,row', [(synthetic_case(),True,'D4'),(synthetic_case(rx=0,fwd=0),True,'D4'),(synthetic_case(up=-60,down=-60),False,'D6'),(synthetic_case(up=None,down=None),False,'D5'),(synthetic_case(rx=0,fwd=0,up=-60,down=-60),False,'D5')])
def test_decisions(case,claims_enabled,row):
    ctx=delivered_context(case)
    claims=[handwritten_claim(ctx)] if claims_enabled else []
    assert coordinate(claims,verify_claims(claims,context=ctx),context=ctx)['decision_row'] == row


def test_technical_failure_overrides_support():
    ctx=delivered_context(synthetic_case()); claims=[handwritten_claim(ctx)]
    out=coordinate(claims,verify_claims(claims,context=ctx),context=ctx,execution_error={'code':'timeout','message':'required step failed'})
    assert out['decision_row']=='D0' and out['diagnosis'] is None


def test_lineage_corruption_is_failure():
    case=synthetic_case()
    case['evidence']=[replace(r,derived_from=()) if r.field=='rssi_up_mean' else r for r in case['evidence']]
    ctx=delivered_context(case)
    assert coordinate([],[],context=ctx)['decision_row']=='D0'


def test_unimplemented_not_evaluated_and_forged_result_fails():
    ctx=delivered_context(synthetic_case())
    with pytest.raises(ValueError): evaluate_rule(ctx.case,'R-M1',context=ctx)
    assert coordinate([], [{'status':'accepted'}],context=ctx)['decision_row']=='D0'

@pytest.mark.parametrize('up,down,status', [(-60,-60,'rejected'),(None,None,'unevaluable')])
def test_authoritative_false_or_unknown(up,down,status):
    ctx=delivered_context(synthetic_case(up=up,down=down))
    assert verify_claims([handwritten_claim(ctx)],context=ctx)[0]['status']==status


def test_weak_request_has_no_d4_weight():
    ctx=delivered_context(synthetic_case())
    claims=[handwritten_claim(ctx,strength='weak')]
    result=verify_claims(claims,context=ctx)
    assert result[0]['effective_strength']=='weak'
    assert coordinate(claims,result,context=ctx)['decision_row']=='D6'


@pytest.mark.parametrize('field,changes', [('wd_loss_ratio',{'value':.25}),('rssi_up_mean',{'value':-95}),('rssi_up_mean',{'unit':'ratio'})])
def test_derived_integrity_and_units(field,changes):
    case=synthetic_case()
    case['evidence']=[replace(r,**changes) if r.field==field else r for r in case['evidence']]
    ctx=delivered_context(case)
    out=coordinate([],[],context=ctx)
    assert out['decision_row']==('D5' if 'unit' in changes else 'D0')


def test_duplicate_and_wrong_case_records_rejected():
    case=synthetic_case(); case['evidence'].append(case['evidence'][0])
    with pytest.raises(ValueError): delivered_context(case)
    case=synthetic_case(); case['evidence'][0]=replace(case['evidence'][0],case_id='other')
    with pytest.raises(ValueError): delivered_context(case)


def test_duplicate_claim_ids_fail_execution():
    ctx=delivered_context(synthetic_case()); c=handwritten_claim(ctx)
    claims=[c,c]
    assert coordinate(claims,verify_claims(claims,context=ctx),context=ctx)['decision_row']=='D0'
