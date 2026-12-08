"""Dependency delivery through real views/tools/workflow; synthetic, no models."""
import json

import pytest

from test_stage4 import fixture
from test_stage5 import make_context, proposal
from echo_iov.agents.config import Budgets
from echo_iov.agents.llm_client import FakeLLM
from echo_iov.agents.workflow import run_case
from echo_iov.challenge_resolution import ChallengeResolver
from echo_iov.claim_verification import ClaimVerifier
from echo_iov.coordinator import Coordinator
from echo_iov.data.leakage_guard import check_no_leakage
from echo_iov.evidence.tools import ToolBackend
from echo_iov.evidence.views import view_for
from echo_iov.rules.config import Thresholds


@pytest.mark.parametrize('config', ['FULL', 'A1'])
@pytest.mark.parametrize('rid,kwargs,cap', [
    ('R-M1', {'fw': 0, 'delivered': 0}, 'strong'),
    ('R-M2', {'fw': 4, 'delivered': 4}, 'strong'),
    ('R-M1', {'fw': 0, 'sent': None}, 'moderate'),
    ('R-M1', {'fw': 0, 'sent': 0, 'delivered': 0}, 'moderate'),
    ('R-M2', {'up': None, 'down': None}, 'weak'),
    ('R-M2', {'rc': None, 'speed': None, 'head': None}, 'weak'),
    ('R-M2', {'q': None, 'p': None}, 'weak'),
])
def test_complete_proof_with_real_delivery_and_two_requests(config, rid, kwargs, cap):
    case = fixture(reports=[], **kwargs)
    t = Thresholds()
    claim = proposal(make_context(case, t), rid)
    def turn(role, claims=None, requests=None):
        return json.dumps(dict(agent=role, case_id=case['case_id'],
                               claims=claims or [], evidence_requests=requests or []))
    requests = [dict(tool='get_evidence_group', args=dict(group=g, detail='summary'),
                     reason='Check benign dependency.') for g in ('LINK', 'QUEUE')]
    replies = [turn('FAA'), turn('BNCA'), turn('MFAA', requests=requests),
               turn('MFAA', [claim])]
    if config == 'FULL':
        replies += [json.dumps(dict(agent=a, case_id=case['case_id'], action='no_action'))
                    for a in ('FAA', 'BNCA')]
    out = run_case(case, llm=FakeLLM(replies), verifier=ClaimVerifier(t),
                   resolver=ChallengeResolver(t), coordinator=Coordinator(t),
                   budgets=Budgets(9, 2, 1, 1, 60), thresholds=t, config=config)
    result = out['verifier_results'][0]
    assert result['status'] in ('accepted', 'accepted_downgraded'), out
    assert result['effective_strength'] == cap
    assert out['result']['status'] == 'completed'
    assert out['result']['decision_row'] == ('D3' if cap == 'strong' else 'D5')
    assert out['counts']['tool_calls'] == 2
    delivered = set(out['phase_a_visible_ids']['MFAA'])
    assert set(claim['evidence_ids']) <= delivered
    assert {e for a in claim['unevaluable_rules'] for e in a['missing_inputs']} <= delivered
    assert out['agents']['MFAA']['shared_reference_ids'] == []
    if config == 'A1':
        assert out['phase_b_actions'] == {} and not out['challenges']


def test_projection_only_adds_missing_sources_and_preserves_other_roles():
    case = fixture(up=None, down=-60, speed=None)
    backend = ToolBackend(case)
    default = backend.default_view('MFAA')
    response = backend.call('MFAA', 'get_evidence_group', dict(group='LINK', detail='summary'))
    delivered = default + response['evidence']
    fields = {r.field for r in delivered}
    assert 'speed_samples_mps' in fields  # missing source, null value only
    assert 'upstream_to_monitored_rssi_dbm_samples' in fields
    assert 'monitored_to_downstream_rssi_dbm_samples' not in fields
    assert 'heading_samples_deg' not in fields
    for r in delivered:
        if r.field.endswith('_samples') or r.field in ('speed_samples_mps', 'heading_samples_deg'):
            assert r.availability == 'missing' and r.value is None
    check_no_leakage([r.to_dict() for r in delivered])
    assert backend.call('MFAA', 'get_evidence_group', dict(group='MOBILITY', detail='series'))['status'] == 'denied'
    assert backend.call('MFAA', 'get_evidence_group', dict(group='QUEUE', detail='summary'))['error']['code'] == 'budget_exceeded'
    assert 'speed_range' not in {r.field for r in view_for('FAA', case['evidence'])}
    assert 'upstream_sent_counter' not in {r.field for r in view_for('BNCA', case['evidence'])}


def test_undelivered_dependency_and_forged_owner_still_rejected():
    case = fixture()
    t = Thresholds()
    claim = proposal(make_context(case, t), 'R-M2')
    visible = {'MFAA': {r.evidence_id for r in view_for('MFAA', case['evidence'])}}
    verifier = ClaimVerifier(t)
    result = verifier.verify_claims([claim], case_evidence=case, visible_ids=visible,
                                    submitting_agents=['MFAA'], thresholds=t)[0]
    assert result['status'] == 'rejected' and 'evidence_not_delivered' in result['reasons']
    result = verifier.verify_claims([claim], case_evidence=case, visible_ids=visible,
                                    submitting_agents=['BNCA'], thresholds=t)[0]
    assert result['status'] == 'rejected' and 'case_or_agent_identity' in result['reasons']
