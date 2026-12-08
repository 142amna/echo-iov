"""Split one raw JSONL record into an agent-safe part and a scoring part."""

import copy
import json

from echo_iov.data.ids import make_case_id
from echo_iov.data.labels import map_label


def _strip_hidden_fields(evidence: dict) -> dict:
    """Return a copy of the evidence with hidden fields removed."""
    safe = copy.deepcopy(evidence)

    # Identifiers and text that agents must not see.
    for key in ("session_id", "monitored_node", "task_instruction"):
        safe.pop(key, None)

    # Absolute time is not used by any rule.
    window = safe.get("window", {})
    window.pop("start_s", None)
    window.pop("end_s", None)

    # DATASET_SCHEMA 4: a source may be absent or null; null stays null (missing
    # evidence downstream), it must not crash the hidden-field strip.
    raw = safe.get("raw_sources") or {}
    for source, hidden in (("protocol_message", "willingness_samples"),
                           ("blockchain_read", "payment_status")):
        if isinstance(raw.get(source), dict):
            raw[source].pop(hidden, None)

    return safe


def parse_record(line: str, split_file: str):
    """Parse one JSONL line.

    Returns (agent_case, scoring_record), two separate dictionaries.
    """
    record = json.loads(line)
    sample_id = record["sample_id"]
    case_id = make_case_id(split_file, sample_id)

    # The evidence is a JSON string inside the user message.
    evidence = json.loads(record["messages"][1]["content"])

    # Agent side: built ONLY from the evidence.
    agent_case = {
        "case_id": case_id,
        "window_duration_s": evidence["window"]["duration_s"],
        "raw": _strip_hidden_fields(evidence),
    }

    # Scoring side: labels and hidden identifiers.
    true_behavior = record["ground_truth"]["true_behavior"]
    scoring_record = {
        "case_id": case_id,
        "split_file": split_file,
        "sample_id": sample_id,
        "true_behavior": true_behavior,
        "diagnosis_label": map_label(true_behavior),
        "generation_case": record["ground_truth"]["generation_case"],
        "difficulty": record["ground_truth"]["difficulty"],
        "session_id": evidence.get("session_id"),
        "monitored_node": evidence.get("monitored_node"),
    }

    return agent_case, scoring_record

def load_file(path):
    """Read a whole JSONL file.

    Returns (agent_cases, scoring_records), two lists in file order.
    """
    from pathlib import Path

    path = Path(path)
    agent_cases = []
    scoring_records = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue  # skip blank lines
            agent_case, scoring = parse_record(line, path.name)
            agent_cases.append(agent_case)
            scoring_records.append(scoring)
    return agent_cases, scoring_records