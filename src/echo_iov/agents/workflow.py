"""Agent layer for ONE case, plus the strict full pipeline built on it.

  prepare_case(agent_case)          loader output -> leakage check -> evidence registry
  AgentLayer(case_evidence, ...)    FAA, BNCA, MFAA sharing one LLM client and one
    .run_phase_a()                  ToolBackend; works with NO deterministic components
    .run_phase_b(verified_results,  optional; verified claims are supplied from outside
                 verified_by=...)   and their source is recorded, never assumed real
  run_case(...)                     Phase A -> verifier -> optional Phase B -> resolver
                                    -> coordinator, with strict failure (any agent or
                                    component failure -> execution_failed, row D0)

Agents never see rule outcomes and never decide a diagnosis.
"""

import time
from copy import deepcopy
from datetime import datetime, timezone
from typing import Optional

from echo_iov.agents.agent import VERIFIED_STATUSES, Agent, CaseLedger, TurnResult
from echo_iov.agents.config import Budgets
from echo_iov.agents.interfaces import ChallengeResolver, Coordinator, Verifier
from echo_iov.agents.llm_client import LLMClient
from echo_iov.agents.roles import ROLES
from echo_iov.agents.policy import resolve_thresholds
from echo_iov.agents.contracts import COMPATIBILITY_REVISION
from echo_iov.data.leakage_guard import check_no_leakage
from echo_iov.evidence.store import EvidenceRecord, build_case_evidence
from echo_iov.evidence.tools import ToolBackend

AGENT_ORDER = ("FAA", "BNCA", "MFAA")
CITATION_RULES = ("R-M1", "R-M2")  # see AgentLayer.pass_through_rule_citations
PHASE_B_CONFIGS = {"FULL": True, "A1": False}   # FINAL_ARCHITECTURE section 12.1
AGENT_CASE_KEYS = {"case_id", "window_duration_s", "raw"}
CASE_EVIDENCE_KEYS = {"case_id", "window_duration_s", "manifest", "evidence"}
RESULT_KEYS = {"target_id", "status", "effective_strength", "validated_evidence_ids"}


# ====================================================================== input
def prepare_case(agent_case: dict) -> dict:
    """Agent-side case (the first value returned by data.loader.parse_record)
    -> leakage check -> build_case_evidence() output for the agent layer.

    There is no default and no fallback: missing or malformed input raises.
    """
    if not isinstance(agent_case, dict) or set(agent_case) != AGENT_CASE_KEYS:
        raise ValueError(f"agent_case must be a dict with keys {sorted(AGENT_CASE_KEYS)}")
    check_no_leakage(agent_case)
    case_evidence = build_case_evidence(agent_case)
    check_no_leakage([r.to_dict() for r in case_evidence["evidence"]])
    return case_evidence


def _check_case_evidence(case_evidence: dict) -> None:
    if not isinstance(case_evidence, dict) or set(case_evidence) != CASE_EVIDENCE_KEYS:
        raise ValueError("case_evidence must be build_case_evidence() output "
                         f"(keys {sorted(CASE_EVIDENCE_KEYS)}); use prepare_case()")
    cid = case_evidence["case_id"]
    for r in case_evidence["evidence"]:
        if not isinstance(r, EvidenceRecord) or r.case_id != cid:
            raise ValueError("evidence must be EvidenceRecord objects of this case")


# ================================================================ agent layer
class AgentLayer:
    """The three agents on one case. Independently runnable and testable."""

    def __init__(self, case_evidence: dict, *, llm: LLMClient, budgets: Budgets,
                 seed: Optional[int] = None, thresholds=None):
        _check_case_evidence(case_evidence)
        self.case_evidence = case_evidence
        self.case_id = case_evidence["case_id"]
        self.llm, self.budgets, self.seed = llm, budgets, seed
        self.thresholds = resolve_thresholds(thresholds)
        self.ledger = CaseLedger(budgets.max_llm_calls_per_case)
        self.backend = ToolBackend(case_evidence,
                                   budget_per_agent=budgets.max_tool_calls_per_agent)
        self.agents = {a: Agent(ROLES[a], llm=llm, backend=self.backend, budgets=budgets,
                                ledger=self.ledger, case_id=self.case_id,
                                window_duration_s=case_evidence["window_duration_s"],
                                seed=seed, thresholds=self.thresholds) for a in AGENT_ORDER}
        self.phase_a: dict = {}          # agent -> TurnResult
        self.phase_b: dict = {}          # agent -> TurnResult | None (None = no targets)
        self.verified_by: Optional[str] = None
        self.phase_a_visible_ids = {}
        self.phase_b_shown_ids = {a: set() for a in AGENT_ORDER}
        self.phase_b_ran = False

    # ---------------------------------------------------------------- Phase A
    def run_phase_a(self, agents: tuple = AGENT_ORDER, *, stop_on_error: bool = False) -> dict:
        """Run Phase A for the given agents (default all three, in fixed order).
        By default one agent's failure does not stop the others, so every result
        is kept for debugging. stop_on_error=True (used by run_case) saves calls
        once the case can no longer succeed."""
        if self.phase_a:
            raise RuntimeError("Phase A already ran for this case")
        unknown = [a for a in agents if a not in self.agents]
        if unknown:
            raise ValueError(f"unknown agents {unknown}")
        for name in agents:
            self.phase_a[name] = self.agents[name].run_phase_a()
            if stop_on_error and not self.phase_a[name].ok:
                break
        self.phase_a_visible_ids = self.visible_ids()
        return self.phase_a

    def pass_through_rule_citations(self) -> list:
        """Cite the catalog proof for a held R-M1/R-M2 'full' malicious_pattern claim.

        The agent still chooses the rule, type, variant and strength; only its
        evidence_ids are replaced, and only when the catalog says the rule holds
        and every proof ID was delivered to that agent. The verifier is unchanged.
        Live MFAA claims systematically omitted e2e_loss_ratio (c_4a0cb2e1be).
        """
        from echo_iov.rules.catalog import Invocation
        from echo_iov.rules.context import DecisionContext
        invocation = Invocation(DecisionContext(self.case_evidence, self.phase_a_visible_ids,
                                                self.thresholds))
        changed = []
        for name in AGENT_ORDER:
            turn = self.phase_a.get(name)
            if turn is None or not turn.ok:
                continue
            delivered = self.phase_a_visible_ids.get(name, frozenset())
            for i, claim in enumerate(turn.output.claims):
                if claim.claim_type != "malicious_pattern" or claim.rule_id not in CITATION_RULES:
                    continue
                rule = invocation.rule(claim.rule_id)
                if rule["status"] != "holds" or rule["variant"] != "full":
                    continue
                proofs = [sorted(p) for p in rule["alternative_evidence"]] + [sorted(rule["required_evidence"])]
                proof = next((p for p in proofs if p and set(p) <= delivered), None)
                if proof is None or sorted(claim.evidence_ids) == proof:
                    continue
                turn.output.claims[i] = claim.model_copy(update={"evidence_ids": proof})
                self.ledger.events.append({"t": self.ledger.now(), "type": "citation_pass_through",
                                           "agent": name, "claim_id": claim.claim_id,
                                           "rule_id": claim.rule_id,
                                           "agent_evidence_ids": list(claim.evidence_ids),
                                           "evidence_ids": proof})
                changed.append(claim.claim_id)
        return changed

    @property
    def claims(self) -> list:
        """Claim dicts (section 9.2) from agents whose Phase A succeeded."""
        return [c.model_dump() for name in AGENT_ORDER
                if name in self.phase_a and self.phase_a[name].ok
                for c in self.phase_a[name].output.claims]

    @property
    def claim_senders(self) -> list:
        """Trusted turn owners, in claims order; never copied from claim text."""
        return [name for name in AGENT_ORDER
                if name in self.phase_a and self.phase_a[name].ok
                for _ in self.phase_a[name].output.claims]

    @property
    def errors(self) -> dict:
        """agent -> {"code", "message"} for every failed turn (Phase A or B)."""
        out = {}
        for phase, turns in (("A", self.phase_a), ("B", self.phase_b)):
            for name, t in turns.items():
                if t is not None and not t.ok:
                    out[f"{name}:{phase}"] = t.error
        return out

    def visible_ids(self) -> dict:
        """agent -> frozenset of evidence IDs that agent received (verifier check V2)."""
        return {name: frozenset(a.visible_ids) for name, a in self.agents.items()}

    # ---------------------------------------------------------------- Phase B
    def run_phase_b(self, verified_results: list, *, verified_by: str) -> list:
        """Optional single challenge round.

        verified_results: section 10.1 VerifierResult dicts for this layer's claims,
        produced OUTSIDE the agent layer. verified_by names their source (e.g. the
        real verifier, or a test double) and is recorded with the outputs.
        Each agent sees only the other agents' claims whose status is accepted or
        accepted_downgraded. An agent with nothing to see makes no LLM call.
        Returns the challenge dicts (section 9.3 plus an 'agent' key).
        """
        if not self.phase_a:
            raise RuntimeError("run Phase A first")
        if self.phase_b_ran:
            raise RuntimeError("only one challenge round is allowed")
        if not isinstance(verified_by, str) or not verified_by:
            raise ValueError("verified_by must name the source of the verified results")
        if len({c['claim_id'] for c in self.claims}) != len(self.claims):
            raise ValueError('duplicate claim IDs cannot enter Phase B reconstruction')
        claims = {c["claim_id"]: c for c in self.claims}
        by_id = {}
        for r in verified_results:
            if not RESULT_KEYS <= set(r):
                raise ValueError(f"verified result missing keys {sorted(RESULT_KEYS - set(r))}")
            if r["target_id"] not in claims:
                raise ValueError(f"verified result for unknown claim {r['target_id']}")
            by_id[r["target_id"]] = r
        self.verified_by = verified_by
        self.phase_b_ran = True
        for name in AGENT_ORDER:
            if name not in self.phase_a or not self.phase_a[name].ok:
                continue
            shown = [_shown_claim(c, by_id[cid]) for cid, c in claims.items()
                     if c["agent"] != name and cid in by_id
                     and by_id[cid]["status"] in VERIFIED_STATUSES
                     and c["claim_type"] in ("benign_explanation", "malicious_pattern")
                     and not by_id[cid].get("duplicate_of")]
            self.phase_b_shown_ids[name] = {c["claim_id"] for c in shown}
            self.phase_b[name] = self.agents[name].run_phase_b(shown) if shown else None
        return self.challenges

    @property
    def challenges(self) -> list:
        return [{**t.output.challenge.model_dump(), "agent": name}
                for name, t in self.phase_b.items()
                if t is not None and t.ok and t.output.challenge is not None]

    @property
    def challenge_senders(self) -> list:
        """Trusted Phase B turn owners, in challenge order."""
        return [name for name, t in self.phase_b.items()
                if t is not None and t.ok and t.output.challenge is not None]

    def phase_b_actions(self) -> dict:
        return {name: ("no_targets" if t is None else
                       t.output.action if t.ok else "failed")
                for name, t in self.phase_b.items()}

    # ---------------------------------------------------------------- output
    def outputs(self) -> dict:
        """Per-agent debugging view: structured outputs, errors, visible IDs."""
        out = {}
        for name, agent in self.agents.items():
            a, b = self.phase_a.get(name), self.phase_b.get(name)
            out[name] = {
                "phase_a": _turn_dump(a) if name in self.phase_a else {"status": "not_run"},
                "phase_b": _turn_dump(b) if name in self.phase_b else {"status": "not_run"},
                "visible_evidence_ids": sorted(agent.visible_ids),
                "shared_claim_ids": sorted(agent.shared_claim_ids),
                "shared_reference_ids": sorted(agent.shared_reference_ids),
            }
        return out

    def summary(self) -> dict:
        return {"case_id": self.case_id, "model": _model_info(self.llm, self.seed),
                "threshold_config_id": self.thresholds.config_id,
                "compatibility_revision": COMPATIBILITY_REVISION,
                "phase_a_visible_ids": {a:sorted(ids) for a,ids in self.phase_a_visible_ids.items()},
                "agents": self.outputs(), "claims": self.claims,
                "challenges": self.challenges, "phase_b_actions": self.phase_b_actions(),
                "verified_by": self.verified_by, "errors": self.errors,
                "counts": self.ledger.counts(),
                "tokens": {"prompt_tokens": self.ledger.prompt_tokens,
                           "completion_tokens": self.ledger.completion_tokens},
                "events": self.ledger.events}


# ============================================================ full pipeline
class _Failure(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.error = {"code": code, "message": message[:500]}


def run_case(case_evidence: dict, *, llm: LLMClient, verifier: Verifier,
             resolver: Optional[ChallengeResolver], coordinator: Coordinator,
             budgets: Budgets, config: str = "FULL", repetition: int = 1,
             seed: Optional[int] = None, thresholds=None) -> dict:
    """Strict full pipeline for one case. Any agent or component failure gives
    status execution_failed (row D0). Returns a trace dict in the
    TEAM_INTERFACES section 11 shape plus per-agent outputs and `components`
    naming the verifier/resolver/coordinator implementations used."""
    if config not in PHASE_B_CONFIGS:
        raise ValueError(f"run_case supports {sorted(PHASE_B_CONFIGS)}, not {config}")
    phase_b = PHASE_B_CONFIGS[config]
    if phase_b and resolver is None:
        raise ValueError("FULL needs a challenge resolver; use A1 to run without Phase B")

    layer = AgentLayer(case_evidence, llm=llm, budgets=budgets, seed=seed, thresholds=thresholds)
    ledger, case_id = layer.ledger, layer.case_id
    trace_id = f"{case_id}:{config}:r{repetition}"
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    t0 = time.perf_counter()
    results, error = [], None
    initial_results = []
    initial_claims = []

    try:
        layer.run_phase_a(stop_on_error=True)
        _raise_first(layer.errors)
        layer.pass_through_rule_citations()
        claims = layer.claims
        initial_claims = deepcopy(claims)

        if len({c['claim_id'] for c in claims}) != len(claims):
            raise _Failure('schema_violation', 'duplicate claim IDs in required turn')

        results = _call(lambda: verifier.verify_claims(
            claims, visible_ids=layer.phase_a_visible_ids, case_evidence=case_evidence,
            submitting_agents=layer.claim_senders, thresholds=layer.thresholds))
        _check_results(results, [c["claim_id"] for c in claims])
        _log_verifier(ledger, results)
        initial_results = deepcopy(results)

        if phase_b:
            challenges = _call(lambda: layer.run_phase_b(results, verified_by=verifier.name))
            _raise_first(layer.errors)
            if challenges:
                res2 = _call(lambda: resolver.resolve(
                    challenges, claims=claims, claim_results=results,
                    visible_ids=layer.visible_ids(), case_evidence=case_evidence,
                    submitting_agents=layer.challenge_senders,
                    claim_submitting_agents=layer.claim_senders,
                    initial_visible_ids=layer.phase_a_visible_ids,
                    shown_claim_ids=layer.phase_b_shown_ids, thresholds=layer.thresholds))
                results = _merge_resolution(ledger, results, res2, challenges)
    except _Failure as f:
        error = f.error

    try:
        result = coordinator.coordinate(initial_claims if error is None else [],
                                        results if error is None else [],
                                        case_evidence=case_evidence, trace_id=trace_id,
                                        execution_error=error,
                                        submitting_agents=layer.claim_senders,
                                        initial_visible_ids=layer.phase_a_visible_ids,
                                        initial_verifier_results=deepcopy(initial_results),
                                        thresholds=layer.thresholds)
    except Exception as e:  # coordinator itself broke: still return a D0 record
        error = error or {"code": "verifier_error", "message": f"coordinator: {type(e).__name__}"}
        result = _failed_result(case_id, trace_id, error)
    ledger.events.append({"t": ledger.now(), "type": "coordinator",
                          "decision_row": result.get("decision_row"),
                          "diagnosis": result.get("diagnosis")})

    s = layer.summary()
    return {
        "trace_id": trace_id, "config": config, "repetition": repetition, "seed": seed,
        "threshold_config_id": s["threshold_config_id"],
        "compatibility_revision": s["compatibility_revision"],
        "phase_a_visible_ids": s["phase_a_visible_ids"],
        "model": s["model"], "started_at": started_at,
        "runtime_s": round(time.perf_counter() - t0, 3),
        "events": s["events"], "counts": s["counts"], "tokens": s["tokens"],
        "agents": s["agents"], "claims": s["claims"], "verifier_results": results,
        "initial_verifier_results": initial_results, "initial_claims": initial_claims,
        "challenges": s["challenges"], "phase_b_actions": s["phase_b_actions"],
        "components": {"verifier": verifier.name,
                       "resolver": resolver.name if resolver else None,
                       "coordinator": coordinator.name},
        "result": result,
    }


# ================================================================== helpers
def _model_info(llm, seed) -> dict:
    info = llm.describe() if hasattr(llm, "describe") else {"name": llm.model_name}
    return {**info, "seed": seed}


def _turn_dump(t: Optional[TurnResult]) -> dict:
    if t is None:
        return {"status": "no_targets"}
    if t.ok:
        return {"status": "ok", "output": t.output.model_dump(), "warnings": list(t.warnings)}
    return {"status": "failed", "error": t.error}


def _raise_first(errors: dict) -> None:
    for where, err in errors.items():
        raise _Failure(err["code"], f"{where}: {err['message']}")


def _call(fn):
    try:
        return fn()
    except Exception as e:  # deterministic component failed: never guess a result
        raise _Failure("verifier_error", f"{type(e).__name__}: {e}")


def _check_results(results, claim_ids) -> None:
    if (not isinstance(results, list) or any(not isinstance(r, dict) or not RESULT_KEYS <= r.keys()
                                           or r.get('target_type') != 'claim' for r in results)
            or [r.get("target_id") for r in results] != claim_ids):
        raise _Failure("verifier_error", "verifier must return one result per claim, in order")


def _merge_resolution(ledger, results, res2, challenges) -> list:
    ch_ids = [c["challenge_id"] for c in challenges]
    if not isinstance(res2, list) or any(not isinstance(r, dict) for r in res2):
        raise _Failure("verifier_error", "resolver must return a result list")
    if any(not RESULT_KEYS <= r.keys() or type(r.get('target_id')) is not str
           or r.get('target_type') not in ('claim', 'challenge')
           for r in res2):
        raise _Failure("verifier_error", "malformed resolver results")
    challenge_results = [r for r in res2 if r.get("target_type") == "challenge"]
    if any(r.get('challenge_outcome') not in ('invalid', 'not_confirmed', 'confirmed_reject', 'confirmed_downgrade')
           for r in challenge_results):
        raise _Failure("verifier_error", "invalid challenge outcome")
    if sorted(r.get("target_id", "") for r in challenge_results) != sorted(ch_ids):
        raise _Failure("verifier_error", "resolver must return one result per challenge")
    if any(r.get("protocol_issue") for r in challenge_results):
        _log_verifier(ledger, challenge_results)
        raise _Failure("schema_violation", "challenge protocol violation")
    updates = [r for r in res2 if r.get("target_type") == "claim"]
    originals = {r["target_id"]: r for r in results}
    updated = {r["target_id"]: r for r in updates}
    if len(updated) != len(updates) or set(updated) - originals.keys():
        raise _Failure("verifier_error", "invalid resolver claim updates")
    for cid, r in updated.items():
        old = originals[cid]
        strengths = {"weak": 0, "moderate": 1, "strong": 2}
        if (old["status"] not in VERIFIED_STATUSES and r != old
                or r["status"] not in ("accepted", "accepted_downgraded", "rejected")
                or (r['status'] == 'rejected' and r.get('effective_strength') is not None)
                or (r.get("effective_strength") is not None and
                    (r['effective_strength'] not in strengths or old.get("effective_strength") not in strengths or
                     strengths[r["effective_strength"]] > strengths[old["effective_strength"]]))):
            raise _Failure("verifier_error", "resolver attempted to upgrade a claim")
    merged = [updated.get(r["target_id"], r) for r in results]
    merged += [r for r in res2 if r.get("target_type") == "challenge"]
    _log_verifier(ledger, list(updated.values()))
    outcome = {r["target_id"]: r.get("challenge_outcome") for r in res2}
    for e in ledger.events:
        if e["type"] == "challenge":
            e["outcome"] = outcome.get(e["challenge_id"])
    return merged


def _shown_claim(claim: dict, result: dict) -> dict:
    """What another agent sees in Phase B: the claim as verified, with only the
    evidence IDs the verifier validated."""
    return {"claim_id": claim["claim_id"], "agent": claim["agent"],
            "claim_type": claim["claim_type"], "hypothesis": claim["hypothesis"],
            "cause": claim["cause"], "rule_id": claim["rule_id"],
            "rule_outcome": claim.get("rule_outcome"), "rule_variant": claim.get("rule_variant"),
            "status": result["status"], "effective_strength": result["effective_strength"],
            "evidence_ids": list(result["validated_evidence_ids"]),
            "statement": claim["statement"]}


def _log_verifier(ledger: CaseLedger, results: list) -> None:
    for r in results:
        ledger.events.append({"t": ledger.now(), "type": "verifier",
                              "target_id": r["target_id"], "status": r["status"],
                              "reasons": list(r.get('reasons', [])),
                              "challenge_outcome": r.get('challenge_outcome')})


def _failed_result(case_id: str, trace_id: str, error: dict) -> dict:
    """Section 10.2 failure record."""
    return {"case_id": case_id, "status": "execution_failed", "diagnosis": None,
            "decision_row": "D0", "decision_basis": [], "evidence_ids": [],
            "justification": "Decision prevented by execution failure.",
            "strongest_alternative": {"hypothesis": "malicious_consistent", "best_claim_id": None,
                                    "note": "No accepted diagnostic claim."}, "uncertainty_reason": "none",
            "benign_untested": [], "agent_disagreement": False,
            "error": error, "trace_id": trace_id}
