"""TEAM_INTERFACES section 14 (4): agent-side code must not touch labels or scoring."""

import ast
from pathlib import Path

AGENTS_DIR = Path(__file__).resolve().parents[1] / "src" / "echo_iov" / "agents"
FORBIDDEN_MODULES = {"echo_iov.data.labels", "echo_iov.data.loader"}
FORBIDDEN_TEXT = ("scoring_", "data/raw", "data\\raw", "data/processed", ".jsonl")


def test_agents_do_not_import_labels_or_loader():
    for path in AGENTS_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            assert not FORBIDDEN_MODULES & set(names), f"{path.name} imports {names}"


def test_agents_reference_no_dataset_or_scoring_paths():
    for path in AGENTS_DIR.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for bad in FORBIDDEN_TEXT:
            assert bad not in text, f"{path.name} mentions {bad}"
