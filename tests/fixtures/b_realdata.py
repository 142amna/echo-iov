"""Batch 2 helpers: real validation records and a prompt-reading scripted agent.

REAL DATA: records come from medium_validation_sft.jsonl through A's parse_record.
SCRIPTED MODEL: PromptOracle stands in for the LLM. It reads ONLY the messages the
agent layer sent (system role line, Phase A payload, tool-result follow-up, Phase B
payload). It may cite only evidence IDs found in those messages. The deterministic
catalog acts as a perfect calculator for rule outcomes; a rule is claimed only when
all of its proof evidence was delivered in the prompt. Labels and scoring records
are never used to build replies (they are used only by leakage assertions).
"""
import json
import re
from pathlib import Path

from echo_iov.agents.config import ROOT, load_budgets
from echo_iov.agents.roles import ROLES
from echo_iov.claim_verification import CAUSES, OBS
from echo_iov.data.loader import parse_record
from echo_iov.rules.catalog import Invocation
from echo_iov.rules.config import load_thresholds
from echo_iov.rules.context import DecisionContext

DATA = ROOT / "data" / "raw" / "Monitoring-Dataset" / "medium_validation_sft.jsonl"
RESULTS = ROOT / "scratch" / "results"
THRESHOLDS = load_thresholds(ROOT / "config" / "thresholds.yaml") if (ROOT / "config" / "thresholds.yaml").exists() else None
BUDGETS = load_budgets()
STRENGTH = {"weak": 0, "moderate": 1, "strong": 2}
CASE_DATA = "Case data (JSON):\n"
TOOL_RESULTS = "Full results (JSON):\n"


def raw_lines(n=None):
    out = []
    with DATA.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(line)
                if n is not None and len(out) == n:
                    break
    return out


def real_cases(n=None):
    """[(safe_case, scoring_record)] in file order. scoring is for leakage checks only."""
    return [parse_record(line, DATA.name) for line in raw_lines(n)]


def hidden_values(scoring):
    """Scoring-side values that must never reach an agent, as they would appear in JSON."""
    keys = ("sample_id", "session_id", "monitored_node", "true_behavior", "generation_case")
    return {k: json.dumps(scoring[k]) for k in keys if isinstance(scoring.get(k), str) and scoring[k]}


def owner(rid):
    return "FAA" if rid.startswith("R-F") else "BNCA" if rid.startswith("R-B") else "MFAA"


def write_result(name, data):
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / name).write_text(json.dumps(data, indent=1, sort_keys=True, default=str), encoding="utf-8")


# ------------------------------------------------------------ prompt parsing
def agent_of(messages):
    m = re.match(r"You are (FAA|BNCA|MFAA),", messages[0]["content"])
    assert m, "system message does not name the agent"
    return m.group(1)


def payload_of(messages):
    return json.loads(messages[1]["content"].split(CASE_DATA, 1)[1])


def delivered_in_prompt(messages):
    """evidence_id -> prompt record, from the Phase A/B payload and any tool results."""
    seen = {e["evidence_id"]: e for e in payload_of(messages)["your_evidence"]}
    for m in messages[2:]:
        if m["role"] == "user" and TOOL_RESULTS in m["content"]:
            for t in json.loads(m["content"].split(TOOL_RESULTS, 1)[1]):
                for e in t["evidence"]:
                    seen[e["evidence_id"]] = e
    return seen


def is_phase_b(messages):
    return "verified_claims_of_other_agents" in payload_of(messages)


def has_tool_results(messages):
    return any(m["role"] == "user" and TOOL_RESULTS in m["content"] for m in messages[2:])


# ------------------------------------------------------------ scripted agent
class PromptOracle:
    """Callable FakeLLM reply. Records what it saw and what it claimed."""

    def __init__(self, case_evidence, thresholds, *, mfaa_requests=("LINK", "QUEUE"),
                 challenge=True, strength="strong"):
        self.case = case_evidence
        self.cid = case_evidence["case_id"]
        self.inv = Invocation(DecisionContext(case_evidence, {}, thresholds))
        self.mfaa_requests = mfaa_requests
        self.challenge = challenge
        self.strength = strength
        self.log = []          # one entry per reply
        self.skipped = []      # (agent, rule, reason) not expressible from the prompt

    def __call__(self, messages):
        agent = agent_of(messages)
        seen = delivered_in_prompt(messages)
        if is_phase_b(messages):
            reply = self._phase_b(agent, messages, seen)
        elif agent == "MFAA" and self.mfaa_requests and not has_tool_results(messages):
            reply = dict(agent=agent, case_id=self.cid, claims=[], evidence_requests=[
                dict(tool="get_evidence_group", args=dict(group=g, detail="summary"),
                     reason="Check a benign dependency.") for g in self.mfaa_requests])
        else:
            reply = dict(agent=agent, case_id=self.cid, evidence_requests=[],
                         claims=self._claims(agent, messages, seen))
        self.log.append(dict(agent=agent, phase="B" if is_phase_b(messages) else "A",
                             seen=sorted(seen), reply=reply))
        return json.dumps(reply)

    def _claims(self, agent, messages, seen):
        rules = [r["rule_id"] for r in payload_of(messages)["your_rules"]]
        claims = []
        for rid in rules:
            r = self.inv.rule(rid)
            gap = r["status"] == "not_evaluable" and bool(r["blockers"])
            if r["status"] == "not_evaluable" and not gap:
                continue
            if not gap and r["status"] != "holds" and rid not in OBS:
                continue
            proof = list(r["required_evidence"])
            if not gap and not set(proof) <= seen.keys():
                self.skipped.append((agent, rid, "proof_not_delivered"))
                continue
            obs = rid in OBS
            nondiag = gap or obs
            missing = sorted(set(r["blockers"]) & seen.keys())
            if gap and set(missing) != set(r["blockers"]):
                self.skipped.append((agent, rid, "gap_blockers_not_nameable"))
            claims.append(dict(
                claim_id=f"{self.cid}:{agent}:{len(claims) + 1}", case_id=self.cid, agent=agent,
                rule_id=rid,
                claim_type="evidence_gap" if gap else "observation" if obs else
                           "benign_explanation" if agent == "BNCA" else "malicious_pattern",
                hypothesis="none" if nondiag else "benign" if agent == "BNCA" else "malicious_consistent",
                cause="none" if nondiag else CAUSES[rid],
                basis="observed" if nondiag else "inferred",
                strength=None if nondiag else self.strength,
                rule_outcome=r["outcome"] if obs and not gap else None,
                rule_variant=None if nondiag else r["variant"],
                evidence_ids=[] if gap else proof,
                statement=f"Scripted oracle claim for {rid}.",
                unevaluable_rules=[dict(rule_id=rid, missing_inputs=missing)] if r["blockers"] else []))
        return claims

    def _phase_b(self, agent, messages, seen):
        none = dict(agent=agent, case_id=self.cid, action="no_action", challenge=None)
        if not self.challenge:
            return none
        for target in payload_of(messages)["verified_claims_of_other_agents"]:
            cited = [e for e in target["evidence_ids"] if e in seen]
            if cited:
                return dict(agent=agent, case_id=self.cid, action="challenge", challenge=dict(
                    challenge_id=f"{self.cid}:{agent}:ch1", target_claim_id=target["claim_id"],
                    dispute_type="source_reliability", disputed_rule=target["rule_id"],
                    evidence_ids=cited, rationale="Scripted reliability objection."))
        return none


def oracle_replies(oracle, n=12):
    return [oracle] * n
