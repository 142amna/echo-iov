import pytest

from echo_iov.evidence.store import build_case_evidence
from echo_iov.evidence.views import view_for, can_request, requested_records
from echo_iov.data.leakage_guard import check_no_leakage

def _derived_case():
    return {"case_id": "c_test", "window_duration_s": 12, "raw": {"raw_sources": {
        "watchdog_direct_observation": {
            "packets_overheard_received": 100,
            "packets_overheard_forwarded": 80,
            "avg_forwarding_delay_ms": 12.5,
            "observed_route_change_count": 0,
            "watchdog_measured_rssi_from_node_dbm_samples": [{"t_s": 1, "value": -50.0}]},
        "protocol_message": {"advertised_mobility_window": {
            "speed_samples_mps": [{"t_s": 1, "value": 10.0}, {"t_s": 3, "value": 12.0}],
            "heading_samples_deg": [{"t_s": 1, "value": 90.0}]}},
        "node_or_neighbor_query": {
            "monitored_node_report": {
                "queue_occupancy_percent_samples": [{"t_s": 1, "value": 60.0}],
                "queue_drop_percent": 0.0},
            "reported_link_quality_window": {
                "upstream_to_monitored_rssi_dbm_samples": [{"t_s": 1, "value": -60.0}],
                "monitored_to_downstream_rssi_dbm_samples": []}},
        "blockchain_read": {"historical_reputation_score": 0.5},
        "other_watchdog_query": {
            "upstream_sent_counter": 100, "downstream_received_counter": 80,
            "watchdog_reports": []},
    }}}


def _evidence():
    return build_case_evidence(_derived_case())["evidence"]


def _fields(records):
    return {r.field for r in records}


def test_faa_sees_raw_counts_and_loss_but_not_queue_or_link():
    f = _fields(view_for("FAA", _evidence()))
    assert "packets_overheard_received" in f and "wd_loss_ratio" in f
    assert not f & {"queue_occ_mean", "rssi_up_mean", "speed_range",
                    "historical_reputation_score"}


def test_bnca_sees_loss_figures_not_raw_counts_or_history():
    f = _fields(view_for("BNCA", _evidence()))
    assert "wd_loss_ratio" in f and "queue_occ_mean" in f
    assert "queue_occupancy_percent_samples" in f
    assert "packets_overheard_received" not in f
    assert "upstream_sent_counter" not in f
    assert "historical_reputation_score" not in f


def test_mfaa_default_has_dependency_summaries_but_no_queue_link_series():
    f = _fields(view_for("MFAA", _evidence()))
    assert "historical_reputation_score" in f and "wd_loss_ratio" in f
    assert {"speed_range", "heading_change_max", "observed_route_change_count",
            "upstream_sent_counter", "downstream_received_counter"} <= f
    assert not f & {"queue_occ_mean", "queue_drop_percent", "rssi_up_mean",
                    "speed_samples_mps", "heading_samples_deg", "packets_overheard_received",
                    "indep_loss_mean"}


def test_views_differ_between_agents():
    e = _evidence()
    sets = [frozenset(_fields(view_for(a, e))) for a in ("FAA", "BNCA", "MFAA")]
    assert len(set(sets)) == 3


def test_unknown_agent_rejected():
    with pytest.raises(ValueError):
        view_for("SINGLE", _evidence())


def test_mfaa_can_request_queue_summary_not_series():
    assert can_request("MFAA", "QUEUE", "summary")
    assert not can_request("MFAA", "QUEUE", "series")


def test_mfaa_cannot_request_mobility():
    assert not can_request("MFAA", "MOBILITY", "summary")


def test_bnca_and_faa_cannot_request_anything():
    for agent in ("BNCA", "FAA"):
        for g in ("QUEUE", "LINK", "EXT_WATCHDOGS", "HISTORY", "MOBILITY"):
            assert not can_request(agent, g, "summary")


def test_requested_queue_summary_contents():
    got = _fields(requested_records("MFAA", "QUEUE", "summary", _evidence()))
    assert got == {"queue_occ_mean", "queue_drop_percent"}


def test_requested_denied_raises():
    with pytest.raises(PermissionError):
        requested_records("MFAA", "MOBILITY", "summary", _evidence())


def test_every_view_passes_leakage_guard():
    e = _evidence()
    for a in ("FAA", "BNCA", "MFAA"):
        check_no_leakage([r.to_dict() for r in view_for(a, e)])
