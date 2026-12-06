"""Aggregate compatible ECHO-IoV experiment repetitions."""

import argparse
import json
from pathlib import Path
from statistics import mean, stdev

from score_predictions import score


COMPATIBILITY_FIELDS = (
    "config",
    "dataset",
    "selection",
    "model",
    "model_config_sha256",
    "thresholds",
    "budgets",
    "token_count_policy",
    "compatibility_revision",
    "runner_version",
)


def mean_sd(values):
    if not values:
        return {"mean": None, "sd": None, "n": 0}
    return {
        "mean": mean(values),
        "sd": stdev(values) if len(values) > 1 else None,
        "n": len(values),
    }


def aggregate(run_dirs, scoring_path):
    if not run_dirs:
        raise ValueError("At least one run directory is required")

    reference = None
    reference_selected_ids = None
    repetitions = set()
    results = []

    for folder in map(Path, run_dirs):
        manifest = json.loads(
            (folder / "manifest.json").read_text()
        )
        summary = json.loads(
            (folder / "run_summary.json").read_text()
        )

        signature = {
            field: manifest.get(field)
            for field in COMPATIBILITY_FIELDS
        }

        if reference is None:
            reference = signature
        elif signature != reference:
            raise ValueError(
                f"Incompatible experiment settings: {folder}"
            )

        repetition = manifest.get("repetition")
        if repetition in repetitions:
            raise ValueError(
                f"Duplicate repetition number: {repetition}"
            )
        repetitions.add(repetition)

        manifest_ids = manifest["selection"].get("case_ids")
        summary_ids = summary["selected_case_ids"]

        if len(summary_ids) != len(set(summary_ids)):
            raise ValueError(f"Duplicate selected case IDs: {folder}")

        if manifest_ids is not None:
            if set(manifest_ids) != set(summary_ids):
                raise ValueError(
                    f"Manifest/summary case mismatch: {folder}"
                )

        if reference_selected_ids is None:
            reference_selected_ids = set(summary_ids)
        elif set(summary_ids) != reference_selected_ids:
            raise ValueError(
                f"Different selected cases across repetitions: {folder}"
            )

        scored = score(
            folder / "predictions.jsonl",
            scoring_path,
            folder / "run_summary.json",
        )

        if scored["missing_prediction_count"]:
            raise ValueError(
                f"Incomplete prediction records: {folder}"
            )

        if scored["selected_cases"] != len(summary_ids):
            raise ValueError(
                f"Selected case count mismatch: {folder}"
            )

        attempted = scored["prediction_records"]
        failed = (
            scored["execution_failures"]
            + scored["ingestion_failures"]
        )

        results.append({
            "directory": str(folder),
            "repetition": repetition,
            "attempted": attempted,
            "completed": scored["completed_matched_cases"],
            "failures": failed,
            "failure_rate": failed / attempted if attempted else None,
            "macro_f1": (
                scored["metrics"]["macro_f1"]
                if scored["metrics"] else None
            ),
            "accuracy": (
                scored["metrics"]["accuracy"]
                if scored["metrics"] else None
            ),
            "resources": scored["resources"],
        })

    def available(field):
        return [
            row[field] for row in results
            if row[field] is not None
        ]

    resource_fields = results[0]["resources"]["totals"]

    return {
        "configuration": reference["config"],
        "repetitions": len(results),
        "selected_cases_per_run": len(reference_selected_ids),
        "macro_f1": mean_sd(available("macro_f1")),
        "accuracy": mean_sd(available("accuracy")),
        "failure_rate": mean_sd(available("failure_rate")),
        "resources_per_run": {
            field: mean_sd([
                row["resources"]["totals"][field]
                for row in results
            ])
            for field in resource_fields
        },
        "runs": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", nargs="+", required=True)
    parser.add_argument("--scoring", required=True)
    args = parser.parse_args()

    output = aggregate(
        args.runs,
        Path(args.scoring),
    )
    print(json.dumps(output, indent=2))
