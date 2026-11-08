from pathlib import Path

import pytest

from echo_iov.data.leakage_guard import check_no_leakage, LeakageError
from echo_iov.data.loader import load_file

DATA = Path("data/raw/Monitoring-Dataset/medium_train_sft.jsonl")


def test_guard_rejects_forbidden_key_at_depth():
    bad = {"a": [{"b": {"Ground_Truth": 1}}]}
    with pytest.raises(LeakageError):
        check_no_leakage(bad)


def test_guard_rejects_label_value():
    with pytest.raises(LeakageError):
        check_no_leakage({"note": "this is honest_normal"})


def test_guard_allows_monitored_node_report():
    # Legitimate evidence key whose name contains a forbidden word.
    check_no_leakage({"monitored_node_report": {"queue_drop_percent": 1.0}})


@pytest.mark.skipif(not DATA.exists(), reason="dataset not present")
def test_first_500_train_agent_cases_are_clean():
    agent_cases, scoring = load_file(DATA)
    gen_cases = {s["generation_case"] for s in scoring}
    for case in agent_cases[:500]:
        check_no_leakage(case, extra_forbidden_values=gen_cases)


@pytest.mark.skipif(not DATA.exists(), reason="dataset not present")
def test_load_file_counts_and_unique_ids():
    agent_cases, scoring = load_file(DATA)
    assert len(agent_cases) == len(scoring) == 7000
    ids = [c["case_id"] for c in agent_cases]
    assert len(set(ids)) == 7000