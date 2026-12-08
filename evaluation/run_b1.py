"""Dataset runner for the B1 single-agent baseline."""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from echo_iov.agents.llm_client import make_openrouter_client
from echo_iov.agents.workflow import prepare_case
from echo_iov.data.loader import parse_record

from evaluation.b1_single import run_b1
from evaluation.run_b0 import save_json, sha256


def run(dataset, output_dir, llm, *, limit=None, repetition=1, seed=1):
    dataset = Path(dataset).resolve()
    output_dir = Path(output_dir).resolve()

    if limit is not None and limit < 1:
        raise ValueError("Limit must be positive")
    if repetition < 1:
        raise ValueError("Repetition must be positive")
    if output_dir.exists():
        raise FileExistsError(f"Output directory exists: {output_dir}")

    predictions = []
    case_ids = []
    seen = set()
    output_dir.mkdir(parents=True)
    prediction_path = output_dir / "predictions.jsonl"

    with dataset.open(encoding="utf-8") as source:
        for line in source:
            if not line.strip():
                continue
            if limit is not None and len(case_ids) >= limit:
                break

            agent_case, _scoring_record = parse_record(
                line, dataset.name
            )
            # Never use scoring data when generating a prediction.
            case_id = agent_case["case_id"]

            if case_id in seen:
                raise ValueError(f"Duplicate case ID: {case_id}")
            seen.add(case_id)

            prepared = prepare_case(agent_case)
            prediction = run_b1(
                prepared,
                llm,
                seed=seed,
                repetition=repetition,
            )

            with prediction_path.open("a", encoding="utf-8") as saved:
                saved.write(json.dumps(prediction, ensure_ascii=False) + "\n")
                saved.flush()

            predictions.append(prediction)
            case_ids.append(case_id)

            completed_so_far = sum(
                p["status"] == "completed" for p in predictions
            )
            checkpoint = {
                "runner_version": "d-b1-v1",
                "state": "in_progress",
                "attempted": len(predictions),
                "completed": completed_so_far,
                "execution_failed": len(predictions) - completed_so_far,
                "ingestion_failed": 0,
                "selected_case_ids": list(case_ids),
                "missing_requested_case_ids": [],
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            checkpoint_path = output_dir / "run_summary.json"
            temporary_path = output_dir / "run_summary.json.tmp"
            save_json(temporary_path, checkpoint)
            temporary_path.replace(checkpoint_path)

    if not predictions:
        raise ValueError("No dataset records selected")

    config_dir = ROOT / "config"
    model_path = config_dir / "model.yaml"
    budget_path = config_dir / "budgets.yaml"
    threshold_path = config_dir / "thresholds.yaml"
    prompt_path = ROOT / "prompts/single_agent.md"

    manifest = {
        "runner_version": "d-b1-v1",
        "config": "B1",
        "dataset": {
            "name": dataset.name,
            "sha256": sha256(dataset),
        },
        "selection": {
            "case_ids": case_ids,
            "limit": limit,
        },
        "repetition": repetition,
        "seed": seed,
        "model": llm.describe(),
        "model_config_sha256": sha256(model_path),
        "thresholds": {"sha256": sha256(threshold_path)},
        "budgets": {"sha256": sha256(budget_path)},
        "prompt_sha256": sha256(prompt_path),
        "code_sha256": {
            "runner": sha256(Path(__file__)),
            "single": sha256(ROOT / "evaluation/b1_single.py"),
        },
    }

    completed = sum(
        p["status"] == "completed" for p in predictions
    )
    summary = {
        "runner_version": "d-b1-v1",
        "state": "complete",
        "attempted": len(predictions),
        "completed": completed,
        "execution_failed": len(predictions) - completed,
        "ingestion_failed": 0,
        "selected_case_ids": case_ids,
        "missing_requested_case_ids": [],
        "finished_at": datetime.now(timezone.utc).isoformat(),
    }

    save_json(output_dir / "manifest.json", manifest)
    save_json(output_dir / "run_summary.json", summary)

    counts = Counter(
        p["diagnosis"] if p["status"] == "completed"
        else "execution_failed"
        for p in predictions
    )

    print("B1 dataset run completed")
    print("Attempted:", len(predictions))
    print("Completed:", completed)
    print("Execution failed:", len(predictions) - completed)
    print("Prediction counts:", dict(counts))
    print("Output:", output_dir)

    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--repetition", type=int, default=1)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()

    if not args.live or os.getenv("ECHO_ALLOW_LIVE") != "1":
        parser.error(
            "Live B1 requires --live and ECHO_ALLOW_LIVE=1. "
            "Use FakeLLM through run() for offline testing."
        )

    if args.limit is None or args.limit < 1:
        parser.error("Live B1 requires a positive --limit to control API usage.")

    client = make_openrouter_client()
    run(
        args.dataset,
        args.output_dir,
        client,
        limit=args.limit,
        repetition=args.repetition,
        seed=args.seed,
    )
