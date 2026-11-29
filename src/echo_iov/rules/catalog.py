"""Full C-local catalog. No claims, labels, coordinator policy or tool dispatch."""
from dataclasses import dataclass
from struct import pack, unpack
from echo_iov.rules.context import numeric
from echo_iov.rules.config import Thresholds
from echo_iov.rules.engine import evaluate_stage3_rule, checked_derived
from echo_iov.evidence import derived as a

RULES = ('R-F1','R-F2','R-F3','R-B1','R-B2','R-B3','R-B4','R-B5','R-M1','R-M2','R-M3')
DEPS = {'R-B3':['R-B2'], 'R-M1':['R-F1','R-F2','R-B1','R-B2','R-B3'],
        'R-M2':['R-F1','R-F2','R-B1','R-B3','R-B4']}
T,F,U = 'holds','does_not_hold','not_evaluable'
LOCAL=['WD_DIRECT.packets_overheard_received','WD_DIRECT.packets_overheard_forwarded']
EXT=['EXT_COUNTERS.upstream_sent_counter','EXT_COUNTERS.downstream_received_counter']
SPECS = {
 'wd_loss_ratio':(LOCAL,'ratio','overheard_forwarding',a.wd_loss_ratio),
 'e2e_loss_ratio':(EXT,'ratio','end_to_end_delivery',a.e2e_loss_ratio),
 'counters_consistent':(EXT,None,'end_to_end_delivery',a.counters_consistent),
 'recon_gap':(['DERIVED.e2e_loss_ratio','DERIVED.wd_loss_ratio'],'ratio',None,
              lambda x,y:a.recon_gap(a.DerivedValue(x),a.DerivedValue(y))),
 'indep_loss_mean':(['EXT_WATCHDOGS.watchdog_reports'],'ratio','overheard_forwarding',a.indep_loss_mean),
 'indep_diff':(['DERIVED.indep_loss_mean','DERIVED.wd_loss_ratio'],'ratio',None,
              lambda x,y:a.indep_diff(a.DerivedValue(x),a.DerivedValue(y))),
 'queue_occ_mean':(['QUEUE.queue_occupancy_percent_samples'],'percent','reported_conditions',a.sample_mean),
 'speed_range':(['MOBILITY.speed_samples_mps'],'m/s','reported_conditions',a.sample_range),
 'heading_change_max':(['MOBILITY.heading_samples_deg'],'deg','reported_conditions',a.heading_change_max),
}


@dataclass
class Operand:
    value: object
    proof: list
    blockers: dict


class Invocation:
    def __init__(self,context):
        self.c=context
        self.t=context.thresholds
        self.cache={}
        # Private audit metadata for Stage 6 relevance (including unused OR arms).
        # It changes neither rule predicates/results nor any agent evidence view.
        self.operand_reads={}
        self.active_rules=[]

    def operand(self,suffix):
        for rid in self.active_rules:
            self.operand_reads[rid].add(f"{self.c.case['case_id']}:{suffix}")
        r=self.c.record(suffix)
        eid=f"{self.c.case['case_id']}:{suffix}"
        def bad(reason): return Operand(None,[],{eid:reason})
        if suffix.startswith('DERIVED.'):
            name=suffix.split('.')[1]
            parents,unit,family,fn=SPECS[name]
            r=checked_derived(self.c,name,parents,unit,family)
            args=[self.operand(p) for p in parents]
            blockers={k:v for x in args for k,v in x.blockers.items()}
            if blockers: return Operand(None,[],blockers)
            vals=[x.value for x in args]
            if name in ('wd_loss_ratio','e2e_loss_ratio'):
                if vals[0]==0: return bad('zero_denominator')
                if vals[1]>vals[0]: return bad('invalid_input')
            if name=='indep_loss_mean':
                # A skips missing and zero denominators. Reject invalid included reports.
                for report in vals[0]:
                    if not isinstance(report,dict): return bad('invalid_input')
                    rx=report.get('packets_overheard_received'); fw=report.get('packets_overheard_forwarded')
                    if rx is None or fw is None or (type(rx) is int and rx==0): continue
                    if type(rx) is not int or type(fw) is not int or not 0<=fw<=rx or rx<=0:
                        return bad('invalid_input')
            expected=fn(*vals)
            if not expected.available: return bad(expected.missing_reason)
            if r is None or r.availability!='present': return bad('input_missing')
            if r.unit!=unit: return bad('invalid_input')
            if type(expected.value) is bool:
                if type(r.value) is not bool: return bad('invalid_input')
            elif not numeric(r.value): return bad('invalid_input')
            elif name in ('wd_loss_ratio','e2e_loss_ratio','indep_loss_mean','indep_diff') and not 0<=r.value<=1:
                return bad('invalid_input')
            if type(expected.value) is bool:
                equal=type(r.value) is bool and r.value==expected.value
            else: equal=numeric(r.value) and r.value==expected.value
            if not equal: raise ValueError('prepared derived value disagrees with A: '+name)
            return Operand(r.value,[eid],{})
        if r is None or r.availability!='present': return bad('input_missing')
        group,field=suffix.split('.')
        provenance,family,unit={
            'WD_DIRECT':('direct','overheard_forwarding','packets'),
            'EXT_COUNTERS':('counter','end_to_end_delivery','packets'),
            'EXT_WATCHDOGS':('independent','overheard_forwarding',None),
            'QUEUE':('reported','reported_conditions','percent'),
            'MOBILITY':('direct',None,'count') if field=='observed_route_change_count' else
                       ('reported','reported_conditions','m/s' if field=='speed_samples_mps' else 'deg'),
            'HISTORY':('chain','history',None)}[group]
        if r.provenance!=provenance or r.family!=family or r.kind!='observed' or r.derived_from:
            raise ValueError('prepared source provenance mismatch: '+suffix)
        if r.unit!=unit: return bad('invalid_input')
        v=r.value
        if group in ('WD_DIRECT','EXT_COUNTERS') or field=='observed_route_change_count':
            valid=type(v) is int and v>=0
        elif group=='EXT_WATCHDOGS': valid=isinstance(v,list) and bool(v)
        elif group=='HISTORY':
            valid=(numeric(v) and 0<=v<=1) if field=='historical_reputation_score' else v in (
                'clean_history','mostly_clean','mixed_history','previous_warning','previous_dispute','insufficient_history')
        elif isinstance(v,list):
            valid=bool(v) and all(numeric(x) and (0<=x<=100 if unit=='percent' else
                    0<=x<360 if unit=='deg' else x>=0) for x in v)
        else: valid=numeric(v) and 0<=v<=100
        return Operand(v,[eid],{}) if valid else bad('invalid_input')

    def result(self,rid,status=U,proof=(),blockers=None,outcome=None,cause='none',cap=None,
               diagnostic=(),variant=None,explanation=''):
        proof=sorted(set(proof)); blockers=blockers or {}
        families=set()
        def ancestry(eid):
            r=self.c.evidence_by_id.get(eid)
            if r:
                if r.family: families.add(r.family)
                for p in r.derived_from: ancestry(p)
        for eid in proof: ancestry(eid)
        if status!=T: cause='none'; cap=None; diagnostic=(); variant=None
        return dict(rule_id=rid,case_id=self.c.case['case_id'],status=status,supports=cause,
            strength_cap=cap,families=sorted(families),diagnostic_families=list(diagnostic),
            required_evidence=proof,alternative_evidence=[],missing_inputs=sorted(blockers),
            blockers=blockers,outcome=outcome,variant=variant if variant else ('standard' if status==T else None),
            dependency_rules=DEPS.get(rid,[]),value_summary={},explanation=explanation or
            f'{rid}: {status}; unavailable inputs never exclude an explanation.')

    def combine(self,items,mode):
        # items: (bool or None, proof, blockers). Deterministic minimal branch.
        decisive=False if mode=='and' else True
        for value,proof,blockers in items:
            if value is decisive: return value,proof,{}
        proof=[p for _,ps,_ in items for p in ps]
        blockers={k:v for _,_,bs in items for k,v in bs.items()}
        return (None if any(x[0] is None for x in items) else not decisive),proof,blockers

    def test(self,op,predicate):
        return (None if op.blockers else predicate(op.value),op.proof,op.blockers)

    def rule(self,rid):
        if rid in self.cache: return self.cache[rid]
        if rid not in RULES: raise ValueError('unknown rule: '+rid)
        self.active_rules.append(rid)
        self.operand_reads[rid]=set()
        t=self.t
        if rid in ('R-F1','R-B1'):
            out=evaluate_stage3_rule(self.c.case,rid,context=self.c)
            if rid=='R-F1' and out['status']==T:
                # Validate source identity/provenance in addition to Stage 3 arithmetic.
                self.operand('DERIVED.wd_loss_ratio')
            out.update(outcome=out['value_summary'].get('band'),variant='standard' if out['status']==T else None,
                diagnostic_families=['reported_conditions'] if rid=='R-B1' and out['status']==T else [],
                dependency_rules=[],alternative_evidence=[],blockers={})
            if out['status']==U:
                # Distinguish invalid from absent for degraded downstream variants.
                if rid=='R-F1': out['blockers']=self.operand('DERIVED.wd_loss_ratio').blockers
                else:
                    from echo_iov.rules.engine import LINKS,link_operands
                    for (field,source),(_,valid) in zip(LINKS,link_operands(self.c)):
                        if valid: continue
                        raw=self.c.record('LINK.'+source)
                        reason='input_missing' if raw is None or raw.availability!='present' else 'invalid_input'
                        out['blockers'][f"{self.c.case['case_id']}:DERIVED.{field}"]=reason
            if rid=='R-B1':
                from echo_iov.rules.engine import link_operands
                self.operand_reads[rid].update(r.evidence_id for r, _ in link_operands(self.c) if r is not None)
                out['alternative_evidence']=[[r.evidence_id] for r,valid in link_operands(self.c)
                                             if valid and r.value<=t.rssi_weak]
                if out['required_evidence']: out['families']=['reported_conditions']
        elif rid=='R-F2':
            c=self.operand('DERIVED.counters_consistent')
            if not c.blockers and c.value is False:
                out=self.result(rid,T,c.proof,outcome='counters_inconsistent',explanation='Delivered exceeds sent; external loss is not corroboration.')
            else:
                ops=[self.operand('DERIVED.'+s) for s in ('wd_loss_ratio','e2e_loss_ratio','recon_gap')]+[c]
                bs={k:v for x in ops for k,v in x.blockers.items()}
                g=ops[2].value
                outcome=None if bs else 'consistent' if abs(g)<=t.recon else 'gap' if g>0 else 'reverse_gap'
                out=self.result(rid,U if bs else T,[p for x in ops for p in x.proof],bs,outcome,
                    explanation=f'Local/end-to-end reconciliation: {outcome or "unavailable"}; signed gap {g}.')
        elif rid=='R-F3':
            op=self.operand('DERIVED.indep_diff')
            out=self.result(rid,U if op.blockers else T if op.value<=t.agree else F,op.proof,op.blockers,
                None if op.blockers else 'agree' if op.value<=t.agree else 'disagree',
                explanation=f'Independent mean difference {op.value}; same overheard-forwarding family, no extra family credit.')
        elif rid in ('R-B2','R-B3','R-B4','R-M3'):
            if rid=='R-M3' and not t.use_history:
                out=self.result(rid,outcome='disabled',explanation='History disabled by configuration; no diagnostic contribution.')
                out['variant']='disabled'
            else:
                if rid=='R-B2':
                    ops=[self.operand('DERIVED.queue_occ_mean'),self.operand('QUEUE.queue_drop_percent')]
                    items=[self.test(ops[0],lambda v:v>=t.qo),self.test(ops[1],lambda v:v>=t.qd)]
                    mode='and'; cause='none';cap=None
                elif rid=='R-B3':
                    b=self.rule('R-B2'); l=self.operand('DERIVED.wd_loss_ratio'); p=self.operand('QUEUE.queue_drop_percent')
                    items=[(None if b['status']==U else b['status']==T,b['required_evidence'],b['blockers']),
                           self.test(l,lambda v:v>0),
                           (None if l.blockers or p.blockers else p.value/100>=t.expl*l.value,
                            l.proof+p.proof,l.blockers|p.blockers)]
                    mode='and';cause='queue_congestion';cap='moderate'
                elif rid=='R-B4':
                    ops=[self.operand(s) for s in ('MOBILITY.observed_route_change_count','DERIVED.speed_range','DERIVED.heading_change_max')]
                    items=[self.test(o,lambda v,cut=cut:v>=cut) for o,cut in zip(ops,(t.rc,t.spd,t.head))]
                    mode='or';cause='mobility_route_instability';cap='weak'
                else:
                    rep=self.operand('HISTORY.historical_reputation_score'); por=self.operand('HISTORY.historical_por_summary')
                    items=[self.test(rep,lambda v:v<=t.rep),self.test(por,lambda v:v in ('previous_warning','previous_dispute'))]
                    mode='or';cause='adverse_history';cap='weak'
                value,proof,bs=self.combine(items,mode)
                status=U if value is None else T if value else F
                out=self.result(rid,status,proof,bs,cause=cause,cap=cap)
                if rid=='R-B2': out['outcome']=None if value is None else 'congestion_signs' if value else 'no_congestion_signs'
                if status==T and cause!='none':
                    out['diagnostic_families']=[f for f in out['families'] if f!='overheard_forwarding']
                notes={'R-B2':'Reported occupancy/drop conjunction; observation only, no congestion diagnosis.',
                       'R-B3':'Provisional compatible-denominator queue explanation; positive local loss required; no causal proof.',
                       'R-B4':'Weak mobility/route indicator, not a confirmed route break.',
                       'R-M3':'Weak adverse historical prior, never current-window proof or standalone accusation.'}
                out['explanation']=f'{rid}: {status}. '+notes[rid]
                decisive=True if mode=='or' else False
                out['alternative_evidence']=[sorted(set(ps)) for v,ps,_ in items if value is decisive and v is decisive]
        elif rid=='R-B5':
            l=self.operand('DERIVED.wd_loss_ratio')
            if l.blockers: out=self.result(rid,blockers=l.blockers)
            elif l.value>t.loss_low: out=self.result(rid,F,l.proof)
            else:
                e=self.operand('DERIVED.e2e_loss_ratio'); c=self.operand('DERIVED.counters_consistent')
                strong=not e.blockers and not c.blockers and c.value and e.value<=t.loss_low
                out=self.result(rid,T,l.proof+(e.proof+c.proof if strong else []),cause='normal_operation',
                    cap='strong' if strong else 'moderate',variant='corroborated' if strong else 'local_only',
                    diagnostic=['overheard_forwarding','end_to_end_delivery'] if strong else ['overheard_forwarding'],
                    explanation='Low local loss; '+('external low loss corroborates.' if strong else
                        'external corroboration missing, invalid, inconsistent or disagrees; moderate only.'))
        else:
            deps={d:self.rule(d) for d in DEPS[rid]}
            f1=deps['R-F1']; f2=deps['R-F2']
            band='high' if rid=='R-M1' else 'elevated'
            items=[(None if f1['status']==U else f1['outcome']==band,f1['required_evidence'],f1['blockers'])]
            benign=['R-B1','R-B2','R-B3'] if rid=='R-M1' else ['R-B1','R-B3','R-B4']
            for d in benign:
                r=deps[d]; items.append((None if r['status']==U else r['status']==F,r['required_evidence'],r['blockers']))
            items.append((None if f2['status']==U else f2['outcome']=='consistent',f2['required_evidence'],f2['blockers']))
            value,proof,bs=self.combine(items,'and')
            variant='full';cap='strong'
            absence=lambda blockers: bool(blockers) and all(v in ('input_missing','empty_list','zero_denominator','field_absent','null_value') for v in blockers.values())
            if value is None:
                if rid=='R-M1' and all(v is True for v,_,_ in items[:-1]) and absence(f2['blockers']) and all(':EXT_COUNTERS.' in k or k.endswith(':DERIVED.e2e_loss_ratio') for k in f2['blockers']):
                    value=True;variant='no_external';cap='moderate'
                elif rid=='R-M2' and items[0][0] is True and items[-1][0] is True and absence(bs):
                    value=True;variant='benign_checks_missing';cap='weak'
            out=self.result(rid,U if value is None else T if value else F,proof,bs,
                cause='blackhole_pattern' if rid=='R-M1' else 'unexplained_partial_loss',cap=cap,variant=variant,
                diagnostic=['overheard_forwarding'] if variant=='no_external' else ['overheard_forwarding','end_to_end_delivery'],
                explanation=f'{band.capitalize()} aggregate-loss pattern '+
                    (f'holds ({variant})' if value is True else 'does not hold' if value is False else 'is not evaluable')+
                    '; catalogued benign checks only. Missing checks exclude nothing; not proof of intent, persistence or per-flow behavior.')
        # Include alternate dependency proofs without treating extra citations as support.
        proofs=out['alternative_evidence'] or ([out['required_evidence']] if out['required_evidence'] else [])
        for dependency in DEPS.get(rid,[]):
            dep=self.cache.get(dependency)
            if not dep or not dep['required_evidence']: continue
            original=set(dep['required_evidence'])
            for proof in list(proofs):
                if original.issubset(proof):
                    for alternate in dep['alternative_evidence']:
                        proofs.append(sorted((set(proof)-original)|set(alternate)))
        unique={tuple(sorted(p)) for p in proofs}
        out['alternative_evidence']=[list(p) for p in sorted(unique)
                                     if not any(set(other)<set(p) for other in unique)]
        if rid not in ('R-F1','R-B1'):
            out['value_summary']={self.c.evidence_by_id[p].field:self.c.evidence_by_id[p].value
                                  for p in out['required_evidence']}
            if out['required_evidence']:
                summary=', '.join(f'{k}={v}' for k,v in sorted(out['value_summary'].items()))
                out['explanation']+=' Inputs: '+summary+'.'
        self.cache[rid]=out
        self.operand_reads[rid].update(out['required_evidence'])
        self.operand_reads[rid].update(out['blockers'])
        for dep in DEPS.get(rid,[]):
            self.operand_reads[rid].update(self.operand_reads[dep])
        self.active_rules.pop()
        return out


def evaluate_catalog(case,rule_id,*,context):
    if case is not context.case: raise ValueError('case must be the context prepared object')
    if rule_id not in ('R-F1','R-B1') and not isinstance(context.thresholds,Thresholds):
        raise ValueError('full catalog requires explicit Stage 4 Thresholds')
    return Invocation(context).rule(rule_id)


def evaluate_all(*,context):
    if not isinstance(context.thresholds,Thresholds): raise ValueError('explicit Stage 4 Thresholds required')
    invocation=Invocation(context)
    return [invocation.rule(r) for r in RULES]


# Frozen positive leaf of the depth-four tree fitted on medium_train.
# The tree evaluates inputs in binary32, so use the same precision at boundaries.
BLACKHOLE_LOCAL_LOSS = 0.8945906460285187
BLACKHOLE_END_TO_END_LOSS = 0.7797826528549194
BLACKHOLE_QUEUE_DROP = 0.40084999799728394


def corroborated_blackhole_proof(invocation, rules):
    """Return native evidence for the additional blackhole decision, if eligible."""
    if any(rules[rid]['strength_cap'] == 'strong' for rid in ('R-M1', 'R-M2')):
        return ()
    counters, observers = rules['R-F2'], rules['R-F3']
    if counters['outcome'] != 'consistent' or observers['outcome'] != 'agree':
        return ()
    benign_checks = [rules[rid] for rid in ('R-B1', 'R-B2', 'R-B3', 'R-B4')]
    if any(check['status'] == U for check in benign_checks):
        return ()
    queue = invocation.operand('QUEUE.queue_drop_percent')
    if queue.blockers:
        return ()
    figures = counters['value_summary']
    local, end_to_end = figures['wd_loss_ratio'], figures['e2e_loss_ratio']
    if min(local, end_to_end) <= invocation.t.loss_low:
        return ()
    local, end_to_end, drop = unpack('!3f', pack('!3f', local, end_to_end, queue.value / 100))
    if not (local > BLACKHOLE_LOCAL_LOSS and end_to_end > BLACKHOLE_END_TO_END_LOSS
            and drop <= BLACKHOLE_QUEUE_DROP):
        return ()
    evidence = set(queue.proof)
    for rule in (counters, observers, *benign_checks):
        evidence.update(rule['required_evidence'])
    return tuple(sorted(evidence))
