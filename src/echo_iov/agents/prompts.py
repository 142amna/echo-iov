"""Render chat messages for one agent turn.

Every message list is built only from:
  - the role config (roles.py) and prompt templates (prompts/*.md),
  - evidence records the caller passes in, which must come from
    views.view_for / ToolBackend (agent.py enforces this),
  - verified claims of other agents (Phase B).
Every rendered message list passes check_no_leakage before it is returned.
"""

import json
from string import Template

from echo_iov.agents.config import ROOT
from echo_iov.agents.roles import REPORTED_NOTE, Role
from echo_iov.agents.policy import public_rule_policy
from echo_iov.data.leakage_guard import check_no_leakage

PROMPTS_DIR = ROOT / "prompts"

# EvidenceRecord fields shown to the model (lineage/family are for the verifier).
SHOWN_FIELDS = ("evidence_id", "group", "field", "provenance", "value", "unit",
                "availability", "missing_reason")


def _template(name: str) -> Template:
    return Template((PROMPTS_DIR / name).read_text(encoding="utf-8"))


def evidence_for_prompt(records) -> list:
    """EvidenceRecord objects (or their dicts) -> compact dicts for the prompt."""
    out = []
    for r in records:
        d = r.to_dict() if hasattr(r, "to_dict") else dict(r)
        out.append({k: d[k] for k in SHOWN_FIELDS})
    return out


def system_message(role: Role) -> dict:
    text = _template("common.md").substitute(
        agent=role.agent,
        question=role.question,
        reported_note=REPORTED_NOTE,
        must_not="\n".join(f"- {m}" for m in role.must_not),
        role_guidance=_template(f"{role.agent.lower()}.md").template.strip(),
    )
    return {"role": "system", "content": text}


def _rules_payload(role: Role) -> list:
    return [{"rule_id": r.rule_id, "supports": r.supports,
             "strength_cap": r.strength_cap, "description": r.description}
            for r in role.rules]


def phase_a_messages(role: Role, *, case_id: str, window_duration_s, manifest: dict,
                     evidence, max_tool_calls: int, thresholds=None) -> list:
    if role.requestable and max_tool_calls > 0:
        request_help = (
            f'At most {max_tool_calls} requests, each {{"tool": "get_evidence_group", '
            f'"args": {{"group": G, "detail": D}}, "reason": "..."}} using only a group '
            f'and detail from "requestable". If you request evidence, the claims in this '
            f'reply are discarded and you will be asked again with the new evidence.')
    else:
        request_help = "You have no requestable evidence groups, so use []."
    instructions = _template("phase_a.md").substitute(
        case_id=case_id, agent=role.agent, request_help=request_help)
    payload = {
        "case_id": case_id,
        "window_duration_s": window_duration_s,
        "manifest": manifest,
        "your_rules": _rules_payload(role),
        "rule_policy": public_rule_policy(thresholds),
        "allowed_claim_types": sorted(role.claim_types),
        "allowed_causes": sorted(role.causes),
        "requestable": role.requestable if max_tool_calls > 0 else {},
        "your_evidence": evidence_for_prompt(evidence),
    }
    msgs = [system_message(role),
            {"role": "user", "content": instructions + "\n\nCase data (JSON):\n"
             + json.dumps(payload, indent=1, default=str)}]
    check_no_leakage(msgs)
    return msgs


def _prerequisites_payload(role: Role) -> list:
    """Other roles' rule definitions that this role's rules depend on (MFAA only).

    Without them, live MFAA almost never selected R-M1/R-M2 even when they held
    and their evidence was delivered (c_4a0cb2e1be investigation).
    """
    from echo_iov.agents.roles import ROLES
    from echo_iov.rules.catalog import DEPS
    needed = {d for r in role.rules for d in DEPS.get(r.rule_id, [])} - role.rule_ids
    return [{"rule_id": r.rule_id, "description": r.description}
            for other in ROLES.values() if other.agent != role.agent
            for r in other.rules if r.rule_id in needed]


def revise_message(tool_results: list, role: Role = None) -> dict:
    """Follow-up user message carrying the tool results of a Phase A request.

    tool_results: [{"request": {...}, "status": ..., "error": ..., "evidence": [records]}]
    """
    prerequisites = _prerequisites_payload(role) if role is not None else []
    prerequisite_text = ("prerequisite_rules (definitions of rules your rules depend on):\n"
                         + json.dumps(prerequisites, indent=1) + "\n\n") if prerequisites else ""
    shown = [{"request": t["request"], "status": t["status"], "error": t["error"],
              "evidence": evidence_for_prompt(t["evidence"])} for t in tool_results]
    granted = [r for t in tool_results if t["status"] == "ok" for r in evidence_for_prompt(t["evidence"])]
    available = [r["evidence_id"] for r in granted if r["availability"] == "present"]
    recorded_missing = [r["evidence_id"] for r in granted if r["availability"] == "missing"]
    not_granted = [t["request"]["args"] or {"tool": t["request"]["tool"]}
                   for t in tool_results if t["status"] != "ok"]
    status_lines = [
        "Evidence you NOW HAVE (received and recorded present; validate operands): "
        + (", ".join(available) or "none"),
        "Received but recorded as MISSING in this case (availability \"missing\"): "
        + (", ".join(recorded_missing) or "none"),
        "Requests NOT granted (that evidence stays unavailable to you): "
        + (json.dumps(not_granted) if not_granted else "none"),
    ]
    msg = {"role": "user", "content": (
        "Your evidence requests were processed.\n" + "\n".join(status_lines) + "\n\n"
        "Distinguish received evidence, recorded missing values and present-but-invalid operands. "
        "Receiving an ID does not make its value valid. Now give your "
        "FINAL Phase A reply: evidence_requests must be [] and claims may cite the "
        "evidence_ids you now have.\n\n" + prerequisite_text + "Full results (JSON):\n"
        + json.dumps(shown, indent=1, default=str))}
    check_no_leakage(msg)
    return msg


def phase_b_messages(role: Role, *, case_id: str, evidence, others_verified: list,
                     thresholds=None) -> list:
    instructions = _template("phase_b.md").substitute(case_id=case_id, agent=role.agent)
    payload = {
        "case_id": case_id,
        "your_rules": _rules_payload(role),
        "rule_policy": public_rule_policy(thresholds),
        "your_evidence": evidence_for_prompt(evidence),
        "verified_claims_of_other_agents": others_verified,
    }
    msgs = [system_message(role),
            {"role": "user", "content": instructions + "\n\nCase data (JSON):\n"
             + json.dumps(payload, indent=1, default=str)}]
    check_no_leakage(msgs)
    return msgs
