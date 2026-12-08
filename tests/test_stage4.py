"""Synthetic catalog boundaries and offline calibration contracts."""
from dataclasses import replace
from pathlib import Path
import importlib.util
import pytest
from echo_iov.evidence.store import build_case_evidence
from echo_iov.rules.context import DecisionContext
from echo_iov.rules.config import Thresholds,b0_prediction,load_thresholds
from echo_iov.rules.catalog import evaluate_all,Invocation
from echo_iov.rules.engine import evaluate_rule


def fixture(*,rx=8,fw=4,sent=8,delivered=4,q=0,p=0,up=-60,down=-60,rc=0,
            speed=(1,1),head=(359,1),rep=.8,por='clean_history',reports=None):
    series=lambda xs:[{'value':v} for v in xs] if xs is not None else None
    return build_case_evidence({'case_id':'c_four','window_duration_s':12,'raw':{'raw_sources':{
        'watchdog_direct_observation':{'packets_overheard_received':rx,'packets_overheard_forwarded':fw,'observed_route_change_count':rc},
        'other_watchdog_query':{'upstream_sent_counter':sent,'downstream_received_counter':delivered,
            'watchdog_reports':reports if reports is not None else [{'packets_overheard_received':8,'packets_overheard_forwarded':4}]},
        'node_or_neighbor_query':{'monitored_node_report':{'queue_occupancy_percent_samples':series([q]),'queue_drop_percent':p},
            'reported_link_quality_window':{'upstream_to_monitored_rssi_dbm_samples':series([up]),'monitored_to_downstream_rssi_dbm_samples':series([down])}},
        'protocol_message':{'advertised_mobility_window':{'speed_samples_mps':series(speed),'heading_samples_deg':series(head)}},
        'blockchain_read':{'historical_reputation_score':rep,'historical_por_summary':por}}}})


def run(rule,case=None,**cuts):
    case=case or fixture()
    return evaluate_rule(case,rule,context=DecisionContext(case,{},Thresholds(**cuts)))


@pytest.mark.parametrize('kwargs,outcome', [({},'consistent'),({'delivered':2},'gap'),({'delivered':6},'reverse_gap'),
    ({'delivered':9},'counters_inconsistent'),({'sent':0,'delivered':1},'counters_inconsistent')])
def test_f2_categories(kwargs,outcome): assert run('R-F2',fixture(**kwargs))['outcome']==outcome


@pytest.mark.parametrize('gap',[-.25,.25])
def test_f2_exact_boundary(gap):
    assert run('R-F2',fixture(delivered=2 if gap>0 else 6),recon=.25)['outcome']=='consistent'


@pytest.mark.parametrize('kwargs', [{'sent':None},{'sent':0,'delivered':0},{'sent':-1},{'sent':True},{'sent':1.5},{'rx':0,'fw':0}])
def test_f2_unavailable(kwargs): assert run('R-F2',fixture(**kwargs))['status']=='not_evaluable'


def report(rx,fw): return {'packets_overheard_received':rx,'packets_overheard_forwarded':fw}


@pytest.mark.parametrize('reports,status', [([report(8,4)],'holds'),([report(8,8)],'does_not_hold'),
    ([], 'not_evaluable'),([report(0,0)],'not_evaluable'),([report(8,4),report(8,9)],'not_evaluable'),
    ([report(8,4),report(0,0),report(None,1)],'holds'),([report(-1,0)],'not_evaluable'),
    ([report(True,0)],'not_evaluable'),([report(8,1.5)],'not_evaluable')])
def test_f3_available_policy(reports,status): assert run('R-F3',fixture(reports=reports))['status']==status


def test_f3_boundary_and_family():
    out=run('R-F3',fixture(reports=[report(8,6),report(8,6)]),agree=.25)
    assert out['status']=='holds' and out['families']==['overheard_forwarding'] and out['diagnostic_families']==[]


@pytest.mark.parametrize('q,p,status',[(80,10,'holds'),(79,10,'does_not_hold'),(80,9,'does_not_hold'),
    (0,None,'does_not_hold'),(80,None,'not_evaluable'),(None,0,'does_not_hold'),(None,None,'not_evaluable'),
    (101,10,'not_evaluable'),(80,-1,'not_evaluable'),(True,10,'not_evaluable'),(80,False,'not_evaluable')])
def test_b2(q,p,status):
    out=run('R-B2',fixture(q=q,p=p)); assert out['status']==status and out['supports']=='none'


@pytest.mark.parametrize('kwargs,status', [({'q':80,'p':25},'holds'),({'q':80,'p':24},'does_not_hold'),
    ({'q':80,'p':25,'fw':8},'does_not_hold'),({'q':0,'p':None,'rx':0,'fw':0},'does_not_hold'),
    ({'q':80,'p':None},'not_evaluable'),({'q':80,'p':25,'rx':0,'fw':0},'not_evaluable')])
def test_b3(kwargs,status):
    out=run('R-B3',fixture(**kwargs)); assert out['status']==status
    if status=='holds': assert out['diagnostic_families']==['reported_conditions'] and out['strength_cap']=='moderate'


@pytest.mark.parametrize('kwargs,status', [({'rc':2},'holds'),({'speed':(0,5)},'holds'),({'head':(0,45)},'holds'),
    ({},'does_not_hold'),({'rc':None},'not_evaluable'),({'rc':2,'speed':None,'head':None},'holds'),
    ({'speed':(1,)},'not_evaluable'),({'head':(0,360)},'not_evaluable'),({'speed':(-1,0)},'not_evaluable')])
def test_b4(kwargs,status): assert run('R-B4',fixture(**kwargs))['status']==status


def test_route_no_family_and_alternative_proofs():
    out=run('R-B4',fixture(rc=2,speed=(0,5),head=(0,45)))
    assert out['families']==[] and out['diagnostic_families']==[] and out['strength_cap']=='weak'
    assert len(out['alternative_evidence'])==3


@pytest.mark.parametrize('kwargs,status,cap', [({'fw':7,'delivered':7},'holds','strong'),
    ({'fw':7,'delivered':9},'holds','moderate'),({'fw':7,'sent':None},'holds','moderate'),
    ({'fw':7,'delivered':4},'holds','moderate'),({},'does_not_hold',None),({'rx':0,'fw':0},'not_evaluable',None)])
def test_b5(kwargs,status,cap):
    out=run('R-B5',fixture(**kwargs)); assert (out['status'],out['strength_cap'])==(status,cap)


@pytest.mark.parametrize('rule,kwargs,status,variant,cap',[
    ('R-M1',{'fw':1,'delivered':1},'holds','full','strong'),
    ('R-M1',{'fw':1,'sent':None},'holds','no_external','moderate'),
    ('R-M1',{'fw':1,'sent':0,'delivered':0},'holds','no_external','moderate'),
    ('R-M1',{'fw':1,'sent':-1},'not_evaluable',None,None),
    ('R-M1',{'fw':1,'delivered':9},'does_not_hold',None,None),
    ('R-M1',{'fw':1,'delivered':1,'up':None},'not_evaluable',None,None),
    ('R-M1',{'fw':1,'up':-90},'does_not_hold',None,None),
    ('R-M1',{},'does_not_hold',None,None),
    ('R-M2',{},'holds','full','strong'),
    ('R-M2',{'up':None},'holds','benign_checks_missing','weak'),
    ('R-M2',{'up':float('nan')},'not_evaluable',None,None),
    ('R-M2',{'sent':None},'not_evaluable',None,None),
    ('R-M2',{'up':-90,'rc':None},'does_not_hold',None,None),
    ('R-M2',{'fw':1,'delivered':1},'does_not_hold',None,None),
    ('R-M2',{'delivered':2},'does_not_hold',None,None)])
def test_patterns(rule,kwargs,status,variant,cap):
    out=run(rule,fixture(**kwargs))
    assert (out['status'],out['variant'],out['strength_cap'])==(status,variant,cap)
    if cap=='strong': assert out['diagnostic_families']==['overheard_forwarding','end_to_end_delivery']


@pytest.mark.parametrize('kwargs,status', [({'rep':.4},'holds'),({'por':'previous_warning'},'holds'),
    ({},'does_not_hold'),({'rep':None},'not_evaluable'),({'por':'invented'},'not_evaluable'),
    ({'rep':-1},'not_evaluable'),({'rep':True},'not_evaluable'),({'rep':None,'por':'previous_dispute'},'holds')])
def test_m3(kwargs,status):
    out=run('R-M3',fixture(**kwargs));assert out['status']==status
    if status=='holds': assert out['strength_cap']=='weak' and out['diagnostic_families']==['history']


def test_history_off():
    out=run('R-M3',fixture(rep=0),use_history=False)
    assert out['outcome']==out['variant']=='disabled'
    assert out['missing_inputs']==out['required_evidence']==out['diagnostic_families']==[]


@pytest.mark.parametrize('field,changes', [('queue_occ_mean',{'value':99}),('speed_range',{'derived_from':()}),
    ('e2e_loss_ratio',{'value':.9}),('queue_drop_percent',{'provenance':'direct'})])
def test_lineage_failures(field,changes):
    case=fixture();case['evidence']=[replace(r,**changes) if r.field==field else r for r in case['evidence']]
    with pytest.raises(ValueError): evaluate_all(context=DecisionContext(case,{},Thresholds()))


@pytest.mark.parametrize('changes',[{'recon':-1},{'agree':True},{'qo':101},{'qd':-1},{'expl':0},{'rc':1.5},
    {'spd':0},{'head':181},{'rep':2},{'b0':float('nan')},{'use_history':1},{'b0_enabled':0}])
def test_config_invalid(changes):
    with pytest.raises(ValueError): Thresholds(**changes)


def test_determinism_and_partial_samples():
    case=fixture(speed=(None,0,None,5),head=(359,None,1))
    context=DecisionContext(case,{},Thresholds())
    assert evaluate_all(context=context)==evaluate_all(context=context)
    assert run('R-B4',case)['status']=='holds'
    assert Invocation(context).operand('DERIVED.heading_change_max').value==2


def test_b0_strict_and_missing():
    t=Thresholds(b0=.5,b0_enabled=True)
    assert b0_prediction(.5,t)=='benign' and b0_prediction(.50001,t)=='malicious_consistent'
    for v in (None,True,-1,2,float('nan')): assert b0_prediction(v,t)=='inconclusive'
    assert b0_prediction(1,Thresholds())=='inconclusive'


def calibration():
    spec=importlib.util.spec_from_file_location('calibration',Path(__file__).parents[1]/'evaluation/calibrate_thresholds.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def test_offline_b0_objective_missing_denominator_and_zero_recall():
    m=calibration()
    rows=[({'loss':.9},'n','benign')]+[({'loss':None},'n','benign')]*19+[({'loss':.95},'m','malicious_consistent'),({'loss':.85},'m','malicious_consistent'),({'loss':.8},'m','malicious_consistent')]
    cut,enabled,log=m.b0_select(rows)
    assert enabled and cut==.8 and log['selected']['benign_denominator']==20
    assert log['selected']['false_accusations']==1
    cut,_,log=m.b0_select([({'loss':1},'n','benign'),({'loss':1},'m','malicious_consistent')])
    assert cut==1 and log['selected']['true_positives']==0


def test_offline_quantiles_ties_and_split_guard():
    m=calibration(); assert m.grid([1,2,3,4])==[1,2,3,4]
    rows=[({'x':0},'p','malicious_consistent'),({'x':1},'n','benign')]
    cut,log=m.choose(rows,[0,.5],lambda v,c:v['x']<=c,lambda b:b=='p')
    assert cut==0 and log['ties']==[0,.5]
    with pytest.raises(ValueError): m.read_rows('medium_test_sft.jsonl',allowed='medium_train_sft.jsonl')


def test_config_roundtrip_and_unknown_keys(tmp_path):
    import json
    from dataclasses import asdict
    path=tmp_path/'thresholds.yaml'; values=asdict(Thresholds())
    path.write_text(json.dumps({'thresholds':values}),encoding='utf-8')
    assert load_thresholds(path)==Thresholds()
    values['unexpected']=0;path.write_text(json.dumps({'thresholds':values}),encoding='utf-8')
    with pytest.raises(ValueError): load_thresholds(path)


@pytest.mark.parametrize('rule',['R-F1','R-F2','R-F3','R-B1','R-B2','R-B3','R-B4','R-B5','R-M1','R-M2','R-M3'])
def test_all_missing_unknown_not_false(rule):
    case=build_case_evidence({'case_id':'c_empty','window_duration_s':12,'raw':{'raw_sources':{}}})
    out=run(rule,case)
    assert out['status']=='not_evaluable' and out['strength_cap'] is None and out['diagnostic_families']==[]


@pytest.mark.parametrize('rule,field,changes', [
    ('R-F2','upstream_sent_counter',{'unit':'ratio'}),
    ('R-F3','indep_diff',{'value':True}),
    ('R-B2','queue_occ_mean',{'unit':'ratio'}),
    ('R-B3','queue_drop_percent',{'value':float('inf')}),
    ('R-B4','speed_samples_mps',{'value':[True,1]}),
    ('R-M3','historical_reputation_score',{'unit':'ratio'})])
def test_invalid_operands_are_unknown(rule,field,changes):
    case=fixture(q=80,p=25)
    case['evidence']=[replace(r,**changes) if r.field==field else r for r in case['evidence']]
    assert run(rule,case)['status']=='not_evaluable'


def test_alternative_dependency_proofs_and_short_circuit():
    out=run('R-B3',fixture(q=0,p=0))
    assert len(out['required_evidence'])==1 and len(out['alternative_evidence'])==2
    assert not out['missing_inputs']
    out=run('R-M2',fixture(up=-90,down=-90))
    assert out['status']=='does_not_hold' and len(out['alternative_evidence'])==2


def test_empty_calibration_is_explicitly_provisional():
    values,status,log=calibration().fit([])
    assert not values['b0_enabled'] and status['b0']=='disabled'
    assert status['loss_low'].startswith('provisional')
