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
import re
import time
from dataclasses import dataclass, field
from typing import Optional, get_args

from pydantic import ValidationError

from echo_iov.agents import prompts
from echo_iov.agents.config import Budgets
from echo_iov.agents.contracts import (DIAGNOSTIC_VARIANTS, OBSERVATION_OUTCOMES, Cause, ClaimType,
                                       DisputeType, Hypothesis, PhaseAOutput, PhaseBOutput, Strength)
from echo_iov.agents.llm_client import LLMClient, LLMResponse
from echo_iov.agents.roles import ROLES, Role
from echo_iov.agents.policy import resolve_thresholds
from echo_iov.data.leakage_guard import LeakageError, check_no_leakage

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
                                prompts.revise_message(results, self.role)]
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
            started = time.perf_counter()
            try:
                resp = self.llm.complete(msgs, schema=schema, schema_name=model_cls.__name__,
                                         seed=self.seed)
            except Exception as e:  # a client failure is a model failure, never a verifier one
                resp = LLMResponse("model_unavailable", duration_s=time.perf_counter() - started,
                                   error_message=f"client raised {type(e).__name__}")
            self.ledger.prompt_tokens += resp.prompt_tokens or 0
            self.ledger.completion_tokens += resp.completion_tokens or 0
            status, problem, parsed, diagnostics = resp.status, resp.error_message, None, []
            if status == "ok":
                raw = None
                try:
                    raw = json.loads(resp.text)
                    parsed = model_cls.model_validate(raw)
                    violations = guard(parsed)
                    if violations:
                        status, problem = "schema_violation", "; ".join(violations)
                        diagnostics = _guard_diagnostics(violations, parsed, self.visible_ids)
                except json.JSONDecodeError as e:
                    status, problem = "invalid_json", f"not valid JSON: {e.msg}"
                except ValidationError as e:
                    diagnostics = _validation_diagnostics(e, raw, self.visible_ids)
                    status, problem = "schema_violation", _short(e, diagnostics)
            event = {
                "t": self.ledger.now(), "type": "llm_call", "agent": self.agent,
                "phase": phase, "attempt": attempt, "duration_s": round(resp.duration_s, 3),
                "prompt_tokens": resp.prompt_tokens,
                "completion_tokens": resp.completion_tokens,
                "reasoning_tokens": resp.reasoning_tokens, "status": status}
            if status != "ok":  # successful calls keep their existing event shape
                event["error"] = _safe_text(problem or "", 500)
                event["diagnostics"] = diagnostics
            self.ledger.events.append(event)
            if status == "ok":
                return TurnResult(self.agent, phase, output=parsed)
            error = {"code": status, "message": (problem or "")[:500]}
            if resp.text and status in ("invalid_json", "schema_violation"):
                msgs = msgs + [
                    {"role": "assistant", "content": resp.text},
                    {"role": "user", "content": "Your reply was rejected: " + error["message"]
                     + ". Reply again with ONE corrected JSON object."}]
        return TurnResult(self.agent, phase, error=error)


# --------------------------------------------- structured rejection diagnostics
# Recorded for rejected attempts only. Allowlisted, bounded fields; no free text
# (statement, rationale, reason), no raw reply, no provider exception message.
# Values that fail validation are replaced by a marker, never echoed.
MAX_DIAGNOSTICS, MAX_IDS, MAX_TEXT = 10, 12, 240
UNRECOGNIZED, REDACTED = "<unrecognized>", "<redacted>"
_ENUMS = {
    "claim_type": frozenset(get_args(ClaimType)), "hypothesis": frozenset(get_args(Hypothesis)),
    "cause": frozenset(get_args(Cause)), "strength": frozenset(get_args(Strength)),
    "rule_outcome": frozenset().union(*OBSERVATION_OUTCOMES.values()),
    "rule_variant": frozenset().union(*DIAGNOSTIC_VARIANTS.values()) | {"standard"},
    "dispute_type": frozenset(get_args(DisputeType)),
}
_EVIDENCE_ID = re.compile(r"[A-Za-z0-9_]{1,24}:[A-Z_]{1,16}\.[a-z0-9_]{1,48}")
_CLAIM_ID = re.compile(r"[A-Za-z0-9_]{1,24}:(?:FAA|BNCA|MFAA|SINGLE):(?:ch)?[0-9]{1,4}")
_LOC_PART = re.compile(r"[A-Za-z0-9_]{1,40}")
_GUARD_PREFIX = re.compile(r"(?P<cid>[A-Za-z0-9_]{1,24}:(?:FAA|BNCA|MFAA|SINGLE):[0-9]{1,4}): ")
_SECRET = re.compile(r"sk-[A-Za-z0-9_\-]{6,}|(?i:bearer\s)|(?i:api[_-]?key)|(?i:authorization)")


def _safe_text(s, n=MAX_TEXT):
    """Bounded text that passes the credential and label-leakage checks, else redacted."""
    if not isinstance(s, str):
        return None
    s = s[:n]
    if _SECRET.search(s):
        return REDACTED
    try:
        check_no_leakage(s)
    except LeakageError:
        return REDACTED
    return s


def _enum(name, v):
    return None if v is None else v if isinstance(v, str) and v in _ENUMS[name] else UNRECOGNIZED


def _matches(rx, v):
    return isinstance(v, str) and len(v) <= 96 and rx.fullmatch(v) is not None


def _loc(parts) -> str:
    return ".".join(str(p) if isinstance(p, int) or _LOC_PART.fullmatch(str(p)) else "<key>"
                    for p in parts)[:80]


def _id_fields(values, delivered) -> dict:
    """Well-formed evidence IDs (capped) plus counts of malformed and undelivered ones."""
    if values is None:
        return {"ids": [], "malformed": 0, "undelivered": []}
    if not isinstance(values, list):
        return {"ids": [], "malformed": 1, "undelivered": []}
    good = [v for v in values if _matches(_EVIDENCE_ID, v)]
    return {"ids": good[:MAX_IDS], "malformed": len(values) - len(good),
            "undelivered": [v for v in good if v not in delivered][:MAX_IDS]}


def _claim_context(c: dict, delivered) -> dict:
    out = {"claim_id": None if c.get("claim_id") is None else
           c["claim_id"] if _matches(_CLAIM_ID, c.get("claim_id")) else UNRECOGNIZED,
           "rule_id": None if c.get("rule_id") is None else
           c["rule_id"] if c.get("rule_id") in ALL_RULE_IDS else UNRECOGNIZED}
    for name in ("claim_type", "hypothesis", "cause", "strength", "rule_outcome", "rule_variant"):
        if name in c:
            out[name] = _enum(name, c.get(name))
    ev = _id_fields(c.get("evidence_ids"), delivered)
    out.update(evidence_ids=ev["ids"], malformed_evidence_ids=ev["malformed"],
               undelivered_evidence_ids=ev["undelivered"])
    rules = c.get("unevaluable_rules")
    missing = [m for u in rules if isinstance(u, dict) for m in
               (u.get("missing_inputs") if isinstance(u.get("missing_inputs"), list) else [])] \
        if isinstance(rules, list) else []
    mi = _id_fields(missing, delivered)
    out.update(missing_inputs=mi["ids"], malformed_missing_inputs=mi["malformed"],
               undelivered_missing_inputs=mi["undelivered"])
    return out


def _challenge_context(ch: dict, delivered) -> dict:
    ev = _id_fields(ch.get("evidence_ids"), delivered)
    return {"target_claim_id": ch.get("target_claim_id") if _matches(_CLAIM_ID, ch.get("target_claim_id"))
            else UNRECOGNIZED, "dispute_type": _enum("dispute_type", ch.get("dispute_type")),
            "disputed_rule": ch.get("disputed_rule") if ch.get("disputed_rule") in ALL_RULE_IDS else UNRECOGNIZED,
            "evidence_ids": ev["ids"], "malformed_evidence_ids": ev["malformed"],
            "undelivered_evidence_ids": ev["undelivered"]}


def _scrub(diagnostics: list) -> list:
    """Final whole-list check before anything is persisted or fed back."""
    try:
        check_no_leakage(diagnostics)
        if _SECRET.search(json.dumps(diagnostics)):
            raise LeakageError("credential-like text")
    except (LeakageError, TypeError, ValueError):
        return [{"redacted": True}]
    return diagnostics


def _validation_diagnostics(e: ValidationError, raw, delivered) -> list:
    out = []
    claims = raw.get("claims") if isinstance(raw, dict) else None
    challenge = raw.get("challenge") if isinstance(raw, dict) else None
    for err in e.errors()[:MAX_DIAGNOSTICS]:
        loc = err.get("loc", ())
        d = {"source": "schema", "loc": _loc(loc), "error_type": _safe_text(str(err.get("type", "")), 40),
             "error": _safe_text(err.get("msg", ""))}
        if (len(loc) >= 2 and loc[0] == "claims" and isinstance(loc[1], int) and isinstance(claims, list)
                and 0 <= loc[1] < len(claims) and isinstance(claims[loc[1]], dict)):
            d["claim_index"] = loc[1]
            d.update(_claim_context(claims[loc[1]], delivered))
        elif loc[:1] == ("challenge",) and isinstance(challenge, dict):
            d.update(_challenge_context(challenge, delivered))
        out.append(d)
    return _scrub(out)


def _guard_diagnostics(violations: list, parsed, delivered) -> list:
    claims = {c.claim_id: (i, c) for i, c in enumerate(getattr(parsed, "claims", None) or [])}
    out = []
    for v in violations[:MAX_DIAGNOSTICS]:
        d = {"source": "guard", "error": _safe_text(v)}
        m = _GUARD_PREFIX.match(v)
        if m and m.group("cid") in claims:
            index, claim = claims[m.group("cid")]
            d["claim_index"] = index
            d.update(_claim_context(claim.model_dump(), delivered))
        elif getattr(parsed, "challenge", None) is not None:
            d.update(_challenge_context(parsed.challenge.model_dump(), delivered))
        out.append(d)
    return _scrub(out)


def _short(e: ValidationError, diagnostics=()) -> str:
    """Validation summary for the retry message and turn error, with the failed claim's
    sanitized rule context so the model can tell which claim to correct."""
    by_loc = {d.get("loc"): d for d in diagnostics if "claim_index" in d}
    parts = []
    for x in e.errors()[:5]:
        loc = _loc(x["loc"])
        d = by_loc.get(loc, {})
        hint = ", ".join(f"{k}={d[k]}" for k in ("rule_id", "claim_type", "rule_outcome") if k in d)
        parts.append(f"{loc}: {x['msg']}" + (f" [{hint}]" if hint else "") + _observation_hint(d))
    return "; ".join(parts)


def _observation_hint(d: dict) -> str:
    """Contract facts for a rejected observation, from contracts.OBSERVATION_OUTCOMES only."""
    if d.get("claim_type") != "observation" or d.get("rule_id") in (None, UNRECOGNIZED):
        return ""
    allowed = OBSERVATION_OUTCOMES.get(d["rule_id"])
    if not allowed:
        return f" ({d['rule_id']} is never an observation; use its diagnostic claim type or write no claim)"
    missing = " the rule_outcome key is missing;" if "rule_outcome" not in d else ""
    return f" ({d['rule_id']} observation:{missing} rule_outcome must be one of {', '.join(sorted(allowed))})"
