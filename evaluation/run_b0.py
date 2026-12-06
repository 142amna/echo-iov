"""Run the non-agentic B0 baseline using the calibrated watchdog-loss rule."""

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from echo_iov.data.loader import parse_record
from echo_iov.evidence.derived import wd_loss_ratio
from echo_iov.rules.config import load_thresholds, b0_prediction


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def run(dataset, output_dir, limit=None):
    dataset = dataset.resolve()
    threshold_path = (ROOT / "config/thresholds.yaml").resolve()

    if limit is not None and limit < 1:
        raise ValueError("Limit must be positive")

    if output_dir.exists():
        raise FileExistsError(f"Output directory already exists: {output_dir}")

    thresholds = load_thresholds(threshold_path)

    predictions = []
    case_ids = []
    seen = set()

    with dataset.open(encoding="utf-8") as file:
        for line in file:
            if not line.strip():
                continue
            if limit is not None and len(predictions) >= limit:
                break

            started = time.perf_counter()

            case, _scoring_record = parse_record(line, dataset.name)
            # _scoring_record is deliberately never used for prediction.

            case_id = case["case_id"]
            if case_id in seen:
                raise ValueError(f"Duplicate case ID: {case_id}")
            seen.add(case_id)

            sources = case["raw"].get("raw_sources") or {}
            watchdog = sources.get("watchdog_direct_observation") or {}

            if not isinstance(watchdog, dict):
                raise ValueError(f"Invalid watchdog evidence: {case_id}")

            loss = wd_loss_ratio(
                watchdog.get("packets_overheard_received"),
                watchdog.get("packets_overheard_forwarded"),
            )

            diagnosis = b0_prediction(loss.value, thresholds)

            predictions.append({
                "case_id": case_id,
                "config": "B0",
                "repetition": 1,
                "seed": None,
                "status": "completed",
                "diagnosis": diagnosis,
                "decision_row": None,
                "error_code": None,
                "runtime_s": time.perf_counter() - started,
                "llm_calls": 0,
                "initial_llm_calls": 0,
                "retries": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "tool_calls": 0,
                "challenges": 0,
                "trace_id": None,
            })
            case_ids.append(case_id)

    if not predictions:
        raise ValueError("No dataset records were selected")

    manifest = {
        "runner_version": "d-b0-v1",
        "config": "B0",
        "dataset": {
            "name": dataset.name,
            "sha256": sha256(dataset),
        },
        "selection": {
            "case_ids": case_ids,
            "limit": limit,
        },
        "repetition": 1,
        "seed": None,
        "model": None,
        "model_config_sha256": None,
        "thresholds": {
            "sha256": sha256(threshold_path),
            "settings": {
                "b0": thresholds.b0,
                "b0_enabled": thresholds.b0_enabled,
            },
        },
        "code_sha256": sha256(Path(__file__)),
    }

    summary = {
        "runner_version": "d-b0-v1",
        "state": "complete",
        "attempted": len(predictions),
        "completed": len(predictions),
        "execution_failed": 0,
        "ingestion_failed": 0,
        "selected_case_ids": case_ids,
        "missing_requested_case_ids": [],
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }

    output_dir.mkdir(parents=True)

    with (output_dir / "predictions.jsonl").open(
        "w", encoding="utf-8"
    ) as file:
        for prediction in predictions:
            file.write(json.dumps(prediction) + "\n")

    save_json(output_dir / "manifest.json", manifest)
    save_json(output_dir / "run_summary.json", summary)

    counts = {}
    for prediction in predictions:
        label = prediction["diagnosis"]
        counts[label] = counts.get(label, 0) + 1

    print("B0 run completed")
    print("Attempted:", len(predictions))
    print("Prediction counts:", counts)
    print("Output:", output_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    run(args.dataset, args.output_dir, args.limit)
