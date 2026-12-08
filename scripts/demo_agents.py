"""Demo: FAA, BNCA and MFAA on ONE SYNTHETIC case (never dataset evidence).

Default: scripted FakeLLM replies (no network, no credits). The printed agent
outputs are then canned test replies, NOT model output.

  python scripts/demo_agents.py                 Phase A, scripted replies
  python scripts/demo_agents.py --phase-b       + Phase B using MOCK verified claims
  python scripts/demo_agents.py --live ...      real OpenRouter calls; refused unless
                                                the environment has ECHO_ALLOW_LIVE=1

Verification here is a MOCK (accepts a claim whose cited IDs the agent received).
Nothing printed by this script is a diagnosis.
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from echo_iov.agents.config import ConfigError, load_budgets  # noqa: E402
from echo_iov.agents.llm_client import (  # noqa: E402
    FakeLLM, MissingAPIKeyError, make_openrouter_client,
)
from echo_iov.agents.synthetic import CASE_ID, synthetic_agent_case  # noqa: E402
from echo_iov.agents.workflow import AGENT_ORDER, AgentLayer, prepare_case  # noqa: E402

MOCK_SOURCE = "MOCK-demo-verification (not the real verifier)"


def _e(suffix):
    return f"{CASE_ID}:{suffix}"


def _claim(agent, n, **kw):
    base = {"claim_id": f"{CASE_ID}:{agent}:{n}", "case_id": CASE_ID, "agent": agent,
            "basis": "inferred", "strength": "moderate", "unevaluable_rules": []}
    return {**base, **kw}


def scripted_replies(phase_b: bool) -> list:
    """Canned replies in the exact order the layer asks: FAA, BNCA, MFAA (x2)."""
    faa = _claim("FAA", 1, claim_type="observation", hypothesis="none", cause="none",
                 basis="observed", rule_id="R-F2", strength=None, rule_outcome="consistent",
                 evidence_ids=[_e("DERIVED.wd_loss_ratio"), _e("DERIVED.e2e_loss_ratio"),
                               _e("DERIVED.recon_gap")],
                 statement="Local and end-to-end loss figures are close to each other.")
    bnca = _claim("BNCA", 1, claim_type="benign_explanation", hypothesis="benign",
                  cause="link_degradation", rule_id="R-B1",
                  evidence_ids=[_e("DERIVED.rssi_down_mean")],
                  statement="Reported downstream RSSI is weak, a possible cause of the loss.")
    mfaa_req = {"tool": "get_evidence_group", "args": {"group": "LINK", "detail": "summary"},
                "reason": "A weak link would be a benign explanation; check it first."}
    mfaa = _claim("MFAA", 1, claim_type="evidence_gap", hypothesis="none", cause="none",
                  basis="observed", rule_id="R-M2", strength=None,
                  evidence_ids=[_e("DERIVED.rssi_down_mean")],
                  statement="Link evidence is available; queue and mobility were not checked.")
    turn = lambda agent, claims, reqs=(): json.dumps(  # noqa: E731
        {"agent": agent, "case_id": CASE_ID, "evidence_requests": list(reqs),
         "claims": claims})
    replies = [turn("FAA", [faa]), turn("BNCA", [bnca]),
               turn("MFAA", [], [mfaa_req]), turn("MFAA", [mfaa])]
    if phase_b:
        no_action = lambda a: json.dumps({"agent": a, "case_id": CASE_ID,  # noqa: E731
                                          "action": "no_action", "challenge": None})
        replies += [no_action("FAA"), json.dumps({
            "agent": "MFAA", "case_id": CASE_ID, "action": "challenge",
            "challenge": {"challenge_id": f"{CASE_ID}:MFAA:ch1",
                          "target_claim_id": bnca["claim_id"],
                          "dispute_type": "source_reliability", "disputed_rule": "R-B1",
                          "evidence_ids": [_e("DERIVED.rssi_down_mean")],
                          "rationale": "The link evidence is reported by the node itself."}})]
    return replies


def mock_verified_results(layer: AgentLayer) -> list:
    """MOCK section 10.1 results: 'accepted' if every cited ID was received by the
    claiming agent, else 'rejected'. Stands in for the real verifier only."""
    vis = layer.visible_ids()
    out = []
    for c in layer.claims:
        ok = set(c["evidence_ids"]) <= vis[c["agent"]]
        out.append({"target_id": c["claim_id"], "target_type": "claim",
                    "status": "accepted" if ok else "rejected",
                    "reasons": ["MOCK verification for demo only"],
                    "validated_evidence_ids": c["evidence_ids"] if ok else [],
                    "effective_strength": c["strength"] if ok else None})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--phase-b", action="store_true", help="run Phase B with MOCK verification")
    ap.add_argument("--live", action="store_true", help="use OpenRouter (needs ECHO_ALLOW_LIVE=1)")
    ap.add_argument("--agents", default=",".join(AGENT_ORDER),
                    help="comma-separated subset for Phase A, e.g. FAA")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, help="also save the JSON summary to this file")
    args = ap.parse_args()
    agents = tuple(a.strip() for a in args.agents.split(",") if a.strip())

    budgets = load_budgets()
    if args.live:
        if os.getenv("ECHO_ALLOW_LIVE") != "1":
            sys.exit("Refusing live calls: set ECHO_ALLOW_LIVE=1 to confirm credit use.")
        try:
            llm = make_openrouter_client()       # reads the key; sends nothing
        except (MissingAPIKeyError, ConfigError) as e:
            sys.exit(f"Live demo not started: {e}")
        print(f"Live run: at most {budgets.max_llm_calls_per_case} total LLM requests including retries; "
              f"at most {budgets.max_retries_per_call} retry per call within that total (config/budgets.yaml).",
              file=sys.stderr)
        mode = "LIVE OpenRouter model output"
    else:
        llm = FakeLLM(scripted_replies(args.phase_b))
        mode = "SCRIPTED FakeLLM replies (not model output)"

    layer = AgentLayer(prepare_case(synthetic_agent_case()), llm=llm, budgets=budgets,
                       seed=args.seed)
    layer.run_phase_a(agents=agents)
    if args.phase_b:
        layer.run_phase_b(mock_verified_results(layer), verified_by=MOCK_SOURCE)

    summary = layer.summary()
    summary["demo"] = {"case": "SYNTHETIC (agents/synthetic.py), not dataset evidence",
                       "replies": mode,
                       "verification": MOCK_SOURCE if args.phase_b else "none (Phase A only)",
                       "diagnosis": "none: the agent layer never produces one"}
    text = json.dumps(summary, indent=2, default=str)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
