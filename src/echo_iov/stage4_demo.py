"""Direct RuleResult demo. Real-case output is restricted; keep exports local."""
import argparse
import json
from math import isclose
from pathlib import Path
from echo_iov.data.loader import parse_record
from echo_iov.data.leakage_guard import check_no_leakage
from echo_iov.evidence.store import build_case_evidence
from echo_iov.evidence.views import view_for
from echo_iov.rules.config import load_thresholds
from echo_iov.rules.context import DecisionContext
from echo_iov.rules.catalog import evaluate_all
from echo_iov.stage3_demo import synthetic_case


def selected_cases(train_file,samples_dir):
    if train_file.name!='medium_train_sft.jsonl': raise ValueError('TRAIN only')
    pending={}
    if samples_dir:
        for path in sorted(samples_dir.glob('*.json')):
            doc=json.loads(path.read_text(encoding='utf-8'));check_no_leakage(doc)
            if doc['case_id'] in pending: raise ValueError('duplicate sample case')
            pending[doc['case_id']]=(path.name,doc)
        if not pending: raise ValueError('no supplied samples')
    with train_file.open(encoding='utf-8') as stream:
        for line in stream:
            safe=parse_record(line,train_file.name)[0]  # scoring discarded at adapter
            if samples_dir and safe['case_id'] not in pending: continue
            check_no_leakage(safe);full=build_case_evidence(safe)
            if not samples_dir:
                yield 'first TRAIN case',full
                break
            name,doc=pending.pop(safe['case_id'])
            if doc['window_duration_s']!=full['window_duration_s'] or doc['manifest']!=full['manifest']:
                raise ValueError('sample context mismatch')
            for role in ('FAA','BNCA','MFAA'):
                expected={r.evidence_id:r.to_dict() for r in view_for(role,full['evidence'])}
                supplied={r['evidence_id']:r for r in doc['views'][role]}
                if expected.keys()!=supplied.keys() or len(supplied)!=len(doc['views'][role]):
                    raise ValueError('sample view ID mismatch')
                for eid,r in expected.items():
                    other=supplied[eid]
                    if r.keys()!=other.keys(): raise ValueError('sample record shape mismatch')
                    for key,value in r.items():
                        if value==other[key]: continue
                        if not (key=='value' and type(value) in (int,float) and type(other[key]) in (int,float)
                                and isclose(value,other[key],rel_tol=1e-14,abs_tol=1e-12)):
                            raise ValueError('sample differs from authoritative TRAIN evidence')
            yield name+': TRAIN-matched; regenerated authoritative evidence',full
            if not pending: break
    if pending: raise ValueError('sample IDs absent from TRAIN')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=Path('config/thresholds.yaml'))
    parser.add_argument('--train-file',type=Path)
    parser.add_argument('--samples-dir',type=Path)
    args=parser.parse_args()
    if args.samples_dir and not args.train_file: parser.error('--samples-dir requires --train-file')
    thresholds=load_thresholds(args.config)
    cases=[('synthetic fixture',synthetic_case())]
    if args.train_file: cases.extend(selected_cases(args.train_file,args.samples_dir))
    outputs=[]
    for source,case in cases:
        outputs.append({'source':source,'config_id':thresholds.config_id,
            'rules':evaluate_all(context=DecisionContext(case,{},thresholds))})
    print(json.dumps(outputs,indent=2))


if __name__=='__main__': main()
