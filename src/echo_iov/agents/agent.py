"""One Agent class for FAA, BNCA and MFAA (role data comes from roles.py).

Permissions are enforced here in Python, not only in the prompt:
  * input  - the agent starts with views.view_for(agent); more evidence only
             arrives through ToolBackend.call (allowlist, per-agent groups,
             budget, logging all live in evidence/tools.py);
  * output - every parsed reply passes _guard_*: claim types, causes and rule
             IDs must belong to the role, and every cited evidence_id must be
             one this agent actually received.
A violating reply is retried once with the reason; then the turn fails with
schema_violation. Agents never evaluate rules or decide a diagnosis.
"""

import json
import time
from dataclasses import dataclass, field
from typing import Optional

from pydantic import ValidationError

from echo_iov.agents import prompts
from echo_iov.agents.config import Budgets
from echo_iov.agents.contracts import PhaseAOutput, PhaseBOutput
from echo_iov.agents.llm_client import LLMClient
from echo_iov.agents.roles import ROLES, Role
from echo_iov.agents.policy import resolve_thresholds
from echo_iov.data.leakage_guard import LeakageError

ALL_RULE_IDS = frozenset(r for role in ROLES.values() for r in role.rule_ids)
VERIFIED_STATUSES = ("accepted", "accepted_downgraded")


class BudgetExceeded(Exception):
    pass


@dataclass
class CaseLedger:
    """Per-case counters and trace events, shared by all agents of one case."""
    max_llm_calls: int
    started: float = field(default_factory=time.perf_counter)
    llm_calls: int = 0
    retries: int = 0
    tool_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    events: list = field(default_factory=list)

    def now(self) -> float:
        return round(time.perf_counter() - self.started, 3)

    def take_call(self, is_retry: bool) -> None:
        if self.llm_calls >= self.max_llm_calls:
            raise BudgetExceeded(f"max {self.max_llm_calls} total LLM requests per case, including retries")
        self.llm_calls += 1
        if is_retry:
            self.retries += 1

    def counts(self) -> dict:
        return {"llm_calls": self.llm_calls, "tool_calls": self.tool_calls,
                "initial_llm_calls": self.llm_calls - self.retries,
                "retries": self.retries,
                "challenges": sum(1 for e in self.events if e["type"] == "challenge")}


@dataclass
class TurnResult:
    agent: str
    phase: str
    output: Optional[object] = None      # PhaseAOutput | PhaseBOutput
    error: Optional[dict] = None          # {"code": ErrorCode, "message": str}
    warnings: list = field(default_factory=list)   # non-blocking guard notes

    @property
    def ok(self) -> bool:
        return self.error is None


class Agent:
    def __init__(self, role: Role, *, llm: LLMClient, backend, budgets: Budgets,
                 ledger: CaseLedger, case_id: str, window_duration_s, seed: Optional[int],
                 thresholds=None):
        self.role = role
        self.agent = role.agent
        self.llm, self.backend, self.budgets, self.ledger = llm, backend, budgets, ledger
        self.case_id, self.window_duration_s, self.seed = case_id, window_duration_s, seed
        self.thresholds = resolve_thresholds(thresholds)
        self._evidence = list(backend.default_view(self.agent))   # records received
        self.visible_ids = {r.evidence_id for r in self._evidence}
        self.shared_claim_ids = set()
        self.shared_reference_ids = set()

    # ------------------------------------------------------------ Phase A
    def run_phase_a(self) -> TurnResult:
        manifest = self._tool("list_evidence", {}, "read manifest", count=False)["manifest"]
        try:
            msgs = prompts.phase_a_messages(
                self.role, case_id=self.case_id, window_duration_s=self.window_duration_s,
                manifest=manifest, evidence=self._evidence,
                max_tool_calls=self.budgets.max_tool_calls_per_agent,
                thresholds=self.thresholds)
        except LeakageError as e:
            return TurnResult(self.agent, "A", error={"code": "schema_violation",
                                                      "message": f"leakage: {e}"})
        first = self._ask(msgs, PhaseAOutput, "A", lambda o: self._guard_a(o, final=False))
        if not first.ok or not first.output.evidence_requests:
            return self._with_warnings(first)

        # Run each request through the backend (denials are logged, not retried).
        results = []
        for req in first.output.evidence_requests:
            resp = self._tool(req.tool, dict(req.args), req.reason, count=True)
            if resp["status"] == "ok":
                self._evidence.extend(resp["evidence"])
                self.visible_ids.update(r.evidence_id for r in resp["evidence"])
            results.append({"request": req.model_dump(), "status": resp["status"],
                            "error": resp["error"], "evidence": resp["evidence"]})
        try:
            follow_up = msgs + [{"role": "assistant", "content": first.output.model_dump_json()},
                                prompts.revise_message(results)]
        except LeakageError as e:
            return TurnResult(self.agent, "A", error={"code": "schema_violation",
                                                      "message": f"leakage: {e}"})
        # Call-1 claims are discarded; only the revised claims stand.
        return self._with_warnings(
            self._ask(follow_up, PhaseAOutput, "A", lambda o: self._guard_a(o, final=True)))

    def _with_warnings(self, res: TurnResult) -> TurnResult:
        if res.ok:
            res.warnings = self._warnings_a(res.output)
            for w in res.warnings:
                self.ledger.events.append({"t": self.ledger.now(), "type": "guard_warning",
                                           "agent": self.agent, "phase": "A", "message": w})
        return res

    def _guard_a(self, out: PhaseAOutput, *, final: bool) -> list:
        v = self._guard_identity(out)
        if final and out.evidence_requests:
            v.append("evidence_requests must be [] in the revised reply")
        if out.evidence_requests and not final:
            return v  # claims of a requesting turn are discarded, so not checked
        seen = set()
        for c in out.claims:
            if c.claim_id in seen:
                v.append(f"duplicate claim_id {c.claim_id}")
            seen.add(c.claim_id)
            if c.claim_type not in self.role.claim_types:
                v.append(f"{c.claim_id}: claim_type {c.claim_type} not allowed for {self.agent}")
            if c.cause not in self.role.causes:
                v.append(f"{c.claim_id}: cause {c.cause} not allowed for {self.agent}")
            if c.rule_id not in self.role.rule_ids:
                v.append(f"{c.claim_id}: rule {c.rule_id} not in {self.agent}'s rules")
            info = next((r for r in self.role.rules if r.rule_id == c.rule_id), None)
            if info and c.claim_type != "evidence_gap":
                expected = ("observation" if info.supports == "none" else
                            "benign_explanation" if self.agent == "BNCA" else "malicious_pattern")
                if c.claim_type != expected:
                    v.append(f"{c.claim_id}: {c.rule_id} requires claim_type {expected}")
            for eid in c.evidence_ids:
                if eid not in self.visible_ids:
                    v.append(f"{c.claim_id}: evidence {eid} was not given to {self.agent}")
            for u in c.unevaluable_rules:
                if u.rule_id not in self.role.rule_ids:
                    v.append(f"{c.claim_id}: unevaluable rule {u.rule_id} not in role")
                # missing_inputs are evidence IDs (TEAM_INTERFACES s8/s9.2). Missing items
                # still have registry records, so a genuinely missing input the agent
                # was shown has an ID it can cite. Invented and hidden IDs get the SAME
                # message, so a rejection never reveals whether a hidden ID exists.
                for eid in u.missing_inputs:
                    if eid not in self.visible_ids:
                        v.append(f"{c.claim_id}: missing input {eid} is not an evidence_id "
                                 f"given to {self.agent}; use [] if you cannot name one")
        return v

    def _warnings_a(self, out: PhaseAOutput) -> list:
        """Non-blocking notes. A missing_inputs entry whose record the agent holds
        with availability 'present' is suspicious, but not always wrong: the rule
        catalog also reports present-but-invalid inputs (invalid_input) there."""
        records = {r.evidence_id: r for r in self._evidence}
        return [f"{c.claim_id}: {u.rule_id} lists {eid} as missing, but it was given to "
                f"{self.agent} with availability 'present'"
                for c in out.claims for u in c.unevaluable_rules for eid in u.missing_inputs
                if eid in records and records[eid].availability == "present"]

    # ------------------------------------------------------------ Phase B
    def run_phase_b(self, others_verified: list) -> TurnResult:
        """others_verified: verified claims of the OTHER agents (workflow filters)."""
        for c in others_verified:
            if c["agent"] == self.agent or c["status"] not in VERIFIED_STATUSES:
                raise ValueError("Phase B may only show other agents' verified claims")
        targets = {c["claim_id"] for c in others_verified}
        # References in another claim do not deliver the underlying evidence values.
        cited = {e for c in others_verified for e in c["evidence_ids"]}
        allowed_ids = frozenset(self.visible_ids)
        try:
            msgs = prompts.phase_b_messages(self.role, case_id=self.case_id,
                                            evidence=self._evidence,
                                            others_verified=others_verified,
                                            thresholds=self.thresholds)
        except LeakageError as e:
            return TurnResult(self.agent, "B", error={"code": "schema_violation",
                                                      "message": f"leakage: {e}"})

        self.shared_claim_ids.update(targets)
        self.shared_reference_ids.update(cited)

        def guard(out: PhaseBOutput) -> list:
            v = self._guard_identity(out)
            ch = out.challenge
            if ch is not None:
                if ch.target_claim_id not in targets:
                    v.append(f"target {ch.target_claim_id} is not a shown verified claim")
                if ch.disputed_rule not in ALL_RULE_IDS:
                    v.append(f"unknown rule {ch.disputed_rule}")
                if not ch.evidence_ids:
                    v.append("a challenge requires delivered evidence; otherwise choose no_action")
                for eid in ch.evidence_ids:
                    if eid not in allowed_ids:
                        v.append(f"evidence {eid} was not given to {self.agent}")
            return v

        res = self._ask(msgs, PhaseBOutput, "B", guard)
        if res.ok:
            if res.output.action == "challenge":
                self.ledger.events.append({
                    "t": self.ledger.now(), "type": "challenge", "agent": self.agent,
                    "challenge_id": res.output.challenge.challenge_id,
                    "target_claim_id": res.output.challenge.target_claim_id,
                    "outcome": None})  # filled in by the challenge resolver
        return res

    # ------------------------------------------------------------ helpers
    def _guard_identity(self, out) -> list:
        v = []
        if out.agent != self.agent:
            v.append(f"agent must be {self.agent}")
        if out.case_id != self.case_id:
            v.append(f"case_id must be {self.case_id}")
        return v

    def _tool(self, tool: str, args: dict, reason: str, *, count: bool) -> dict:
        resp = self.backend.call(self.agent, tool, args, reason=reason)
        if count:
            self.ledger.tool_calls += 1
        self.ledger.events.append({
            "t": self.ledger.now(), "type": "tool_call", "agent": self.agent, "tool": tool,
            "args": dict(args), "reason": reason, "status": resp["status"],
            "error_code": (resp["error"] or {}).get("code")})
        return resp

    def _ask(self, messages: list, model_cls, phase: str, guard) -> TurnResult:
        schema = model_cls.model_json_schema()
        msgs = list(messages)
        error = None
        for attempt in range(1, 2 + self.budgets.max_retries_per_call):
            try:
                self.ledger.take_call(is_retry=attempt > 1)
            except BudgetExceeded as e:
                return TurnResult(self.agent, phase,
                                  error={"code": "budget_exceeded", "message": str(e)})
            resp = self.llm.complete(msgs, schema=schema, schema_name=model_cls.__name__,
                                     seed=self.seed)
            self.ledger.prompt_tokens += resp.prompt_tokens or 0
            self.ledger.completion_tokens += resp.completion_tokens or 0
            status, problem, parsed = resp.status, resp.error_message, None
            if status == "ok":
                try:
                    parsed = model_cls.model_validate(json.loads(resp.text))
                    violations = guard(parsed)
                    if violations:
                        status, problem = "schema_violation", "; ".join(violations)
                except json.JSONDecodeError as e:
                    status, problem = "invalid_json", f"not valid JSON: {e.msg}"
                except ValidationError as e:
                    status, problem = "schema_violation", _short(e)
            self.ledger.events.append({
                "t": self.ledger.now(), "type": "llm_call", "agent": self.agent,
                "phase": phase, "attempt": attempt, "duration_s": round(resp.duration_s, 3),
                "prompt_tokens": resp.prompt_tokens,
                "completion_tokens": resp.completion_tokens,
                "reasoning_tokens": resp.reasoning_tokens, "status": status})
            if status == "ok":
                return TurnResult(self.agent, phase, output=parsed)
            error = {"code": status, "message": (problem or "")[:500]}
            if resp.text and status in ("invalid_json", "schema_violation"):
                msgs = msgs + [
                    {"role": "assistant", "content": resp.text},
                    {"role": "user", "content": "Your reply was rejected: " + error["message"]
                     + ". Reply again with ONE corrected JSON object."}]
        return TurnResult(self.agent, phase, error=error)


def _short(e: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:5])
