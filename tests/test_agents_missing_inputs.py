"""missing_inputs validation (Fix 1) and evidence awareness (Fix 2).
FakeLLM + synthetic case only. No network, no dataset."""

import copy

from echo_iov.agents.agent import Agent, CaseLedger
from echo_iov.agents.config import Budgets
from echo_iov.agents.llm_client import FakeLLM
from echo_iov.agents.roles import ROLES
from echo_iov.agents.synthetic import CASE_ID, synthetic_agent_case
from echo_iov.agents.workflow import AgentLayer, prepare_case
from echo_iov.evidence.tools import ToolBackend
from fixtures.replies import E, claim, phase_a

BUDGETS = Budgets(max_llm_calls_per_case=9, max_tool_calls_per_agent=2,
                  max_retries_per_call=1, challenge_rounds=1, llm_timeout_s=60)
LINK_REQ = {"tool": "get_evidence_group", "args": {"group": "LINK", "detail": "summary"},
            "reason": "check link"}


def agent_for(name, replies, agent_case=None):
    full = prepare_case(agent_case or synthetic_agent_case())
    ledger = CaseLedger(BUDGETS.max_llm_calls_per_case)
    fake = FakeLLM(list(replies))
    a = Agent(ROLES[name], llm=fake, backend=ToolBackend(full, budget_per_agent=2),
              budgets=BUDGETS, ledger=ledger, case_id=CASE_ID, window_duration_s=12, seed=1)
    return a, fake, ledger


def gap(agent, rule, cites, missing):
    return claim(agent, 1, claim_type="evidence_gap", rule_id=rule, evidence_ids=cites,
                 statement="Inputs for this rule are not all available.",
                 unevaluable_rules=[{"rule_id": rule, "missing_inputs": missing}])


# ------------------------------------------------------------- Fix 1
def test_invented_id_with_case_prefix_rejected():
    bad = gap("MFAA", "R-M1", [E("DERIVED.rssi_down_mean")], [E("LINK.summary")])
    a, _, _ = agent_for("MFAA", [phase_a("MFAA", [], [LINK_REQ]),
                                 phase_a("MFAA", [bad]), phase_a("MFAA", [bad])])
    res = a.run_phase_a()
    assert res.error["code"] == "schema_violation"
    assert f"missing input {E('LINK.summary')} is not an evidence_id given to MFAA" \
        in res.error["message"]


def test_genuinely_missing_visible_record_accepted_without_warning():
    case = synthetic_agent_case(with_indep=False)          # EXT_WATCHDOGS empty
    ok = gap("FAA", "R-F3", [E("DERIVED.indep_diff")], [E("DERIVED.indep_diff")])
    a, _, _ = agent_for("FAA", [phase_a("FAA", [ok])], agent_case=case)
    res = a.run_phase_a()
    assert res.ok and res.warnings == []


def test_unauthorized_real_id_rejected_with_same_message_as_invented():
    # queue_drop_percent exists in the case but is not in MFAA's default view.
    hidden = gap("MFAA", "R-M1", [E("DERIVED.wd_loss_ratio")], [E("QUEUE.queue_drop_percent")])
    invented = gap("MFAA", "R-M1", [E("DERIVED.wd_loss_ratio")], [E("QUEUE.not_a_field")])
    msgs = []
    for c in (hidden, invented):
        a, _, _ = agent_for("MFAA", [phase_a("MFAA", [c])] * 2)
        msgs.append(a.run_phase_a().error["message"])
    strip = lambda m, eid: m.replace(eid, "<ID>")  # noqa: E731
    assert strip(msgs[0], E("QUEUE.queue_drop_percent")) == strip(msgs[1], E("QUEUE.not_a_field"))


def test_input_granted_by_tool_call_is_citable():
    case = copy.deepcopy(synthetic_agent_case())
    del case["raw"]["raw_sources"]["node_or_neighbor_query"]["reported_link_quality_window"]
    ok = gap("MFAA", "R-M1", [E("DERIVED.rssi_down_mean")], [E("DERIVED.rssi_down_mean")])
    a, _, _ = agent_for("MFAA", [phase_a("MFAA", [], [LINK_REQ]), phase_a("MFAA", [ok])],
                        agent_case=case)
    res = a.run_phase_a()
    assert res.ok and res.warnings == []           # granted AND genuinely missing


# ------------------------------------------------------------- Fix 2
def test_present_record_listed_as_missing_gives_warning_not_rejection():
    odd = gap("BNCA", "R-B1", [E("DERIVED.rssi_down_mean")], [E("DERIVED.rssi_down_mean")])
    a, _, ledger = agent_for("BNCA", [phase_a("BNCA", [odd])])
    res = a.run_phase_a()
    assert res.ok and len(res.warnings) == 1
    assert "availability 'present'" in res.warnings[0]
    assert any(e["type"] == "guard_warning" for e in ledger.events)


def test_warnings_reach_layer_outputs():
    odd = gap("BNCA", "R-B1", [E("DERIVED.rssi_down_mean")], [E("DERIVED.rssi_down_mean")])
    layer = AgentLayer(prepare_case(synthetic_agent_case()),
                       llm=FakeLLM([phase_a("BNCA", [odd])]), budgets=BUDGETS)
    layer.run_phase_a(agents=("BNCA",))
    assert len(layer.outputs()["BNCA"]["phase_a"]["warnings"]) == 1


def test_follow_up_lists_received_missing_and_denied_evidence():
    case = copy.deepcopy(synthetic_agent_case())
    del case["raw"]["raw_sources"]["node_or_neighbor_query"]["reported_link_quality_window"]
    denied = {"tool": "get_evidence_group", "args": {"group": "MOBILITY", "detail": "summary"},
              "reason": "x"}
    a, fake, _ = agent_for("MFAA", [phase_a("MFAA", [], [LINK_REQ, denied]),
                                    phase_a("MFAA", [])], agent_case=case)
    assert a.run_phase_a().ok
    text = fake.calls[1]["messages"][-1]["content"]
    have = text.split("Evidence you NOW HAVE")[1].split("\n")[0]
    missing = text.split("recorded as MISSING")[1].split("\n")[0]
    denied_line = text.split("Requests NOT granted")[1].split("\n")[0]
    assert E("DERIVED.rssi_wd_mean") in have and E("DERIVED.rssi_down_mean") not in have
    assert E("DERIVED.rssi_down_mean") in missing and E("DERIVED.rssi_up_mean") in missing
    assert "MOBILITY" in denied_line
