"""Write the list of case IDs for each dataset file to data/splits/."""

import json
import sys
from pathlib import Path

# Allow running this script directly from the repo root.
sys.path.insert(0, "src")

from echo_iov.data.loader import load_file

RAW = Path("data/raw/Monitoring-Dataset")
OUT = Path("data/splits")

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
        agent_cases, _ = load_file(RAW / name)
        ids = [c["case_id"] for c in agent_cases]
        assert len(ids) == len(set(ids)), f"duplicate IDs in {name}"
        out_path = OUT / (name.replace("_sft.jsonl", "") + ".json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"split_file": name, "n_cases": len(ids), "case_ids": ids}, f)
        print(f"{name}: {len(ids)} cases -> {out_path}")


if __name__ == "__main__":
    main()