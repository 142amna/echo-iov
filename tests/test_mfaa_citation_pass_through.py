"""R-M1/R-M2 selection support and citation pass-through (c_4a0cb2e1be investigation).

Live MFAA rarely selected a held R-M1, and when it did it omitted e2e_loss_ratio and
cited queue_occ_mean. The pass-through replaces only evidence_ids, only for a held
'full' R-M1/R-M2 malicious_pattern claim whose catalog proof was delivered to MFAA.
"""
import json

from test_stage4 import fixture
from test_stage5 import make_context, proposal
from echo_iov.agents import prompts
from echo_iov.agents.config import Budgets
from echo_iov.agents.llm_client import FakeLLM
from echo_iov.agents.roles import ROLES
from echo_iov.agents.workflow import run_case
from echo_iov.challenge_resolution import ChallengeResolver
from echo_iov.claim_verification import ClaimVerifier
from echo_iov.coordinator import Coordinator
from echo_iov.rules.config import Thresholds
from fixtures.b_realdata import TOOL_RESULTS


def _run(case, claim, groups, t):
    def turn(role, claims=None, requests=None):
        return json.dumps(dict(agent=role, case_id=case['case_id'],
                               claims=claims or [], evidence_requests=requests or []))
    requests = [dict(tool='get_evidence_group', args=dict(group=g, detail='summary'),
                     reason='Check benign dependency.') for g in groups]
    replies = [turn('FAA'), turn('BNCA'), turn('MFAA', requests=requests), turn('MFAA', [claim])]
    return run_case(case, llm=FakeLLM(replies), verifier=ClaimVerifier(t),
                    resolver=ChallengeResolver(t), coordinator=Coordinator(t),
                    budgets=Budgets(9, 2, 1, 1, 60), thresholds=t, config='A1')


def _miscited(case, t):
    claim = proposal(make_context(case, t), 'R-M1')
    cid = case['case_id']
    assert f'{cid}:DERIVED.e2e_loss_ratio' in claim['evidence_ids']
    claim['evidence_ids'] = sorted(set(claim['evidence_ids']) - {f'{cid}:DERIVED.e2e_loss_ratio'}
                                   | {f'{cid}:DERIVED.queue_occ_mean'})
    return claim


def test_held_full_r_m1_with_live_style_miscitation_is_repaired_to_catalog_proof():
    case, t = fixture(reports=[], fw=0, delivered=0), Thresholds()
    proof = sorted(proposal(make_context(case, t), 'R-M1')['evidence_ids'])
    claim = _miscited(case, t)
    out = _run(case, claim, ('LINK', 'QUEUE'), t)
    assert sorted(out['initial_claims'][0]['evidence_ids']) == proof
    result = out['verifier_results'][0]
    assert result['status'] == 'accepted' and result['effective_strength'] == 'strong'
    assert out['result']['decision_row'] == 'D3'
    [event] = [e for e in out['events'] if e['type'] == 'citation_pass_through']
    assert event['agent_evidence_ids'] == claim['evidence_ids'] and event['evidence_ids'] == proof


def test_no_pass_through_when_proof_was_not_delivered_to_mfaa():
    case, t = fixture(reports=[], fw=0, delivered=0), Thresholds()
    claim = _miscited(case, t)
    claim['evidence_ids'] = [e for e in claim['evidence_ids'] if 'QUEUE' not in e and 'queue' not in e]
    out = _run(case, claim, ('LINK',), t)  # QUEUE never requested
    assert out['initial_claims'][0]['evidence_ids'] == claim['evidence_ids']
    assert not [e for e in out['events'] if e['type'] == 'citation_pass_through']
    assert out['verifier_results'][0]['status'] not in ('accepted', 'accepted_downgraded')
    assert out['result']['decision_row'] != 'D3'


def test_no_pass_through_when_rule_does_not_hold():
    case, t = fixture(reports=[]), Thresholds()  # default fixture: R-M1 does not hold
    ctx = make_context(case, t)
    from echo_iov.rules.catalog import Invocation
    assert Invocation(ctx).rule('R-M1')['status'] != 'holds'
    cid = case['case_id']
    claim = dict(claim_id=f'{cid}:MFAA:1', case_id=cid, agent='MFAA', claim_type='malicious_pattern',
                 hypothesis='malicious_consistent', cause='blackhole_pattern', basis='inferred',
                 rule_id='R-M1', rule_variant='full', strength='strong',
                 evidence_ids=[f'{cid}:DERIVED.wd_loss_ratio'], statement='x', unevaluable_rules=[])
    out = _run(case, claim, ('LINK', 'QUEUE'), t)
    assert out['initial_claims'][0]['evidence_ids'] == claim['evidence_ids']
    assert not [e for e in out['events'] if e['type'] == 'citation_pass_through']
    assert out['result']['decision_row'] != 'D3'


def test_revise_message_gives_mfaa_prerequisite_definitions_only():
    results = [{"request": {"tool": "get_evidence_group", "args": {"group": "LINK", "detail": "summary"},
                            "reason": "r"}, "status": "ok", "error": None, "evidence": []}]
    mfaa = prompts.revise_message(results, ROLES['MFAA'])['content']
    assert 'prerequisite_rules' in mfaa
    for rid in ('R-F1', 'R-F2', 'R-B1', 'R-B2', 'R-B3', 'R-B4'):
        assert f'"rule_id": "{rid}"' in mfaa
    assert json.loads(mfaa.split(TOOL_RESULTS, 1)[1])[0]['status'] == 'ok'  # still parseable
    for agent in ('FAA', 'BNCA'):
        assert prompts.revise_message(results, ROLES[agent]) == prompts.revise_message(results)
