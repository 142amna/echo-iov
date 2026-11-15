"""The demo script runs offline by default and refuses live calls without opt-in."""

import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "demo_agents.py"


def _run(*args, env_extra=None):
    env = {k: v for k, v in os.environ.items() if k != "ECHO_ALLOW_LIVE"}
    env.update(env_extra or {})
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True,
                          text=True, env=env, timeout=60)


def test_scripted_demo_labels_everything():
    p = _run("--phase-b")
    assert p.returncode == 0, p.stderr
    s = json.loads(p.stdout)
    assert "SCRIPTED" in s["demo"]["replies"] and "SYNTHETIC" in s["demo"]["case"]
    assert s["verified_by"].startswith("MOCK")
    assert set(s["agents"]) == {"FAA", "BNCA", "MFAA"}
    assert all(o["phase_a"]["status"] == "ok" for o in s["agents"].values())
    assert "diagnosis" not in json.dumps(s["claims"])


def test_live_refused_without_opt_in():
    p = _run("--live")
    assert p.returncode != 0 and "ECHO_ALLOW_LIVE" in p.stderr


def test_live_without_key_gives_instructions_not_traceback():
    # A placeholder key in the environment wins over any local .env (dotenv does
    # not override), so this can never reach the network.
    p = _run("--live", env_extra={"ECHO_ALLOW_LIVE": "1",
                                  "OPENROUTER_API_KEY": "your-placeholder"})
    assert p.returncode != 0
    assert "Live demo not started" in p.stderr and ".env.example" in p.stderr
    assert "Traceback" not in p.stderr
