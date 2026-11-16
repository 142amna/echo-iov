"""Runner wiring/persistence tests: synthetic loader envelopes, scripted agents."""
import json
from dataclasses import replace
from pathlib import Path

import pytest

from echo_iov import runner
from echo_iov.agents.config import load_budgets
from echo_iov.agents.llm_client import FakeLLM, LLMResponse
from echo_iov.agents.synthetic import synthetic_agent_case, CASE_ID
from echo_iov.data.ids import make_case_id
from echo_iov.rules.config import Thresholds
from fixtures.replies import phase_a, phase_b, BNCA_LINK


def envelope(sample='fixture', label='honest_normal'):
    evidence = synthetic_agent_case()['raw']
    evidence['window'] = {'duration_s': 12, 'start_s': 999}
    evidence['session_id'] = 'hidden-session'
    return json.dumps(dict(sample_id=sample, messages=[{}, {'content': json.dumps(evidence)},
                          {'content': 'SECRET ORIGINAL ANSWER'}],
                          ground_truth=dict(true_behavior=label, generation_case='SECRET SCENARIO',
                                            difficulty='SECRET DIFFICULTY')))


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    config = tmp_path / 'config'
    config.mkdir()
    for name in ('thresholds.yaml', 'budgets.yaml', 'model.yaml'):
        (config / name).write_bytes((runner.ROOT / 'config' / name).read_bytes())
    monkeypatch.setattr(runner, 'ROOT', tmp_path)
    data = tmp_path / 'synthetic.jsonl'
    data.write_text(envelope() + '\n', encoding='utf-8')
    return data, tmp_path / 'scratch' / 'run'


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def test_b2_loader_to_saved_diagnosis_and_label_isolation(workspace):
    data, out = workspace
    summary = runner.run_dataset(data, out)
    assert summary['completed'] == 1 and summary['state'] == 'complete'
    trace = read_rows(out / 'traces.jsonl')[0]
    pred = read_rows(out / 'predictions.jsonl')[0]
    assert trace['result']['case_id'] == make_case_id(data.name, 'fixture')
    assert trace['counts']['llm_calls'] == pred['llm_calls'] == 0
    assert trace['components']['verifier'] == 'stage5-catalog-verifier'
    assert trace['components']['coordinator'] == 'stage7-coordinator'
    assert trace['components']['resolver'] is None
    assert trace['safe_evidence']['evidence'][0]['derived_from'] == []
    assert isinstance(trace['initial_visible_ids']['MFAA'], list)
    all_output = '\n'.join(p.read_text(encoding='utf-8') for p in out.rglob('*') if p.is_file())
    for secret in ('SECRET', 'hidden-session', 'honest_normal', 'ground_truth', 'true_behavior'):
        assert secret not in all_output
    data.write_text(envelope(label='malicious_blackhole'), encoding='utf-8')
    runner.run_dataset(data, out.with_name('other'))
    other = read_rows(out.with_name('other') / 'traces.jsonl')[0]
    assert other['result'] == trace['result']
    assert not read_rows(out / 'failures.jsonl')
    assert json.loads((out / 'manifest.json').read_text())['code']['source_sha256']


@pytest.mark.parametrize('config,calls', [('A1', 3), ('FULL', 5)])
def test_agent_paths_real_components_and_visibility(config, calls):
    replies = [phase_a('FAA'), phase_a('BNCA', [BNCA_LINK]), phase_a('MFAA')]
    if config == 'FULL':
        replies += [phase_b('FAA'), phase_b('MFAA')]
    llm = FakeLLM(replies)
    trace = runner.diagnose_case(synthetic_agent_case(), config=config, thresholds=Thresholds(),
                                 budgets=load_budgets(), llm=llm)
    assert trace['result']['decision_row'] == 'D4'
    assert trace['counts']['llm_calls'] == calls
    assert trace['components']['coordinator'] == 'stage7-coordinator'
    assert trace['components']['resolver'] == ('stage6-challenge-resolver' if config == 'FULL' else None)
    assert f'{CASE_ID}:DERIVED.rssi_down_mean' not in trace['phase_a_visible_ids']['MFAA']
    assert f'{CASE_ID}:DERIVED.speed_range' in trace['phase_a_visible_ids']['MFAA']
    assert trace['initial_claims'] == trace['claims']
    if config == 'FULL':
        assert trace['agents']['MFAA']['shared_reference_ids']
    else:
        assert trace['phase_b_actions'] == {}
    json.loads(runner.encoded(trace))


def test_real_challenge_is_saved_without_reference_delivery():
    request = dict(tool='get_evidence_group', args=dict(group='LINK', detail='summary'), reason='Inspect')
    challenge = dict(challenge_id=f'{CASE_ID}:MFAA:ch1', target_claim_id=BNCA_LINK['claim_id'],
                     dispute_type='source_reliability', disputed_rule='R-B1',
                     evidence_ids=[f'{CASE_ID}:DERIVED.rssi_down_mean'], rationale='Reported source')
    llm = FakeLLM([phase_a('FAA'), phase_a('BNCA', [BNCA_LINK]), phase_a('MFAA', requests=[request]),
                   phase_a('MFAA'), phase_b('FAA'), phase_b('MFAA', 'challenge', challenge)])
    trace = runner.diagnose_case(synthetic_agent_case(), config='FULL', thresholds=Thresholds(),
                                 budgets=load_budgets(), llm=llm)
    assert trace['result']['decision_row'] == 'D4'
    assert trace['counts']['challenges'] == 1 and trace['counts']['tool_calls'] == 1
    assert trace['verifier_results'][-1]['challenge_outcome'] == 'not_confirmed'


@pytest.mark.parametrize('response,code', [(LLMResponse('timeout'), 'timeout'),
    (LLMResponse('model_unavailable'), 'model_unavailable'), ('bad json', 'invalid_json')])
def test_required_turn_failure_is_d0(response, code):
    trace = runner.diagnose_case(synthetic_agent_case(), config='FULL', thresholds=Thresholds(),
                                 budgets=load_budgets(), llm=FakeLLM([response, response]))
    assert trace['result']['decision_row'] == 'D0'
    assert trace['result']['diagnosis'] is None and trace['result']['error']['code'] == code
    assert trace['counts']['llm_calls'] >= 1


def test_preparation_and_ingestion_failures_are_retained(workspace):
    data, out = workspace
    bad_safe = synthetic_agent_case(); bad_safe['raw']['ground_truth'] = 'forbidden'
    trace = runner.diagnose_case(bad_safe, config='B2', thresholds=Thresholds(), budgets=load_budgets())
    assert trace['failure_stage'] == 'preparation' and trace['safe_evidence'] is None
    data.write_text('not JSON\n' + envelope() + '\n' + envelope(), encoding='utf-8')
    summary = runner.run_dataset(data, out)
    assert summary['attempted'] == 3 and summary['execution_failed'] == 2
    assert summary['ingestion_failed'] == 2
    rows = read_rows(out / 'predictions.jsonl')
    assert rows[0]['case_id'] is None and rows[0]['diagnosis'] is None
    assert rows[1]['status'] == 'completed'
    assert len(read_rows(out / 'failures.jsonl')) == 2


def test_selection_missing_ids_and_no_overwrite(workspace):
    data, out = workspace
    summary = runner.run_dataset(data, out, case_ids=['c_absent'])
    assert summary['state'] == 'incomplete_selection' and summary['attempted'] == 0
    assert summary['missing_requested_case_ids'] == ['c_absent']
    with pytest.raises(FileExistsError):
        runner.run_dataset(data, out)
    with pytest.raises(ValueError, match='scratch'):
        runner.run_dataset(data, out.parent.parent / 'public')


def test_no_silent_live_or_scripted_fallback(workspace, monkeypatch):
    data, out = workspace
    monkeypatch.delenv('ECHO_ALLOW_LIVE', raising=False)
    for config in ('FULL', 'A1'):
        with pytest.raises(ValueError, match='live execution'):
            runner.run_dataset(data, out, config=config)
    assert not out.exists()
    with pytest.raises(ValueError, match='explicit client'):
        runner.diagnose_case(synthetic_agent_case(), config='FULL', thresholds=Thresholds(), budgets=load_budgets())
    with pytest.raises(ValueError, match='challenge round'):
        runner.diagnose_case(synthetic_agent_case(), config='FULL', thresholds=Thresholds(),
                             budgets=replace(load_budgets(), challenge_rounds=0), llm=FakeLLM([]))


def test_unknown_serialization_aborts_run_and_records_state(workspace, monkeypatch):
    data, out = workspace
    real = runner.diagnose_case
    def broken(*args, **kwargs):
        trace = real(*args, **kwargs); trace['unsupported'] = object(); return trace
    monkeypatch.setattr(runner, 'diagnose_case', broken)
    with pytest.raises(TypeError, match='unsupported JSON'):
        runner.run_dataset(data, out)
    assert json.loads((out / 'run_summary.json').read_text())['state'] == 'interrupted_or_persistence_failed'
    assert not read_rows(out / 'predictions.jsonl')


def test_nonfinite_values_are_explicit_and_json_is_strict():
    assert json.loads(runner.encoded({'x': float('nan'), 'ids': frozenset(['b', 'a'])})) == {
        'x': {'invalid_numeric': 'nan'}, 'ids': ['a', 'b']}


@pytest.mark.parametrize('config', ['FULL', 'A1'])
def test_agent_dataset_persistence_and_required_turn_failure(workspace, config):
    data, out = workspace
    cid = make_case_id(data.name, 'fixture')
    replies = [json.dumps(dict(agent=a, case_id=cid, claims=[], evidence_requests=[]))
               for a in ('FAA', 'BNCA', 'MFAA')]
    summary = runner.run_dataset(data, out, config=config, llm=FakeLLM(replies), seed=2, repetition=2)
    trace = read_rows(out / 'traces.jsonl')[0]
    assert summary['completed'] == 1 and trace['model']['provider'].startswith('fake')
    assert trace['counts']['llm_calls'] == 3 and trace['repetition'] == trace['seed'] == 2
    failed = out.with_name('failed')
    summary = runner.run_dataset(data, failed, config=config,
                                 llm=FakeLLM([LLMResponse('model_unavailable')] * 2))
    assert summary['execution_failed'] == 1
    assert read_rows(failed / 'predictions.jsonl')[0]['error_code'] == 'model_unavailable'
    assert read_rows(failed / 'traces.jsonl')[0]['counts']['llm_calls'] == 2


def test_limit_is_bounded_and_cli_reads_existing_id_manifest(workspace):
    data, out = workspace
    data.write_text(envelope('first') + '\n' + envelope('second'), encoding='utf-8')
    summary = runner.run_dataset(data, out, limit=1)
    assert summary['attempted'] == 1
    ids = data.with_suffix('.ids.json')
    ids.write_text(json.dumps({'case_ids': [make_case_id(data.name, 'second')]}), encoding='utf-8')
    selected = out.with_name('selected')
    assert runner.main(['--dataset', str(data), '--output-dir', str(selected), '--case-ids', str(ids)]) == 0
    assert read_rows(selected / 'predictions.jsonl')[0]['case_id'] == make_case_id(data.name, 'second')


def test_unknown_component_failure_has_unknown_counts(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError('sensitive exception body')
    monkeypatch.setattr(runner, 'run_case', broken)
    trace = runner.diagnose_case(synthetic_agent_case(), config='A1', thresholds=Thresholds(),
                                 budgets=load_budgets(), llm=FakeLLM([]))
    assert trace['result']['decision_row'] == 'D0' and trace['counts']['llm_calls'] is None
    assert 'sensitive' not in runner.encoded(trace)
