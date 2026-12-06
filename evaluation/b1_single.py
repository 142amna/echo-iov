"""B1 single-agent baseline: no tools, verifier, or coordinator."""

import json
import time
from pathlib import Path

from echo_iov.evidence.views import view_for

PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts/single_agent.md"
ROLES = ("FAA", "BNCA", "MFAA")
LABELS = ("malicious_consistent", "benign", "inconclusive")

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["agent", "case_id", "diagnosis", "evidence_ids", "justification"],
    "properties": {
        "agent": {"type": "string", "enum": ["SINGLE"]},
        "case_id": {"type": "string"},
        "diagnosis": {"type": "string", "enum": list(LABELS)},
        "evidence_ids": {"type": "array", "items": {"type": "string"}},
        "justification": {"type": "string", "maxLength": 400},
    },
}


def default_evidence(case_evidence):
    """Union of the three role-specific default views, deduplicated by ID."""
    records = {}
    for role in ROLES:
        for record in view_for(role, case_evidence["evidence"]):
            records.setdefault(record.evidence_id, record)
    return [record.to_dict() for record in records.values()]


def validate_output(text, case_id, allowed_ids):
    """Validate the model's direct diagnosis without rule verification."""
    try:
        obj = json.loads(text)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_json") from exc

    if not isinstance(obj, dict) or set(obj) != set(SCHEMA["required"]):
        raise ValueError("schema_violation")

    if obj["agent"] != "SINGLE" or obj["case_id"] != case_id:
        raise ValueError("schema_violation")

    if type(obj["diagnosis"]) is not str or obj["diagnosis"] not in LABELS:
        raise ValueError("schema_violation")

    ids = obj["evidence_ids"]
    if not isinstance(ids, list) or any(
        type(eid) is not str or eid not in allowed_ids for eid in ids
    ):
        raise ValueError("schema_violation")

    if len(ids) != len(set(ids)):
        raise ValueError("schema_violation")

    justification = obj["justification"]
    if type(justification) is not str or not 1 <= len(justification) <= 400:
        raise ValueError("schema_violation")

    return obj


def run_b1(case_evidence, llm, *, seed=None, repetition=1):
    """Run one case with at most two LLM attempts; never use ground truth."""
    start = time.perf_counter()
    case_id = case_evidence["case_id"]
    evidence = default_evidence(case_evidence)
    allowed_ids = {record["evidence_id"] for record in evidence}

    messages = [
        {"role": "system", "content": PROMPT_PATH.read_text(encoding="utf-8")},
        {"role": "user", "content": json.dumps({
            "case_id": case_id,
            "window_duration_s": case_evidence["window_duration_s"],
            "evidence": evidence,
        }, ensure_ascii=False, default=str)},
    ]

    counts = {"llm_calls": 0, "initial_llm_calls": 0,
              "retries": 0, "tool_calls": 0, "challenges": 0}
    tokens = {"prompt_tokens": 0, "completion_tokens": 0}
    unknown_tokens = set()
    result = None
    error_code = None

    for attempt in range(2):
        counts["llm_calls"] += 1
        if attempt == 0:
            counts["initial_llm_calls"] += 1
        else:
            counts["retries"] += 1

        try:
            response = llm.complete(
                messages, schema=SCHEMA, schema_name="b1_single", seed=seed
            )
        except Exception:
            error_code = "model_unavailable"
            break

        for name in tokens:
            value = getattr(response, name, None)
            if value is None:
                unknown_tokens.add(name)
            elif type(value) is int and value >= 0:
                tokens[name] += value
            else:
                unknown_tokens.add(name)

        if response.status != "ok":
            error_code = response.status
        else:
            try:
                result = validate_output(response.text, case_id, allowed_ids)
                error_code = None
                break
            except ValueError as exc:
                error_code = str(exc)

        if error_code not in ("invalid_json", "schema_violation", "timeout"):
            break

    for name in unknown_tokens:
        tokens[name] = None

    completed = result is not None
    return {
        "case_id": case_id,
        "trace_id": f"{case_id}:B1:r{repetition}",
        "config": "B1",
        "repetition": repetition,
        "seed": seed,
        "status": "completed" if completed else "execution_failed",
        "diagnosis": result["diagnosis"] if completed else None,
        "decision_row": None,
        "evidence_ids": result["evidence_ids"] if completed else [],
        "justification": result["justification"] if completed else None,
        "runtime_s": round(time.perf_counter() - start, 6),
        **counts,
        **tokens,
        "error_code": None if completed else error_code,
    }
