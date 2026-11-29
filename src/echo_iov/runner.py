"""Local data-to-diagnosis runner v1. No scoring, sampling or experiment policy.

Only the ingestion boundary receives loader tuples. diagnose_case accepts safe
input exclusively. Persisted evidence snapshots are private and never agent views.
"""
import argparse
from collections import Counter
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import platform
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
import subprocess
import sys
import time

from echo_iov.agents.config import ROOT, load_budgets, load_model_config
from echo_iov.agents.contracts import COMPATIBILITY_REVISION
from echo_iov.agents.llm_client import OpenRouterClient
from echo_iov.agents.workflow import prepare_case, run_case
from echo_iov.challenge_resolution import ChallengeResolver
from echo_iov.claim_verification import ClaimVerifier
from echo_iov.coordinator import Coordinator
from echo_iov.data.loader import parse_record
from echo_iov.rules.config import load_thresholds
from echo_iov.rules_only import RulesOnlyAdapter

RUNNER_VERSION = 'c-runner-v1'


def environment_identity():
    packages = {}
    for name in ('pydantic', 'PyYAML', 'openai', 'python-dotenv'):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return dict(python=platform.python_version(), platform=platform.platform(), packages=packages)


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def json_value(value):
    """Explicit JSON projection; no lossy default=str or nonstandard NaN."""
    if hasattr(value, 'to_dict'):
        return json_value(value.to_dict())
    if hasattr(value, 'model_dump'):
        return json_value(value.model_dump())
    if is_dataclass(value):
        return json_value(asdict(value))
    if isinstance(value, dict):
        if any(not isinstance(k, str) for k in value):
            raise TypeError('JSON object keys must be strings')
        return {k: json_value(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted((json_value(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        # Invalid operands remain invalid, never silently converted to missing.
        return {'invalid_numeric': repr(value)}
    if value is None or type(value) in (str, int, float, bool):
        return value
    raise TypeError(f'unsupported JSON value: {type(value).__name__}')


def encoded(value):
    return json.dumps(json_value(value), ensure_ascii=False, sort_keys=True, allow_nan=False)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def code_identity():
    def git(*args):
        p = subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True, text=True)
        return p.stdout.strip() if p.returncode == 0 else None
    # Include new/uncommitted source, prompts and configs, not just HEAD.
    files = {}
    for directory in ('src', 'prompts', 'config', 'scripts'):
        for path in sorted((ROOT / directory).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                files[path.relative_to(ROOT).as_posix()] = digest(path)
    return dict(head=git('rev-parse', 'HEAD'), branch=git('branch', '--show-current'),
                status=git('status', '--porcelain=v1', '--untracked-files=all'),
                files=files, source_sha256=hashlib.sha256(encoded(files).encode()).hexdigest())


def failed_trace(case_id, trace_id, config, thresholds, stage, exc):
    # Exception messages may contain raw input or credentials: persist type only.
    code = 'schema_violation' if stage in ('ingestion', 'preparation') else 'verifier_error'
    error = dict(code=code, message=f'{stage}: {type(exc).__name__}')
    result = Coordinator(thresholds).coordinate([], [], case_evidence={'case_id': case_id},
                                               trace_id=trace_id, execution_error=error)
    return dict(trace_id=trace_id, config=config, result=result, failure_stage=stage,
                events=[], claims=[], challenges=[], verifier_results=[],
                initial_claims=[], initial_verifier_results=[], components={},
                counts=dict.fromkeys(('llm_calls', 'initial_llm_calls', 'retries', 'tool_calls', 'challenges'),
                                     None if stage == 'diagnosis' and config != 'B2' else 0),
                tokens=dict(prompt_tokens=None, completion_tokens=None))


def diagnose_case(safe_case, *, config, thresholds, budgets, llm=None, repetition=1, seed=None):
    """Safe case -> native evidence -> authoritative components -> local trace."""
    if config not in ('FULL', 'A1', 'B2'):
        raise ValueError('config must be FULL, A1 or B2')
    if config != 'B2' and llm is None:
        raise ValueError('FULL/A1 require an explicit client; no scripted fallback')
    if config == 'FULL' and budgets.challenge_rounds != 1:
        raise ValueError('FULL requires one challenge round')
    cid = safe_case.get('case_id')
    trace_id = f'{cid}:{config}:r{repetition}'
    started, start = utc_now(), time.perf_counter()
    prepared = None
    stage = 'preparation'
    try:
        prepared = prepare_case(safe_case)
        stage = 'diagnosis'
        if config == 'B2':
            trace = RulesOnlyAdapter(thresholds).run_case(prepared, trace_id=trace_id)
        else:
            trace = run_case(prepared, llm=llm, verifier=ClaimVerifier(thresholds),
                             resolver=ChallengeResolver(thresholds) if config == 'FULL' else None,
                             coordinator=Coordinator(thresholds, use_corroborated_blackhole=config == 'FULL'),
                             budgets=budgets,
                             config=config, thresholds=thresholds, repetition=repetition, seed=seed)
    except Exception as exc:
        trace = failed_trace(cid, trace_id, config, thresholds, stage, exc)
    trace.update(runner_version=RUNNER_VERSION, repetition=repetition, seed=seed,
                 started_at=started, runtime_s=round(time.perf_counter() - start, 6),
                 threshold_config_id=thresholds.config_id, compatibility_revision=COMPATIBILITY_REVISION)
    trace.setdefault('model', None if config == 'B2' else
                     llm.describe() if hasattr(llm, 'describe') else {'name': llm.model_name})
    trace.setdefault('tokens', dict(prompt_tokens=0, completion_tokens=0))
    trace.setdefault('events', [])
    trace.setdefault('initial_claims', trace.get('claims', []))
    trace.setdefault('phase_b_actions', {})
    if not trace.get('components'):
        trace['components'] = dict(verifier=ClaimVerifier(thresholds).name,
                                   coordinator=Coordinator(thresholds).name,
                                   resolver=ChallengeResolver(thresholds).name if config == 'FULL' else None)
    if config == 'B2':
        trace['events'] = [dict(type='verifier', target_id=r['target_id'], status=r['status'])
                           for r in trace.get('verifier_results', [])]
        trace['events'].append(dict(type='coordinator', decision_row=trace['result']['decision_row'],
                                    diagnosis=trace['result']['diagnosis']))
    trace['counts'] = dict(initial_llm_calls=0, retries=0, tool_calls=0, challenges=0,
                           llm_calls=0) | trace.get('counts', {})
    trace['safe_evidence'] = prepared
    return trace


def prediction(trace):
    result, counts, tokens = trace['result'], trace['counts'], trace['tokens']
    return dict(case_id=result['case_id'], trace_id=trace['trace_id'], config=trace['config'],
                repetition=trace['repetition'], seed=trace['seed'], status=result['status'],
                diagnosis=result['diagnosis'], decision_row=result['decision_row'],
                runtime_s=trace['runtime_s'], llm_calls=counts['llm_calls'],
                initial_llm_calls=counts['initial_llm_calls'], tool_calls=counts['tool_calls'],
                retries=counts['retries'], challenges=counts['challenges'],
                prompt_tokens=tokens.get('prompt_tokens'), completion_tokens=tokens.get('completion_tokens'),
                error_code=(result.get('error') or {}).get('code'))


def run_dataset(dataset, output_dir, *, config='B2', limit=None, case_ids=None,
                repetition=1, seed=None, thresholds_path=None, budgets_path=None,
                model_path=None, llm=None, allow_live=False):
    """One file/config/repetition. Selection is label-blind; no scoring join.

    case_ids is an explicit list, not a sampling recipe. Ingestion failures with
    no trustworthy case ID are retained with null case_id and a line-based trace.
    """
    dataset, output = Path(dataset).resolve(), Path(output_dir).resolve()
    if config not in ('FULL', 'A1', 'B2') or type(repetition) is not int or repetition < 1:
        raise ValueError('valid config and positive repetition required')
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError('limit must be positive')
    if seed is not None and type(seed) is not int:
        raise ValueError('seed must be an integer')
    if case_ids is not None and (not case_ids or len(set(case_ids)) != len(case_ids)
                                or any(not isinstance(i, str) for i in case_ids)):
        raise ValueError('case_ids must be nonempty unique strings')
    if case_ids is not None and limit is not None:
        raise ValueError('use case IDs or limit, not both')
    # Evidence-bearing artifacts must remain within the repository ignored area.
    if not output.is_relative_to((ROOT / 'scratch').resolve()):
        raise ValueError('output directory must be under repository scratch/')
    tp = Path(thresholds_path or ROOT / 'config/thresholds.yaml')
    bp = Path(budgets_path or ROOT / 'config/budgets.yaml')
    mp = Path(model_path or ROOT / 'config/model.yaml')
    thresholds, budgets = load_thresholds(tp), load_budgets(bp)
    model = None
    if config != 'B2':
        if config == 'FULL' and budgets.challenge_rounds != 1:
            raise ValueError('FULL requires one challenge round')
        if llm is None:
            if not allow_live or os.getenv('ECHO_ALLOW_LIVE') != '1':
                raise ValueError('live execution requires --live and ECHO_ALLOW_LIVE=1')
            model = load_model_config(mp)
            llm = OpenRouterClient(model, budgets)
        elif isinstance(llm, OpenRouterClient):
            if not allow_live or os.getenv('ECHO_ALLOW_LIVE') != '1':
                raise ValueError('live execution requires explicit opt-in')
            model = llm.cfg
    # Readable input/config and identities are checked before reserving output.
    source_hash = digest(dataset)
    manifest = dict(runner_version=RUNNER_VERSION, created_at=utc_now(), config=config,
                    repetition=repetition, seed=seed, dataset=dict(name=dataset.name, sha256=source_hash),
                    selection=dict(limit=limit, case_ids=case_ids), code=code_identity(),
                    environment=environment_identity(),
                    compatibility_revision=COMPATIBILITY_REVISION,
                    thresholds=dict(sha256=digest(tp), settings=asdict(thresholds)),
                    budgets=dict(sha256=digest(bp), settings=asdict(budgets)),
                    model=None if config == 'B2' else llm.describe(),
                    model_configuration=asdict(model) if model else None,
                    model_config_sha256=digest(mp) if model else None,
                    token_count_policy='existing agent ledger; unavailable usage may appear as zero',
                    schema_note='C-local runner v1; not a published shared schema or frozen experiment protocol')
    manifest['manifest_sha256'] = hashlib.sha256(encoded(manifest).encode()).hexdigest()
    output.mkdir(parents=True, exist_ok=False)
    (output / 'manifest.json').write_text(encoded(manifest) + '\n', encoding='utf-8')
    snapshots = output / 'configuration'
    snapshots.mkdir()
    (snapshots / 'thresholds.json').write_text(tp.read_text(encoding='utf-8'), encoding='utf-8')
    (snapshots / 'budgets.json').write_text(encoded(budgets), encoding='utf-8')
    (snapshots / 'model.json').write_text(encoded(manifest['model_configuration']), encoding='utf-8')
    summary = dict(runner_version=RUNNER_VERSION, state='running', attempted=0,
                   completed=0, execution_failed=0, ingestion_failed=0, selected_case_ids=[],
                   missing_requested_case_ids=[], manifest_sha256=manifest['manifest_sha256'])
    (output / 'run_summary.json').write_text(encoded(summary) + '\n', encoding='utf-8')
    seen = set()
    wanted = set(case_ids) if case_ids is not None else None
    try:
        with dataset.open(encoding='utf-8') as source, \
                (output / 'traces.jsonl').open('w', encoding='utf-8') as traces, \
                (output / 'predictions.jsonl').open('w', encoding='utf-8') as predictions, \
                (output / 'failures.jsonl').open('w', encoding='utf-8') as failures:
            for line_number, line in enumerate(source, 1):
                if not line.strip():
                    continue
                try:
                    safe, _scoring = parse_record(line, dataset.name)
                    del _scoring
                except Exception as exc:
                    trace = failed_trace(None, f'ingestion:line{line_number}:{config}:r{repetition}',
                                         config, thresholds, 'ingestion', exc)
                    trace.update(runner_version=RUNNER_VERSION, repetition=repetition, seed=seed,
                                 started_at=utc_now(), runtime_s=0, model=None)
                    summary['ingestion_failed'] += 1
                else:
                    cid = safe['case_id']
                    if wanted is not None and cid not in wanted:
                        continue
                    if cid in seen:
                        trace = failed_trace(cid, f'{cid}:{config}:r{repetition}:duplicate-line{line_number}',
                                             config, thresholds, 'ingestion', ValueError())
                        trace.update(repetition=repetition, seed=seed, started_at=utc_now(), runtime_s=0)
                        summary['ingestion_failed'] += 1
                    else:
                        seen.add(cid)
                        summary['selected_case_ids'].append(cid)
                        trace = diagnose_case(safe, config=config, thresholds=thresholds, budgets=budgets,
                                              llm=llm, repetition=repetition, seed=seed)
                trace.update(source_line=line_number, manifest_sha256=manifest['manifest_sha256'])
                # Serialize the whole pair before writing either record.
                trace_text, pred_text = encoded(trace), encoded(prediction(trace))
                traces.write(trace_text + '\n'); traces.flush()
                predictions.write(pred_text + '\n'); predictions.flush()
                summary['attempted'] += 1
                summary[trace['result']['status']] += 1
                if trace['result']['status'] == 'execution_failed':
                    failures.write(encoded(dict(trace_id=trace['trace_id'], case_id=trace['result']['case_id'],
                                                source_line=line_number, stage=trace.get('failure_stage', 'diagnosis'),
                                                error=trace['result']['error'])) + '\n')
                    failures.flush()
                if limit is not None and summary['attempted'] >= limit:
                    break
            summary['missing_requested_case_ids'] = sorted((wanted or set()) - seen)
            summary['state'] = 'complete' if not summary['missing_requested_case_ids'] else 'incomplete_selection'
    except BaseException:
        summary['state'] = 'interrupted_or_persistence_failed'
        raise
    finally:
        summary['finished_at'] = utc_now()
        (output / 'run_summary.json').write_text(encoded(summary) + '\n', encoding='utf-8')
        try:  # human-readable companion; never affects the machine-readable outputs
            (output / 'summary.txt').write_text(text_summary(output, summary, config), encoding='utf-8')
        except Exception:
            pass
    return summary


def text_summary(output, summary, config):
    """Human-readable digest of run_summary.json + predictions.jsonl. Codes only:
    no error messages, evidence values, labels or model text."""
    path = Path(output) / 'predictions.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()] if path.exists() else []
    count = lambda key: ', '.join(f'{k}={v}' for k, v in sorted(
        Counter(str(r[key]) for r in rows).items())) or 'none'
    total = lambda key: sum(r[key] or 0 for r in rows)
    lines = [f"ECHO-IoV run ({summary.get('runner_version')}) config={config} state={summary.get('state')}",
             f"attempted={summary.get('attempted')} completed={summary.get('completed')} "
             f"execution_failed={summary.get('execution_failed')} ingestion_failed={summary.get('ingestion_failed')}",
             f"missing_requested_case_ids={summary.get('missing_requested_case_ids')}",
             f"diagnosis: {count('diagnosis')}", f"decision_row: {count('decision_row')}",
             f"requests: llm_calls={total('llm_calls')} retries={total('retries')} tool_calls={total('tool_calls')} "
             f"challenges={total('challenges')} prompt_tokens={total('prompt_tokens')} "
             f"completion_tokens={total('completion_tokens')}", "cases:"]
    lines += [f"  {r['case_id']}  {r['status']:<16} {r['decision_row']:<3} {str(r['diagnosis']):<21} "
              f"error={r['error_code'] or '-'} llm_calls={r['llm_calls']} runtime_s={r['runtime_s']}" for r in rows]
    return '\n'.join(lines) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', default=os.getenv('ECHO_DATASET'),
                        help='JSONL file; defaults to $ECHO_DATASET (no built-in path)')
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--config', choices=('FULL', 'A1', 'B2'), default='B2')
    parser.add_argument('--limit', type=int)
    parser.add_argument('--case-ids', help='JSON containing case_ids (existing A split-file shape)')
    parser.add_argument('--case-id', action='append', dest='case_id_list', metavar='CASE_ID',
                        help='select one case; repeat for a small batch (combinable with --case-ids)')
    parser.add_argument('--repetition', type=int, default=1)
    parser.add_argument('--seed', type=int)
    parser.add_argument('--thresholds', dest='thresholds_path')
    parser.add_argument('--budgets', dest='budgets_path')
    parser.add_argument('--model', dest='model_path')
    parser.add_argument('--live', action='store_true')
    args = vars(parser.parse_args(argv))
    if not args['dataset']:
        parser.exit(2, 'No dataset: pass --dataset <file.jsonl> or set ECHO_DATASET. The validation file is '
                       'medium_validation_sft.jsonl from the Monitoring-Dataset package '
                       '(see docs/INTEGRATION_RUNBOOK.md).\n')
    try:
        ids_path = args.pop('case_ids')
        listed = args.pop('case_id_list') or []
        ids = json.loads(Path(ids_path).read_text(encoding='utf-8'))['case_ids'] if ids_path else []
        args['case_ids'] = list(dict.fromkeys(list(ids) + listed)) or None
        args['allow_live'] = args.pop('live')
        summary = run_dataset(**args)
    except (ValueError, OSError, ImportError, KeyError, TypeError) as exc:
        parser.exit(2, f'Runner could not start or persist output: {type(exc).__name__}. Check configuration, paths, dependencies and live opt-in.\n')
    print(encoded(summary))
    try:
        print((Path(args['output_dir']) / 'summary.txt').read_text(encoding='utf-8'), file=sys.stderr, end='')
    except OSError:
        pass
    return 0 if summary['state'] == 'complete' and summary['execution_failed'] == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
