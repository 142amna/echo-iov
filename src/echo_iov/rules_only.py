"""One-case B2 comparator adapter. D owns dataset iteration, scoring and persistence.

Trusted producer is stage7-rules-only; role slots are generated from the catalog,
not authenticated from caller text. All native safe evidence is available only in
this adapter. No agents, tools, challenges, labels or model calls are involved.
"""
from copy import deepcopy
from dataclasses import dataclass
from echo_iov.claim_verification import ClaimVerifier, CAUSES, OBS
from echo_iov.coordinator import Coordinator
from echo_iov.rules.catalog import evaluate_all
from echo_iov.rules.config import Thresholds
from echo_iov.rules.context import DecisionContext
from echo_iov.data.leakage_guard import check_no_leakage, LeakageError


@dataclass(frozen=True)
class RulesOnlyAdapter:
    thresholds: Thresholds
    name: str = 'stage7-rules-only'

    def __post_init__(self):
        if not isinstance(self.thresholds, Thresholds):
            raise ValueError('validated Thresholds required')

    def run_case(self, case_evidence, *, trace_id=None):
        trace_id = trace_id or f"{case_evidence['case_id']}:B2:r1"
        coordinator = Coordinator(self.thresholds)
        try:
            check_no_leakage(case_evidence)
            check_no_leakage([r.to_dict() for r in case_evidence['evidence']])
            ids = frozenset(r.evidence_id for r in case_evidence['evidence'])
            visible = {role: ids for role in ('FAA', 'BNCA', 'MFAA')}
            context = DecisionContext(case_evidence, visible, self.thresholds, trace_id)
            rules = evaluate_all(context=context)
            claims, owners = [], []
            counters = dict.fromkeys(visible, 0)
            for r in rules:
                rid = r['rule_id']
                gap = r['status'] == 'not_evaluable' and bool(r['blockers'])
                if r['status'] != 'holds' and rid not in OBS and not gap:
                    continue
                if r['status'] == 'not_evaluable' and not gap:
                    continue
                owner = 'FAA' if rid.startswith('R-F') else 'BNCA' if rid.startswith('R-B') else 'MFAA'
                counters[owner] += 1
                observation = rid in OBS
                nondiagnostic = observation or gap
                claims.append(dict(claim_id=f"{case_evidence['case_id']}:{owner}:{counters[owner]}",
                    case_id=case_evidence['case_id'], agent=owner, rule_id=rid,
                    claim_type='evidence_gap' if gap else 'observation' if observation else 'benign_explanation' if owner == 'BNCA' else 'malicious_pattern',
                    hypothesis='none' if nondiagnostic else 'benign' if owner == 'BNCA' else 'malicious_consistent',
                    cause='none' if nondiagnostic else CAUSES[rid], basis='observed' if nondiagnostic else 'inferred',
                    strength=None if nondiagnostic else r['strength_cap'],
                    rule_outcome=r['outcome'] if observation and not gap else None,
                    rule_variant=r['variant'] if not nondiagnostic else None,
                    evidence_ids=list(r['required_evidence']),
                    statement=f'Deterministic catalog construction for {rid}.',
                    unevaluable_rules=[dict(rule_id=rid, missing_inputs=sorted(r['blockers']))] if r['blockers'] else []))
                owners.append(owner)
            results = ClaimVerifier(self.thresholds).verify_claims(claims, case_evidence=case_evidence,
                visible_ids=visible, submitting_agents=owners, thresholds=self.thresholds)
            result = coordinator.coordinate(claims, results, case_evidence=case_evidence, trace_id=trace_id,
                submitting_agents=owners, initial_visible_ids=visible, initial_verifier_results=deepcopy(results),
                thresholds=self.thresholds, producer=self.name)
            return dict(config='B2', producer=self.name, trace_id=trace_id,
                threshold_config_id=self.thresholds.config_id, claims=claims, submitting_agents=owners,
                initial_visible_ids=visible, initial_verifier_results=deepcopy(results), verifier_results=results,
                challenges=[], counts=dict(llm_calls=0, challenges=0, tool_calls=0),
                components=dict(producer=self.name, verifier=ClaimVerifier(self.thresholds).name,
                                coordinator=coordinator.name, resolver=None), result=result)
        except (LeakageError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            return dict(config='B2', producer=self.name, trace_id=trace_id, claims=[], verifier_results=[],
                challenges=[], result=coordinator.coordinate([], [], case_evidence=case_evidence,
                    trace_id=trace_id, execution_error=dict(code='schema_violation', message=str(exc))))
