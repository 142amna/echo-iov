import json
from pathlib import Path

import pytest

from echo_iov.data.loader import parse_record

DATA = Path("data/raw/Monitoring-Dataset/medium_train_sft.jsonl")

pytestmark = pytest.mark.skipif(not DATA.exists(), reason="dataset not present")


def _first_line():
    with open(DATA, encoding="utf-8") as f:
        return f.readline()


def test_returns_two_separate_objects():
    agent_case, scoring = parse_record(_first_line(), DATA.name)
    assert agent_case is not scoring
    assert agent_case["case_id"] == scoring["case_id"]


def test_agent_case_has_no_label_or_hidden_text():
    agent_case, scoring = parse_record(_first_line(), DATA.name)
    text = json.dumps(agent_case)
    assert scoring["true_behavior"] not in text
    assert scoring["sample_id"] not in text
    assert scoring["generation_case"] not in text
    for word in ("ground_truth", "metadata", "session_id",
                 "monitored_node", "payment_status", "willingness_samples"):
        assert f'"{word}"' not in text


def test_scoring_record_has_mapped_label():
    _, scoring = parse_record(_first_line(), DATA.name)
    assert scoring["diagnosis_label"] in (
        "malicious_consistent", "benign", "inconclusive"
    )