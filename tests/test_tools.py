from echo_iov.evidence.store import build_case_evidence
from echo_iov.evidence.tools import ToolBackend
from echo_iov.data.leakage_guard import check_no_leakage


def _case():
    return {"case_id": "c_test", "window_duration_s": 12, "raw": {"raw_sources": {
        "watchdog_direct_observation": {
            "packets_overheard_received": 100, "packets_overheard_forwarded": 80,
            "observed_route_change_count": 0},
        "node_or_neighbor_query": {
            "monitored_node_report": {
                "queue_occupancy_percent_samples": [{"t_s": 1, "value": 60.0}],
                "queue_drop_percent": 5.0}},
        "other_watchdog_query": {"upstream_sent_counter": 100,
                                 "downstream_received_counter": 80,
                                 "watchdog_reports": []},
    }}}


def _tb(budget=2):
    return ToolBackend(build_case_evidence(_case()), budget_per_agent=budget)


def test_list_evidence_is_free_and_returns_manifest():
    tb = _tb()
    for _ in range(5):
        r = tb.call("MFAA", "list_evidence")
        assert r["status"] == "ok" and "QUEUE" in r["manifest"]
    assert tb.calls_used("MFAA") == 0


def test_mfaa_gets_queue_summary():
    r = _tb().call("MFAA", "get_evidence_group",
                   {"group": "QUEUE", "detail": "summary"}, reason="check congestion")
    assert r["status"] == "ok"
    assert {x.field for x in r["evidence"]} == {"queue_occ_mean", "queue_drop_percent"}


def test_denied_group_and_costs_budget():
    tb = _tb()
    r = tb.call("MFAA", "get_evidence_group", {"group": "MOBILITY", "detail": "summary"})
    assert r["status"] == "denied" and r["error"]["code"] == "tool_denied"
    assert r["evidence"] == []
    assert tb.calls_used("MFAA") == 1


def test_series_denied_for_mfaa():
    r = _tb().call("MFAA", "get_evidence_group", {"group": "QUEUE", "detail": "series"})
    assert r["status"] == "denied"


def test_unknown_tool_denied_and_free():
    tb = _tb()
    r = tb.call("FAA", "run_shell", {"cmd": "dir"})
    assert r["status"] == "denied" and r["error"]["code"] == "tool_denied"
    assert tb.calls_used("FAA") == 0


def test_unknown_agent_denied():
    assert _tb().call("SINGLE", "list_evidence")["status"] == "denied"


def test_budget_exceeded():
    tb = _tb(budget=2)
    args = {"group": "QUEUE", "detail": "summary"}
    assert tb.call("MFAA", "get_evidence_group", args)["status"] == "ok"
    assert tb.call("MFAA", "get_evidence_group", args)["status"] == "ok"
    r = tb.call("MFAA", "get_evidence_group", args)
    assert r["status"] == "error" and r["error"]["code"] == "budget_exceeded"


def test_budget_is_per_agent():
    tb = _tb(budget=1)
    args = {"group": "QUEUE", "detail": "summary"}
    tb.call("MFAA", "get_evidence_group", args)
    assert tb.calls_used("BNCA") == 0


def test_malformed_args_are_tool_error_without_cost():
    tb = _tb()
    r = tb.call("MFAA", "get_evidence_group", {"group": 5, "detail": None})
    assert r["status"] == "error" and r["error"]["code"] == "tool_error"
    assert tb.calls_used("MFAA") == 0


def test_log_records_every_call():
    tb = _tb()
    tb.call("MFAA", "list_evidence")
    tb.call("MFAA", "get_evidence_group", {"group": "QUEUE", "detail": "summary"}, reason="why")
    assert len(tb.log) == 2
    assert tb.log[1]["reason"] == "why" and tb.log[1]["n_records"] == 2


def test_responses_pass_leakage_guard():
    tb = _tb()
    r = tb.call("MFAA", "get_evidence_group", {"group": "QUEUE", "detail": "summary"})
    check_no_leakage([x.to_dict() for x in r["evidence"]])
    check_no_leakage(tb.log)