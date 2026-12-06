#!/usr/bin/env python3
"""Offline ECHO-IoV held-out scenario analysis. Run from repository root.
Does not launch models or make API calls.
"""
import csv
import json
from collections import Counter
from pathlib import Path
import numpy as np
from sklearn.metrics import classification_report, confusion_matrix
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path.cwd()
OUT=ROOT/'scratch/evaluation/heldout-test-final'
OUT.mkdir(parents=True,exist_ok=True)
LABELS=['benign','inconclusive','malicious_consistent']
RUNS={'B0':'b0-heldout-test-r1','B1':'b1-heldout-test-r1','B2':'b2-heldout-test-r1','A1':'a1-heldout-test-r1','FULL':'full-heldout-test-r1'}
def load(p):
    if not p.exists(): raise FileNotFoundError(f'Missing: {p}')
    with p.open() as f: return [json.loads(x) for x in f if x.strip()]
def pct(a,b): return round(100*a/b,2) if b else None
def csvwrite(path,rows,cols=None):
    if not rows:return
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cols or list(rows[0]));w.writeheader();w.writerows(rows)
def metrics(cids,preds,truth):
    completed=[c for c in cids if c in preds and preds[c].get('status')=='completed' and preds[c].get('diagnosis') in LABELS]
    yt=[truth[c] for c in completed];yp=[preds[c]['diagnosis'] for c in completed]
    r=classification_report(yt,yp,labels=LABELS,output_dict=True,zero_division=0) if completed else {}
    dec=[(t,p) for t,p in zip(yt,yp) if p!='inconclusive']
    benign=sum(t=='benign' for t in yt)
    fa=sum(t=='benign' and p=='malicious_consistent' for t,p in zip(yt,yp))
    mal=sum(t=='malicious_consistent' for t in yt)
    tp=sum(t=='malicious_consistent' and p=='malicious_consistent' for t,p in zip(yt,yp))
    return dict(attempted=len(cids),completed=len(completed),failures=len(cids)-len(completed),accuracy_pct=round(100*r.get('accuracy',0),2) if completed else None,macro_f1_pct=round(100*r['macro avg']['f1-score'],2) if completed else None,coverage_pct=pct(len(dec),len(cids)),decided_accuracy_pct=pct(sum(t==p for t,p in dec),len(dec)),malicious_recall_pct=pct(tp,mal),false_accusations=fa,benign_denominator=benign,false_accusation_rate_pct=pct(fa,benign))

truthrows=load(ROOT/'data/processed/scoring_case_heldout_test.jsonl')
truth={r['case_id']:r['diagnosis_label'] for r in truthrows}
assert len(truth)==500 and len(truthrows)==500,'Expected 500 distinct case_heldout_test cases'
pred={}
for name,folder in RUNS.items():
    rows=load(ROOT/'scratch/runs'/folder/'predictions.jsonl')
    pred[name]={r['case_id']:r for r in rows}
    assert len(pred[name])==len(rows)==500, f'{name}: duplicate/missing predicted IDs'
    assert set(pred[name])==set(truth),f'{name}: predictions do not match case_heldout_test scoring IDs'

summary=[]
for name,ps in pred.items():
    m=metrics(list(truth),ps,truth)
    summary.append({'configuration':name,**m})
    done=[c for c in truth if ps[c].get('status')=='completed' and ps[c].get('diagnosis') in LABELS]
    yt=[truth[c] for c in done];yp=[ps[c]['diagnosis'] for c in done]
    report=classification_report(yt,yp,labels=LABELS,output_dict=True,zero_division=0)
    per=[dict(configuration=name,label=l,support=int(report[l]['support']),precision=report[l]['precision'],recall=report[l]['recall'],f1=report[l]['f1-score']) for l in LABELS]
    csvwrite(OUT/f'{name}_per_class.csv',per)
    cm=confusion_matrix(yt,yp,labels=LABELS)
    csvwrite(OUT/f'{name}_confusion.csv',[dict(actual=l,**{LABELS[j]:int(cm[i,j]) for j in range(3)}) for i,l in enumerate(LABELS)])
    fig,ax=plt.subplots(figsize=(5.8,4.9))
    im=ax.imshow(cm,cmap='Blues')
    for (i,j),v in np.ndenumerate(cm):ax.text(j,i,str(v),ha='center',va='center',color='white' if v>cm.max()/2 else 'black',fontsize=12)
    ax.set_xticks(range(3),['Benign','Inconclusive','Malicious'],rotation=25,ha='right')
    ax.set_yticks(range(3),['Benign','Inconclusive','Malicious'])
    ax.set_xlabel('Predicted');ax.set_ylabel('Actual');ax.set_title(f'{name}: case_heldout_test (n={len(done)})')
    fig.colorbar(im,ax=ax,fraction=.045,pad=.04);fig.tight_layout();fig.savefig(OUT/f'{name}_confusion.png',dpi=170);plt.close(fig)
csvwrite(OUT/'main_metrics.csv',summary)

matched=sorted(c for c in truth if all(pred[n][c].get('status')=='completed' and pred[n][c].get('diagnosis') in LABELS for n in RUNS))
matched_rows=[{'configuration':name,**metrics(matched,pred[name],truth)} for name in RUNS]
csvwrite(OUT/'matched_metrics.csv',matched_rows)
(OUT/'matched_case_ids.txt').write_text('\n'.join(matched)+'\n')

# Natural availability subsets (not randomized evidence removal).
tracepath=ROOT/'scratch/runs/full-heldout-test-r1/traces.jsonl'
traces=load(tracepath)
by_case={}
for tr in traces:
    safe=tr.get('safe_evidence') or {}
    cid=safe.get('case_id') or (tr.get('result') or {}).get('case_id')
    if cid in truth:
        ev=safe.get('evidence') or []
        by_case[cid]={e.get('group','')+'.'+e.get('field',''):e.get('availability') for e in ev}
checks={
'Independent watchdog':['EXT_WATCHDOGS.watchdog_reports'],
'End-to-end counters':['EXT_COUNTERS.upstream_sent_counter','EXT_COUNTERS.downstream_received_counter'],
'Local watchdog':['WD_DIRECT.packets_overheard_received','WD_DIRECT.packets_overheard_forwarded'],
'Queue evidence':['QUEUE.queue_occupancy_percent_samples','QUEUE.queue_drop_percent'],
'Link evidence':['LINK.upstream_to_monitored_rssi_dbm_samples','LINK.monitored_to_downstream_rssi_dbm_samples']}
evidence_rows=[]
for label,fields in checks.items():
    for state in ('present','missing'):
        # Only cases with a FULL trace are classified; never silently mark absent traces as missing evidence.
        cids=[c for c,e in by_case.items() if ('present' if all(e.get(f)=='present' for f in fields) else 'missing')==state]
        for name in RUNS:
            evidence_rows.append({'evidence':label,'availability':state,'cases_with_trace':len(cids),'traces_unavailable':len(truth)-len(by_case),'configuration':name,**metrics(cids,pred[name],truth)})
csvwrite(OUT/'evidence_availability_metrics.csv',evidence_rows)

fig,ax=plt.subplots(figsize=(8,4.5))
x=np.arange(len(summary));w=.34
ax.bar(x-w/2,[r['macro_f1_pct'] for r in summary],w,label='Macro-F1')
ax.bar(x+w/2,[r['accuracy_pct'] for r in summary],w,label='Accuracy')
ax.set_xticks(x,[r['configuration'] for r in summary]);ax.set_ylabel('Percent');ax.set_title('Held-out scenario test: overall performance');ax.legend();fig.tight_layout();fig.savefig(OUT/'main_performance.png',dpi=170);plt.close(fig)
fig,ax=plt.subplots(figsize=(8,4.5))
ax.bar([r['configuration'] for r in summary],[r['coverage_pct'] for r in summary])
ax.set_ylim(0,105);ax.set_ylabel('Percent');ax.set_title('Decision coverage / all 500 attempts');fig.tight_layout();fig.savefig(OUT/'decision_coverage.png',dpi=170);plt.close(fig)

print('\n=== HELD-OUT TEST ===')
for r in summary: print(f"{r['configuration']:5} done={r['completed']:4}/500 acc={r['accuracy_pct']:5.2f}% F1={r['macro_f1_pct']:5.2f}% coverage={r['coverage_pct']:5.2f}% decidedAcc={r['decided_accuracy_pct']:5.2f}% falseAcc={r['false_accusations']}/{r['benign_denominator']} ({r['false_accusation_rate_pct']}%)")
print(f'\nMatched successful across all configs: {len(matched)}/500')
print(f'FULL traces with usable case IDs: {len(by_case)}/500')
for state in ('present','missing'):
    a=[r for r in evidence_rows if r['evidence']=='Independent watchdog' and r['availability']==state and r['configuration']=='FULL'][0]
    print(f"Independent watchdog {state}: {a['cases_with_trace']} cases, FULL recall={a['malicious_recall_pct']}%, coverage={a['coverage_pct']}%")
print('\nSaved tables and figures to:',OUT)
