"""Write 5 sample AgentCase JSON files (train evidence only, no labels).

Output goes to scratch/samples/ (git-ignored) because the files contain
evidence values from the restricted dataset (DEC-03 still open).
"""
import json
from pathlib import Path

from echo_iov.data.loader import load_file
from echo_iov.data.leakage_guard import check_no_leakage
from echo_iov.evidence.store import build_case_evidence
from echo_iov.evidence.views import view_for

PATH = r"data\raw\Monitoring-Dataset\medium_train_sft.jsonl"
OUT = Path("scratch/samples")


def val(out, field):
    for r in out["evidence"]:
        if r.field == field and r.availability == "present":
            return r.value
    return None


def wanted():
    """name -> test applied to build_case_evidence output."""
    return {
        "normal_all_groups": lambda o: all(v == "present" for v in o["manifest"].values())
                                       and val(o, "counters_consistent") is True,
        "no_independent_watchdogs": lambda o: o["manifest"]["EXT_WATCHDOGS"] == "missing",
        "counters_inconsistent": lambda o: val(o, "counters_consistent") is False,
        "high_local_loss": lambda o: (val(o, "wd_loss_ratio") or 0) >= 0.9,
        "history_field_missing": lambda o: any(
            r.field.startswith("historical_") and r.availability == "missing"
            for r in o["evidence"]),
    }


def main():
    cases = load_file(PATH)[0]          # index 0 = agent cases (verified earlier)
    tests = wanted()
    found = {}
    for case in cases:
        out = build_case_evidence(case)
        for name, test in tests.items():
            if name not in found and test(out):
                found[name] = out
        if len(found) == len(tests):
            break
    missing = set(tests) - set(found)
    assert not missing, f"no case found for: {missing}"

    OUT.mkdir(parents=True, exist_ok=True)
    for name, out in found.items():
        doc = {
            "schema_version": "0.1",
            "case_id": out["case_id"],
            "window_duration_s": out["window_duration_s"],
            "manifest": out["manifest"],
            "views": {a: [r.to_dict() for r in view_for(a, out["evidence"])]
                      for a in ("FAA", "BNCA", "MFAA")},
        }
        check_no_leakage(doc)
        (OUT / f"sample_{name}.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")
        print("wrote", f"sample_{name}.json", out["case_id"])


if __name__ == "__main__":
    main()