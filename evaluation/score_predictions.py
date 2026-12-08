"""Score ECHO-IoV predictions with selection-aware failure accounting."""

import argparse
import json
from pathlib import Path

from metrics import classification_metrics
from resource_metrics import resource_metrics


def load_jsonl(path):
    records = []
    with open(path, "r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, 1):
            if line.strip():
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Invalid JSON at {path}:{line_number}"
                    ) from exc
    return records


def score(prediction_path, scoring_path, summary_path=None):
    predictions = load_jsonl(prediction_path)
    ground_truth = load_jsonl(scoring_path)

    truth_by_id = {}
    for record in ground_truth:
        case_id = record["case_id"]
        if case_id in truth_by_id:
            raise ValueError(f"Duplicate ground-truth case ID: {case_id}")
        truth_by_id[case_id] = record["diagnosis_label"]

    if summary_path is None:
        summary_path = prediction_path.parent / "run_summary.json"

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    selected = summary["selected_case_ids"]
    selected_ids = set(selected)

    if len(selected) != len(selected_ids):
        raise ValueError("Duplicate selected case IDs in run summary")

    unknown_selected = sorted(selected_ids - set(truth_by_id))
    if unknown_selected:
        raise ValueError(f"Selected IDs missing from ground truth: {unknown_selected}")

    y_true = []
    y_pred = []
    seen_ids = set()
    failures = 0
    ingestion_failures = 0

    for record in predictions:
        case_id = record.get("case_id")

        if case_id in seen_ids:
            raise ValueError(f"Duplicate prediction case ID: {case_id}")
        seen_ids.add(case_id)

        if case_id not in selected_ids:
            raise ValueError(f"Prediction for unselected case: {case_id}")

        status = record.get("status")

        if status == "completed":
            y_true.append(truth_by_id[case_id])
            y_pred.append(record["diagnosis"])
        elif status == "execution_failed":
            failures += 1
        elif status == "ingestion_failed":
            ingestion_failures += 1
        else:
            raise ValueError(f"Unknown prediction status for {case_id}: {status}")

    missing_ids = sorted(selected_ids - seen_ids)

    if len(predictions) != summary["attempted"]:
        raise ValueError("Prediction count disagrees with run summary")
    if len(y_true) != summary["completed"]:
        raise ValueError("Completed count disagrees with run summary")
    if failures != summary["execution_failed"]:
        raise ValueError("Execution failure count disagrees with run summary")
    if ingestion_failures != summary["ingestion_failed"]:
        raise ValueError("Ingestion failure count disagrees with run summary")

    return {
        "total_ground_truth_cases": len(ground_truth),
        "selected_cases": len(selected_ids),
        "unselected_cases": len(ground_truth) - len(selected_ids),
        "prediction_records": len(predictions),
        "completed_matched_cases": len(y_true),
        "execution_failures": failures,
        "ingestion_failures": ingestion_failures,
        "missing_prediction_count": len(missing_ids),
        "resources": resource_metrics(predictions),
        "metrics": classification_metrics(y_true, y_pred) if y_true else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--predictions", required=True)
    parser.add_argument("--scoring", required=True)
    parser.add_argument("--summary")
    args = parser.parse_args()

    results = score(
        Path(args.predictions),
        Path(args.scoring),
        Path(args.summary) if args.summary else None,
    )

    print(json.dumps(results, indent=2))
