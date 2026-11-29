"""Offline coverage for the frozen FULL blackhole decision."""
from dataclasses import replace
import json

import pytest

from test_stage4 import fixture, report
from test_stage5 import make_context, proposal
from echo_iov import runner
from echo_iov.agents.config import Budgets
from echo_iov.agents.llm_client import FakeLLM
from echo_iov.rules.catalog import Invocation, RULES, corroborated_blackhole_proof
from echo_iov.rules.config import Thresholds


THRESHOLDS = Thresholds(recon=.322, agree=.196)
BUDGETS = Budgets(9, 2, 1, 1, 60)


def blackhole_case(**changes):
    return fixture(**({'rx': 10000, 'fw': 1000, 'sent': 10000, 'delivered': 2000,
                       'p': 40.08, 'q': 90, 'down': -95,
                       'reports': [report(100, 10)]} | changes))


@pytest.mark.parametrize('changes,expected', [
    ({}, True),
    ({'fw': 1055}, False),
    ({'delivered': 2203}, False),
    ({'p': 40.09}, False),
    ({'sent': None}, False),
    ({'sent': 1000, 'delivered': 2000}, False),
    ({'reports': []}, False),
    ({'reports': [report(100, 90)]}, False),
    ({'up': None, 'down': None}, False),
    ({'rc': None, 'speed': None, 'head': None}, False),
    ({'p': None}, False),
    ({'q': 0, 'p': 0, 'down': -60}, False),
])
def test_frozen_blackhole_proof(changes, expected):
    case = blackhole_case(**changes)
    invocation = Invocation(make_context(case, THRESHOLDS))
    rules = {rid: invocation.rule(rid) for rid in RULES}
    evidence = set(corroborated_blackhole_proof(invocation, rules))
    assert bool(evidence) == expected
    if expected:
        assert {'c_four:DERIVED.wd_loss_ratio', 'c_four:DERIVED.e2e_loss_ratio',
                'c_four:DERIVED.indep_diff', 'c_four:QUEUE.queue_drop_percent'} <= evidence


@pytest.mark.parametrize('config,expected', [('FULL', 'D7'), ('A1', 'D4'), ('B2', 'D4')])
def test_runner_enables_blackhole_decision_only_for_full(config, expected, monkeypatch):
    case = blackhole_case()
    monkeypatch.setattr(runner, 'prepare_case', lambda _: case)
    context = make_context(case, THRESHOLDS)
    claim = proposal(context, 'R-B1')
    def turn(agent, claims=()):
        return json.dumps(dict(agent=agent, case_id=case['case_id'],
                               claims=list(claims), evidence_requests=[]))

    replies = [turn('FAA'), turn('BNCA', [claim]), turn('MFAA')]
    replies.extend(json.dumps(dict(agent=a, case_id=case['case_id'], action='no_action'))
                   for a in ('FAA', 'MFAA'))
    trace = runner.diagnose_case({'case_id': case['case_id']}, config=config,
                                 thresholds=THRESHOLDS, budgets=BUDGETS, llm=FakeLLM(replies))
    result = trace['result']
    assert result['status'] == 'completed', trace
    assert result['decision_row'] == expected
    if config == 'FULL':
        assert result['diagnosis'] == 'malicious_consistent'
        assert result['decision_basis'] == []
        assert result['strongest_alternative']['best_claim_id'] == claim['claim_id']
        assert 'c_four:DERIVED.indep_diff' in result['evidence_ids']


def test_full_still_fails_when_a_required_turn_fails(monkeypatch):
    case = blackhole_case()
    monkeypatch.setattr(runner, 'prepare_case', lambda _: case)
    trace = runner.diagnose_case({'case_id': case['case_id']}, config='FULL',
                                 thresholds=THRESHOLDS, budgets=replace(BUDGETS, max_retries_per_call=0),
                                 llm=FakeLLM(['{}']))
    assert trace['result']['status'] == 'execution_failed'
    assert trace['result']['decision_row'] == 'D0'
