"""Batch 2 / section 1. REAL validation records -> loader -> evidence -> views -> prompts.

No LLM. Expected permissions are restated here from FINAL_ARCHITECTURE.md 7.2 and
MFAA_DEPENDENCY_ACCESS.md, not imported from views.py, so the views are checked
against the documented design rather than against themselves.
"""
import collections
import json
import re

import pytest

from fixtures.b_realdata import (DATA, THRESHOLDS, BUDGETS, real_cases, hidden_values,
                                 owner, payload_of, write_result)
from echo_iov.agents.contracts import PhaseAOutput
from echo_iov.agents.llm_client import FakeLLM
from echo_iov.agents.prompts import phase_a_messages
from echo_iov.agents.roles import ROLES
from echo_iov.agents.workflow import AgentLayer, prepare_case
from echo_iov.evidence.tools import ToolBackend
from echo_iov.evidence.views import view_for
from echo_iov.rules.catalog import Invocation, RULES
from echo_iov.rules.context import DecisionContext

pytestmark = pytest.mark.skipif(not DATA.exists(), reason="validation dataset not linked")

ID = re.compile(r"c_[0-9a-f]{10}:[A-Z_]+\.[a-z0-9_]+")
FORMAT_EXAMPLE = "GROUP.field"  # phase_a.md documents the ID format with this placeholder
LOSS = {"DERIVED.wd_loss_ratio", "DERIVED.e2e_loss_ratio", "DERIVED.counters_consistent", "DERIVED.recon_gap"}
# Documented default views (FINAL_ARCHITECTURE 7.2 + approved MFAA dependency access).
EXPECTED = {
    "FAA": LOSS | {"WD_DIRECT.packets_overheard_received", "WD_DIRECT.packets_overheard_forwarded",
                   "WD_DIRECT.avg_forwarding_delay_ms", "EXT_COUNTERS.upstream_sent_counter",
                   "EXT_COUNTERS.downstream_received_counter", "DERIVED.indep_n_reports",
                   "DERIVED.indep_loss_mean", "DERIVED.indep_diff"},
    "BNCA": LOSS | {"QUEUE.queue_occupancy_percent_samples", "QUEUE.queue_drop_percent",
                    "DERIVED.queue_occ_mean", "LINK.upstream_to_monitored_rssi_dbm_samples",
                    "LINK.monitored_to_downstream_rssi_dbm_samples",
                    "LINK.watchdog_measured_rssi_from_node_dbm_samples", "DERIVED.rssi_up_mean",
                    "DERIVED.rssi_down_mean", "DERIVED.rssi_wd_mean",
                    "MOBILITY.observed_route_change_count", "MOBILITY.speed_samples_mps",
                    "MOBILITY.heading_samples_deg", "DERIVED.speed_range", "DERIVED.heading_change_max"},
    "MFAA": LOSS | {"HISTORY.historical_reputation_score", "HISTORY.historical_por_summary",
                    "MOBILITY.observed_route_change_count", "DERIVED.speed_range",
                    "DERIVED.heading_change_max", "EXT_COUNTERS.upstream_sent_counter",
                    "EXT_COUNTERS.downstream_received_counter"},
}
# MFAA may additionally receive source records behind its summaries ONLY when missing (value null).
MFAA_REQUESTS = {"LINK": {"DERIVED.rssi_up_mean", "DERIVED.rssi_down_mean", "DERIVED.rssi_wd_mean"},
                 "QUEUE": {"DERIVED.queue_occ_mean", "QUEUE.queue_drop_percent"},
                 "EXT_WATCHDOGS": {"DERIVED.indep_n_reports", "DERIVED.indep_loss_mean", "DERIVED.indep_diff"}}


@pytest.fixture(scope="module")
def cases():
    out = []
    for safe, scoring in real_cases():
        out.append((safe, prepare_case(safe), scoring))
    return out


def suffix(eid):
    return eid.split(":", 1)[1]


def test_all_validation_records_parse_and_prepare(cases):
    assert len(cases) == 1000
    ids = [c["case_id"] for _, c, _ in cases]
    assert len(set(ids)) == 1000 and all(re.fullmatch(r"c_[0-9a-f]{10}", i) for i in ids)
    for _, case, _ in cases:
        records = case["evidence"]
        assert len(records) == 29
        by_id = {r.evidence_id: r for r in records}
        assert len(by_id) == 29
        for r in records:
            assert r.evidence_id == f"{case['case_id']}:{r.group}.{r.field}"
            assert all(p in by_id for p in r.derived_from)
            if r.availability == "missing":
                assert r.value is None and r.missing_reason, r
            else:
                assert r.missing_reason is None


def test_evidence_ids_are_stable_across_rebuilds(cases):
    for safe, case, _ in cases[:100]:
        again = prepare_case(safe)
        assert [r.to_dict() for r in again["evidence"]] == [r.to_dict() for r in case["evidence"]]


@pytest.mark.parametrize("agent", ["FAA", "BNCA", "MFAA"])
def test_default_views_match_documented_permissions(cases, agent):
    for _, case, _ in cases:
        view = view_for(agent, case["evidence"])
        names = {suffix(r.evidence_id) for r in view}
        extra = names - EXPECTED[agent]
        if agent == "MFAA":
            # only null-valued missing source ancestors may be added
            assert all(r.availability == "missing" and r.value is None
                       for r in view if suffix(r.evidence_id) in extra), (case["case_id"], extra)
        else:
            assert not extra, (case["case_id"], extra)
        assert EXPECTED[agent] <= names, (case["case_id"], EXPECTED[agent] - names)


def test_mfaa_requests_and_denials_on_real_cases(cases):
    for _, case, _ in cases[:200]:
        backend = ToolBackend(case, budget_per_agent=BUDGETS.max_tool_calls_per_agent)
        for group, expected in MFAA_REQUESTS.items():
            backend = ToolBackend(case, budget_per_agent=BUDGETS.max_tool_calls_per_agent)
            got = backend.call("MFAA", "get_evidence_group", dict(group=group, detail="summary"))
            assert got["status"] == "ok"
            names = {suffix(r.evidence_id) for r in got["evidence"]}
            assert expected <= names
            assert all(r.availability == "missing" and r.value is None
                       for r in got["evidence"] if suffix(r.evidence_id) not in expected)
        for agent, group, detail in (("MFAA", "MOBILITY", "series"), ("MFAA", "QUEUE", "series"),
                                     ("MFAA", "HISTORY", "summary"), ("FAA", "QUEUE", "summary"),
                                     ("BNCA", "HISTORY", "summary"), ("BNCA", "EXT_WATCHDOGS", "summary")):
            backend = ToolBackend(case, budget_per_agent=2)
            assert backend.call(agent, "get_evidence_group", dict(group=group, detail=detail))["status"] == "denied"


def test_phase_a_prompts_carry_exactly_the_view_and_no_hidden_values(cases):
    stats = collections.Counter()
    for _, case, scoring in cases:
        secrets = hidden_values(scoring)
        manifest = dict(case["manifest"])
        for agent, role in ROLES.items():
            view = view_for(agent, case["evidence"])
            msgs = phase_a_messages(role, case_id=case["case_id"], window_duration_s=case["window_duration_s"],
                                    manifest=manifest, evidence=view, max_tool_calls=2, thresholds=THRESHOLDS)
            text = "\n".join(m["content"] for m in msgs)
            payload = payload_of(msgs)
            prompt_ids = {e["evidence_id"] for e in payload["your_evidence"]}
            assert prompt_ids == {r.evidence_id for r in view}
            mentioned = {i for i in ID.findall(text) if suffix(i) != FORMAT_EXAMPLE}
            assert mentioned <= prompt_ids, mentioned - prompt_ids
            store = {r.evidence_id: r for r in view}
            for e in payload["your_evidence"]:
                r = store[e["evidence_id"]]
                assert (e["value"], e["availability"], e["provenance"], e["unit"]) == (
                    r.value, r.availability, r.provenance, r.unit)
            assert {r["rule_id"] for r in payload["your_rules"]} == role.rule_ids
            assert set(payload["allowed_claim_types"]) == set(role.claim_types)
            assert payload["rule_policy"]["config_id"] == THRESHOLDS.config_id
            assert bool(payload["requestable"]) == (agent == "MFAA")
            for name, value in secrets.items():
                assert value not in text, f"{name} leaked into {agent} prompt for {case['case_id']}"
            for word in ("ground_truth", "true_behavior", "generation_case", "difficulty"):
                assert word not in text
            stats[agent, "missing_records"] += sum(e["availability"] == "missing" for e in payload["your_evidence"])
            stats["prompts"] += 1
    write_result("batch2_prompt_stats.json", {"|".join(map(str, k)) if isinstance(k, tuple) else k: v
                                              for k, v in stats.items()})
    assert stats["prompts"] == 3000


def test_phase_a_output_schema_is_strict_json_schema():
    schema = PhaseAOutput.model_json_schema()
    assert set(schema["required"]) == {"agent", "case_id", "evidence_requests", "claims"}
    assert schema.get("additionalProperties") is False


def test_delivered_evidence_equals_verifier_visibility(cases):
    """What each agent's prompts carried == what the verifier will treat as delivered."""
    for _, case, _ in cases[:60]:
        cid = case["case_id"]
        requests = [dict(tool="get_evidence_group", args=dict(group=g, detail="summary"), reason="r")
                    for g in ("LINK", "QUEUE", "EXT_WATCHDOGS")]
        empty = lambda a: json.dumps(dict(agent=a, case_id=cid, evidence_requests=[], claims=[]))
        fake = FakeLLM([empty("FAA"), empty("BNCA"),
                        json.dumps(dict(agent="MFAA", case_id=cid, evidence_requests=requests, claims=[])),
                        empty("MFAA")])
        layer = AgentLayer(case, llm=fake, budgets=BUDGETS, thresholds=THRESHOLDS)
        layer.run_phase_a(stop_on_error=True)
        assert not layer.errors
        from fixtures.b_realdata import delivered_in_prompt
        delivered = {}
        for call in fake.calls:
            a = call["messages"][0]["content"].split()[2].rstrip(",")
            delivered.setdefault(a, set()).update(delivered_in_prompt(call["messages"]))
        assert {a: set(v) for a, v in layer.phase_a_visible_ids.items()} == delivered
        tools = [e for e in layer.ledger.events if e["type"] == "tool_call" and e["tool"] == "get_evidence_group"]
        assert [e["status"] for e in tools] == ["ok", "ok", "error"]
        assert tools[-1]["error_code"] == "budget_exceeded"
        assert not any(suffix(i) in MFAA_REQUESTS["EXT_WATCHDOGS"] for i in delivered["MFAA"])


def test_rule_blockers_are_nameable_by_the_owning_agent(cases):
    """phase_a.md: missing_inputs may contain ONLY evidence IDs from the agent's own
    evidence, and a correct gap claim must list the rule's exact blockers. So every
    blocker of an unevaluable rule must be deliverable to the rule's owner."""
    failures = collections.Counter()
    examples = {}
    affected_cases = collections.defaultdict(set)
    for _, case, _ in cases:
        inv = Invocation(DecisionContext(case, {}, THRESHOLDS))
        reachable = {a: {r.evidence_id for r in view_for(a, case["evidence"])} for a in ROLES}
        backend = ToolBackend(case, budget_per_agent=3)
        for g in ("LINK", "QUEUE"):
            reachable["MFAA"] |= {r.evidence_id for r in backend.call("MFAA", "get_evidence_group",
                                                                     dict(group=g, detail="summary"))["evidence"]}
        for rid in RULES:
            r = inv.rule(rid)
            if r["status"] == "not_evaluable" and r["blockers"]:
                hidden = set(r["blockers"]) - reachable[owner(rid)]
                if hidden:
                    key = f"{owner(rid)}:{rid}"
                    failures[key] += 1
                    affected_cases[key].add(case["case_id"])
                    examples.setdefault(key, sorted(suffix(h) for h in hidden))
    write_result("batch2_unnameable_blockers.json",
                 dict(counts=dict(failures), examples=examples,
                      cases={k: len(v) for k, v in affected_cases.items()}))
    assert not failures, f"blockers not deliverable to owner (rule: cases) {dict(failures)}; e.g. {examples}"
