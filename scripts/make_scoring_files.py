"""Write scoring records (labels) to data/processed/. Git-ignored; scorer only."""

import json
import sys
from pathlib import Path

sys.path.insert(0, "src")

from echo_iov.data.loader import load_file

RAW = Path("data/raw/Monitoring-Dataset")
OUT = Path("data/processed")

FILES = [
    "medium_train_sft.jsonl",
    "medium_validation_sft.jsonl",
    "medium_test_sft.jsonl",
    "case_heldout_test_sft.jsonl",
    "hard_stress_test_sft.jsonl",
    "easy_test_sft.jsonl",
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        _, scoring = load_file(RAW / name)
        out_path = OUT / ("scoring_" + name.replace("_sft.jsonl", "") + ".jsonl")
        with open(out_path, "w", encoding="utf-8") as f:
            for rec in scoring:
                f.write(json.dumps(rec) + "\n")
        counts = {}
        for rec in scoring:
            counts[rec["diagnosis_label"]] = counts.get(rec["diagnosis_label"], 0) + 1
        print(name, len(scoring), counts)


if __name__ == "__main__":
    main()