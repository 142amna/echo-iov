"""Small offline TRAIN fitter/development checker. Never an experiment runner.

Scoring is joined only after safe feature extraction. Outputs aggregate metadata;
no case IDs, evidence rows, raw messages or labels are exported.
"""
import argparse
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from math import ceil
from pathlib import Path

from echo_iov.data.loader import parse_record
from echo_iov.data.leakage_guard import check_no_leakage
from echo_iov.evidence.store import build_case_evidence
from echo_iov.rules.context import DecisionContext
from echo_iov.rules.config import Thresholds, load_thresholds, b0_prediction
from echo_iov.rules.catalog import Invocation, evaluate_all, RULES
from echo_iov.rules.engine import link_operands

VERSION='stage4-finite-v1'
FEATURES={'loss':'DERIVED.wd_loss_ratio','external':'DERIVED.e2e_loss_ratio',
    'gap':'DERIVED.recon_gap','diff':'DERIVED.indep_diff','qo':'DERIVED.queue_occ_mean',
    'qd':'QUEUE.queue_drop_percent','rc':'MOBILITY.observed_route_change_count',
    'spd':'DERIVED.speed_range','head':'DERIVED.heading_change_max',
    'rep':'HISTORY.historical_reputation_score','por':'HISTORY.historical_por_summary'}
RANKS=(0,.1,.25,.5,.75,.9,1)


def quantile(values,p):
    values=sorted(values)
    return values[max(0,ceil(p*len(values))-1)] if values else None


def grid(values):
    return sorted({quantile(values,p) for p in RANKS}) if values else []


def extract(prepared):
    """Safe evidence only; cannot receive scoring or original transcripts."""
    context=DecisionContext(prepared,{},Thresholds())
    inv=Invocation(context)
    values={}; reasons={}
    for key,suffix in FEATURES.items():
        op=inv.operand(suffix)
        values[key]=op.value
        reasons[key]=list(sorted(set(op.blockers.values())))
    links=link_operands(context)
    values['rssi']=[r.value if valid else None for r,valid in links]
    reasons['rssi']=[] if all(valid for _,valid in links) else ['unavailable_or_invalid_side']
    return values,reasons


def read_rows(path,*,allowed):
    path=Path(path)
    if path.name!=allowed: raise ValueError('only '+allowed+' permitted in this operation')
    rows=[]; coverage={k:Counter() for k in (*FEATURES,'rssi')}
    rule_counts={r:Counter() for r in RULES}
    return rows,coverage,rule_counts


def collect(path,thresholds=None):
    allowed='medium_train_sft.jsonl' if thresholds is None else 'medium_validation_sft.jsonl'
    rows,coverage,counts=read_rows(path,allowed=allowed)
    with Path(path).open(encoding='utf-8') as stream:
        for line in stream:
            if not line.strip(): continue
            safe,scoring=parse_record(line,Path(path).name)
            check_no_leakage(safe)
            prepared=build_case_evidence(safe)
            values,reasons=extract(prepared)
            # Explicit offline join, after extraction; never pass scoring to rules.
            rows.append((values,scoring['true_behavior'],scoring['diagnosis_label']))
            for key,rs in reasons.items():
                coverage[key].update(rs or ['valid'])
            if thresholds is not None:
                for result in evaluate_all(context=DecisionContext(prepared,{},thresholds)):
                    counts[result['rule_id']].update([result['status']])
    return rows,coverage,counts


def balanced(rows,predict,target):
    positive=[v for v,b,_ in rows if target(b)]
    negative=[v for v,b,_ in rows if not target(b)]
    if not positive or not negative: return None
    tp=sum(predict(v) is True for v in positive)
    tn=sum(predict(v) is False for v in negative)
    npos=sum(predict(v) is True for v,_,_ in rows)
    return ((tp/len(positive)+tn/len(negative))/2,-npos)


def choose(rows,candidates,predict,target):
    scored=[]
    for candidate in candidates:
        score=balanced(rows,lambda v:predict(v,candidate),target)
        if score is not None: scored.append((candidate,score))
    if not scored: return None,{'reason':'empty contrast/candidates; provisional fallback'}
    best=max(s for _,s in scored)
    tied=[c for c,s in scored if s==best]
    selected=min(tied)
    return selected,{'candidates':[{'value':c,'balanced_accuracy':s[0],'positive_predictions':-s[1]} for c,s in scored],
                     'ties':tied,'selected':selected}


def b0_select(rows):
    known=[r for r in rows if r[2] in ('benign','malicious_consistent')]
    benign=[v for v,_,label in known if label=='benign']
    malicious=[v for v,_,label in known if label=='malicious_consistent']
    candidates=sorted({v['loss'] for v,_,_ in known if v['loss'] is not None}|{1})
    table=[]
    for cut in candidates:
        fa=sum(v['loss'] is not None and v['loss']>cut for v in benign)
        tp=sum(v['loss'] is not None and v['loss']>cut for v in malicious)
        table.append({'threshold':cut,'false_accusations':fa,'benign_denominator':len(benign),
                      'true_positives':tp,'malicious_denominator':len(malicious)})
    if not benign or not malicious: return 1,False,{'reason':'empty supervised class; disabled','candidates':table}
    feasible=[r for r in table if r['false_accusations']/len(benign)<=.05]
    if not feasible: raise ValueError('B0 FA constraint infeasible; objective not substituted')
    best=max(feasible,key=lambda r:(r['true_positives'],-r['false_accusations'],r['threshold']))
    return best['threshold'],True,{'selected':best,'candidates':table,'constraint':'benign FA <= .05',
        'objective':'max recall, min FA, larger threshold','predicate':'valid L > theta; unavailable abstains'}


def fit(rows):
    defaults=asdict(Thresholds()); values=dict(defaults); log={}; status={}
    known=[r for r in rows if r[2]!='inconclusive']
    vals=lambda key,rs=rows:[v[key] for v,_,_ in rs if v[key] is not None]
    losses=grid(vals('loss'))
    triples=[(lo,md,hi) for lo in losses for md in losses for hi in losses if lo<md<hi]
    targets=[lambda b:b=='honest_normal',lambda b:b=='malicious_selective_forwarding',lambda b:b=='malicious_blackhole']
    scored=[]
    for triple in triples:
        scores=[balanced(known,lambda v,i=i,c=c: None if v['loss'] is None else
                         v['loss']<=c if i==0 else v['loss']>=c,target)
                for i,(c,target) in enumerate(zip(triple,targets))]
        if all(s is not None for s in scores): scored.append((triple,(sum(s[0] for s in scores),sum(s[1] for s in scores))))
    if scored:
        best=max(s for _,s in scored); ties=[c for c,s in scored if s==best]; picked=min(ties)
        for key,c in zip(('loss_low','loss_mod','loss_high'),picked): values[key]=c;status[key]='data_selected_supervised_proxy'
        log['loss_bands']={'candidates':[{'triple':c,'sum_balanced_accuracy':s[0],'total_positive_predictions':-s[1]} for c,s in scored],
                           'ties':ties,'selected':picked}
    else:
        log['loss_bands']={'reason':'no identifiable ordered triple; fixture fallback'}
    link=[r for r in known if r[1] in ('honest_normal','honest_link_degradation')]
    rssi_grid=grid([x for v,_,_ in rows for x in v['rssi'] if x is not None])
    def link_pred(v,c):
        if any(x is not None and x<=c for x in v['rssi']): return True
        return False if all(x is not None for x in v['rssi']) else None
    picked,log['rssi_weak']=choose(link,rssi_grid,link_pred,lambda b:b=='honest_link_degradation')
    if picked is not None: values['rssi_weak']=picked;status['rssi_weak']='data_selected_supervised_proxy'
    queue=[r for r in known if r[1] in ('honest_normal','honest_congestion_full_queue')]
    def queue_pred(v,c):
        if v['qo'] is not None and v['qo']<c[0] or v['qd'] is not None and v['qd']<c[1]: return False
        return None if v['qo'] is None or v['qd'] is None else True
    picked,log['queue']=choose(queue,[(q,d) for q in grid(vals('qo')) for d in grid(vals('qd'))],queue_pred,
                                 lambda b:b=='honest_congestion_full_queue')
    if picked is not None:
        for k,c in zip(('qo','qd'),picked): values[k]=c;status[k]='data_selected_supervised_proxy'
    picked,log['rep']=choose(known,grid(vals('rep')),lambda v,c:None if v['rep'] is None else v['rep']<=c,
                           lambda b:b.startswith('malicious_'))
    if picked is not None: values['rep']=picked;status['rep']='data_selected_supervised_proxy_weak_only'
    for key,feature in [('recon','gap'),('agree','diff')]:
        xs=vals(feature,known); xs=[abs(x) for x in xs]
        picked=quantile(xs,.9)
        if picked is not None: values[key]=picked;status[key]='data_selected_descriptive_tolerance'
        log[key]={'quantile':.9,'n':len(xs),'selected':picked,'grid':grid(xs)}
    mobility=[r for r in known if r[1]=='honest_link_degradation']
    for key in ('rc','spd','head'):
        xs=vals(key,mobility); fallback=not xs
        if fallback: xs=vals(key)
        picked=quantile(xs,.9)
        if picked is not None and picked>0:
            values[key]=picked;status[key]='data_selected_proxy_provisional_semantics'
        log[key]={'quantile':.9,'n':len(xs),'all_train_fallback':fallback,'selected':values[key]}
    ratios=[v['qd']/(100*v['loss']) for v,_,_ in rows if v['loss'] is not None and v['loss']>0 and v['qd'] is not None]
    eligible=[x for x in ratios if 0<x<=1]
    candidates=sorted(set(grid(eligible)+[1]))
    median=quantile(eligible,.5)
    values['expl']=median if median is not None else 1
    status['expl']='data_selected_heuristic_unconfirmed_denominator' if median is not None else 'provisional_no_eligible_ratio'
    log['expl']={'candidates':candidates,'selected':values['expl'],'eligible':len(eligible),
                 'positive_loss_drop_pairs':len(ratios),'ratio_at_least_one':sum(x>=1 for x in ratios)}
    values['b0'],values['b0_enabled'],log['b0']=b0_select(rows)
    status['b0']='data_selected_supervised_FA_constraint' if values['b0_enabled'] else 'disabled'
    # Descriptive history overlap, not conditional predictive or causal added value.
    adverse=lambda v:v['por'] in ('previous_warning','previous_dispute')
    log['history_overlap']={'valid_por':sum(v['por'] is not None for v,_,_ in rows),
        'adverse_por':sum(adverse(v) for v,_,_ in rows),
        'adverse_por_without_adverse_valid_rep':sum(adverse(v) and v['rep'] is not None and v['rep']>values['rep'] for v,_,_ in rows),
        'adverse_por_rep_missing':sum(adverse(v) and v['rep'] is None for v,_,_ in rows)}
    values['config_id']=VERSION+'-'+sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()[:12]
    Thresholds(**values)
    for key in ('loss_low','loss_mod','loss_high','rssi_weak','recon','agree','qo','qd','expl','rc','spd','head','rep','b0'):
        status.setdefault(key,'provisional_unidentifiable_fixture_fallback')
    return values,status,log


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train-file',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--validation-file',type=Path)
    parser.add_argument('--config',type=Path)
    args=parser.parse_args()
    if args.train_file:
        if args.validation_file or args.config or not args.output: parser.error('fit requires only --train-file and --output')
        rows,coverage,_=collect(args.train_file)
        values,status,log=fit(rows)
        artifact={'version':VERSION,'date':'2026-11-09','seed':None,'catalog':'stage4-c-local-v1',
            'source_split':args.train_file.name,'source_sha256':sha256(args.train_file.read_bytes()).hexdigest(),
            'rows':len(rows),'thresholds':values,'selection_status':status,'coverage':coverage,
            'units':{'loss':'ratio','recon':'ratio','agree':'ratio','rssi_weak':'dBm','qo':'percent','qd':'percent',
                     'expl':'dimensionless','rc':'changes/window','spd':'m/s','head':'deg','rep':'ratio','b0':'ratio'},
            'method':'See member-c-docs/STAGE_4_SELECTION_PLAN.md; nearest rank finite grids; no randomization',
            'selection':log,'interpretation':'C-local TRAIN scoring authorized by user; no runtime labels; queue/mobility remain provisional'}
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(artifact,indent=2,sort_keys=True)+'\n',encoding='utf-8')
        print(json.dumps({'rows':len(rows),'thresholds':values,'selection_status':status,'b0':log['b0'].get('selected',log['b0'].get('reason')),
                          'config_sha256':sha256(args.output.read_bytes()).hexdigest()},indent=2))
    elif args.validation_file and args.config and not args.output:
        thresholds=load_thresholds(args.config)
        rows,coverage,counts=collect(args.validation_file,thresholds)
        benign=[v for v,_,label in rows if label=='benign']
        print(json.dumps({'split':args.validation_file.name,'sha256':sha256(args.validation_file.read_bytes()).hexdigest(),
            'config_sha256':sha256(args.config.read_bytes()).hexdigest(),'rows':len(rows),'coverage':coverage,
            'rule_statuses':counts,'b0_false_accusations':sum(b0_prediction(v['loss'],thresholds)=='malicious_consistent' for v in benign),
            'b0_benign_denominator':len(benign),'b0_abstentions':sum(b0_prediction(v['loss'],thresholds)=='inconclusive' for v,_,_ in rows),
            'limitation':'development behavior only; no retuning, system accuracy or full integration claim'},indent=2,sort_keys=True))
    else: parser.error('choose TRAIN fitting or frozen-config validation check')


if __name__=='__main__': main()
