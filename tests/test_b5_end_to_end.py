"""Batch 5: end-to-end runner tests over REAL validation cases (scripted model).

Dataset -> parse_record -> prepare_case -> views/tools -> FAA/BNCA/MFAA (scripted by
PromptOracle, which reads only the prompts sent) -> verifier -> resolver (FULL) ->
coordinator -> traces/predictions/failures/run_summary/summary.txt.
Scripted replies prove integration, not LLM reliability.
"""
import json

import pytest

from fixtures.b_realdata import DATA, THRESHOLDS, PromptOracle, agent_of, hidden_values, is_phase_b, payload_of, real_cases
from echo_iov import runner
from echo_iov.agents.llm_client import FakeLLM
from echo_iov.agents.workflow import prepare_case
from echo_iov.rules_only import RulesOnlyAdapter

pytestmark = pytest.mark.skipif(not DATA.exists(), reason="validation dataset not linked")
# Label-blind selection by B2 decision row (see batch2_row_coverage): D4 x2 (one with
# missing watchdog reports), D3, D1, D6.
CASES = ["c_228f18bf06", "c_fb3352bb5e", "c_4a0cb2e1be", "c_abea1aa5a9", "c_be4faf24e7"]
FAILING = "c_fb3352bb5e"
PREDICTION_KEYS = {"case_id", "trace_id", "config", "repetition", "seed", "status", "diagnosis", "decision_row",
                   "runtime_s", "llm_calls", "initial_llm_calls", "tool_calls", "retries", "challenges",
                   "prompt_tokens", "completion_tokens", "error_code"}


class MultiCaseModel:
    """One scripted model for a whole batch: routes each prompt to that case's oracle."""

    def __init__(self, safe_by_id, faults=None):
        self.oracles = {cid: PromptOracle(prepare_case(s), THRESHOLDS) for cid, s in safe_by_id.items()}
        self.faults = {k: list(v) for k, v in (faults or {}).items()}

    def __call__(self, messages):
        cid = payload_of(messages)["case_id"]
        queue = self.faults.get((cid, agent_of(messages), "B" if is_phase_b(messages) else "A"))
        if queue:
            return queue.pop(0)
        return self.oracles[cid](messages)


@pytest.fixture(scope="module")
def selected():
    rows = {s["case_id"]: (s, sc) for s, sc in real_cases() if s["case_id"] in CASES}
    assert set(rows) == set(CASES)
    return rows


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    config = tmp_path / "config"
    config.mkdir()
    for name in ("thresholds.yaml", "budgets.yaml", "model.yaml"):
        (config / name).write_bytes((runner.ROOT / "config" / name).read_bytes())
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    return tmp_path


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("config", ["A1", "FULL"])
def test_batch_runs_cases_independently_and_reconciles(workspace, selected, config):
    bad = json.dumps(dict(agent="BNCA", case_id=FAILING, evidence_requests=[], claims=[dict(
        claim_id=f"{FAILING}:BNCA:1", case_id=FAILING, agent="BNCA", claim_type="observation", hypothesis="none",
        cause="none", basis="observed", rule_id="R-B2", strength=None, rule_variant=None,
        evidence_ids=[f"{FAILING}:QUEUE.queue_drop_percent"], statement="s", unevaluable_rules=[])]))
    model = MultiCaseModel({c: s for c, (s, _) in selected.items()}, faults={(FAILING, "BNCA", "A"): [bad, bad]})
    out = workspace / "scratch" / f"batch-{config}"
    summary = runner.run_dataset(DATA, out, config=config, case_ids=CASES, llm=FakeLLM([model] * 200), seed=1)

    # run-level accounting
    assert summary["state"] == "complete" and summary["attempted"] == 5
    assert summary["completed"] == 4 and summary["execution_failed"] == 1 and summary["ingestion_failed"] == 0
    traces, preds, failures = read(out / "traces.jsonl"), read(out / "predictions.jsonl"), read(out / "failures.jsonl")
    assert len(traces) == len(preds) == 5 and [p["case_id"] for p in preds] == [t["result"]["case_id"] for t in traces]
    assert [f["case_id"] for f in failures] == [FAILING] and failures[0]["error"]["code"] == "schema_violation"
    assert sum(p["status"] == "completed" for p in preds) == summary["completed"]

    for trace, pred in zip(traces, preds):
        cid = pred["case_id"]
        assert set(pred) == PREDICTION_KEYS and pred["config"] == config and pred["seed"] == 1
        assert pred["status"] == trace["result"]["status"] and pred["diagnosis"] == trace["result"]["diagnosis"]
        assert pred["llm_calls"] == trace["counts"]["llm_calls"] <= 9
        if cid == FAILING:
            assert pred["decision_row"] == "D0" and pred["diagnosis"] is None and pred["error_code"] == "schema_violation"
            bnca = [e for e in trace["events"] if e["type"] == "llm_call" and e["agent"] == "BNCA"]
            assert [e["status"] for e in bnca] == ["schema_violation"] * 2
            assert "rule_outcome key is missing" in trace["result"]["error"]["message"]
            continue
        # one case failing must not change the others: they match the rules-only reference
        reference = RulesOnlyAdapter(THRESHOLDS).run_case(prepare_case(selected[cid][0]))["result"]
        assert (pred["decision_row"], pred["diagnosis"]) == (reference["decision_row"], reference["diagnosis"]), cid
        # traceability: decision basis -> accepted claims -> delivered evidence in the saved snapshot
        results = {r["target_id"]: r for r in trace["verifier_results"]}
        claim_ids = {c["claim_id"] for c in trace["claims"]}
        assert set(trace["result"]["decision_basis"]) <= claim_ids
        assert all(results[b]["status"] in ("accepted", "accepted_downgraded") for b in trace["result"]["decision_basis"])
        snapshot = {e["evidence_id"] for e in trace["safe_evidence"]["evidence"]}
        assert set(trace["result"]["evidence_ids"]) <= snapshot
        for c in trace["claims"]:
            assert set(c["evidence_ids"]) <= set(trace["phase_a_visible_ids"][c["agent"]])
        assert trace["components"]["coordinator"] == "stage7-coordinator"
        assert trace["components"]["resolver"] == ("stage6-challenge-resolver" if config == "FULL" else None)

    text = (out / "summary.txt").read_text(encoding="utf-8")
    assert "attempted=5 completed=4 execution_failed=1" in text and f"{FAILING}  execution_failed" in text
    blob = "\n".join(p.read_text(encoding="utf-8") for p in out.rglob("*") if p.is_file())
    for _, scoring in selected.values():
        for name, value in hidden_values(scoring).items():
            assert value not in blob, name


def test_cli_single_case_by_id_from_environment_dataset(workspace, monkeypatch, capsys):
    monkeypatch.setenv("ECHO_DATASET", str(DATA))
    out = workspace / "scratch" / "cli-one"
    assert runner.main(["--case-id", "c_228f18bf06", "--output-dir", str(out)]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["selected_case_ids"] == ["c_228f18bf06"]
    assert "attempted=1 completed=1" in captured.err and "c_228f18bf06" in captured.err
    assert read(out / "predictions.jsonl")[0]["decision_row"] == "D4"


def test_cli_small_batch_merges_repeated_case_ids(workspace, monkeypatch):
    monkeypatch.setenv("ECHO_DATASET", str(DATA))
    out = workspace / "scratch" / "cli-batch"
    assert runner.main(["--case-id", CASES[0], "--case-id", CASES[2], "--case-id", CASES[0],
                        "--output-dir", str(out)]) == 0
    assert sorted(p["case_id"] for p in read(out / "predictions.jsonl")) == sorted([CASES[0], CASES[2]])


def test_cli_without_dataset_fails_with_guidance(workspace, monkeypatch, capsys):
    monkeypatch.delenv("ECHO_DATASET", raising=False)
    with pytest.raises(SystemExit) as stop:
        runner.main(["--output-dir", str(workspace / "scratch" / "none")])
    assert stop.value.code == 2 and "ECHO_DATASET" in capsys.readouterr().err
    assert not (workspace / "scratch" / "none").exists()


def test_cli_missing_case_id_is_reported_not_invented(workspace, monkeypatch):
    monkeypatch.setenv("ECHO_DATASET", str(DATA))
    out = workspace / "scratch" / "cli-missing"
    assert runner.main(["--case-id", "c_0000000000", "--output-dir", str(out)]) == 1
    summary = json.loads((out / "run_summary.json").read_text(encoding="utf-8"))
    assert summary["state"] == "incomplete_selection" and summary["missing_requested_case_ids"] == ["c_0000000000"]
    assert read(out / "predictions.jsonl") == []
