"""Tool backend for one case: allowlist, per-agent permission, call budget.

Follows TEAM_INTERFACES.md section 7. Agents never choose arbitrary
functions; anything outside ALLOWED_TOOLS is denied.
"""

from echo_iov.evidence.views import view_for, can_request, requested_records, AGENTS

ALLOWED_TOOLS = ("list_evidence", "get_evidence_group")
DEFAULT_BUDGET = 2  # counted calls per agent per case


class ToolBackend:
    def __init__(self, full_case_evidence: dict, budget_per_agent: int = DEFAULT_BUDGET):
        self._case_id = full_case_evidence["case_id"]
        self._manifest = full_case_evidence["manifest"]
        self._evidence = full_case_evidence["evidence"]
        self._budget = budget_per_agent
        self._used = {a: 0 for a in AGENTS}
        self.log = []  # one entry per call, for the trace

    def default_view(self, agent: str) -> list:
        return view_for(agent, self._evidence)

    def call(self, agent: str, tool: str, args: dict | None = None,
             reason: str = "") -> dict:
        args = args or {}
        if agent not in AGENTS:
            return self._finish(agent, tool, args, reason,
                                self._error("denied", "tool_denied", f"unknown agent {agent}"))
        if tool not in ALLOWED_TOOLS:
            return self._finish(agent, tool, args, reason,
                                self._error("denied", "tool_denied", f"tool not allowed: {tool}"))
        if tool == "list_evidence":  # free, not counted
            return self._finish(agent, tool, args, reason, self._ok(manifest=dict(self._manifest)))
        # get_evidence_group is counted
        if self._used[agent] >= self._budget:
            return self._finish(agent, tool, args, reason,
                                self._error("error", "budget_exceeded", "tool budget used up"))
        group, detail = args.get("group"), args.get("detail")
        if not isinstance(group, str) or not isinstance(detail, str):
            return self._finish(agent, tool, args, reason,
                                self._error("error", "tool_error", "group and detail must be strings"))
        self._used[agent] += 1  # a denied request still costs budget
        if not can_request(agent, group, detail):
            return self._finish(agent, tool, args, reason,
                                self._error("denied", "tool_denied",
                                            f"{agent} may not request {group}/{detail}"))
        records = requested_records(agent, group, detail, self._evidence)
        return self._finish(agent, tool, args, reason, self._ok(evidence=records))

    # ---- helpers ----
    def calls_used(self, agent: str) -> int:
        return self._used[agent]

    def _ok(self, evidence=None, manifest=None) -> dict:
        return {"status": "ok", "evidence": evidence or [], "manifest": manifest, "error": None}

    def _error(self, status: str, code: str, message: str) -> dict:
        return {"status": status, "evidence": [], "manifest": None,
                "error": {"code": code, "message": message}}

    def _finish(self, agent, tool, args, reason, response) -> dict:
        response["tool"] = tool
        response["case_id"] = self._case_id
        self.log.append({"agent": agent, "tool": tool, "args": dict(args),
                         "reason": reason, "status": response["status"],
                         "error_code": (response["error"] or {}).get("code"),
                         "n_records": len(response["evidence"])})
        return response