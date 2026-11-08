from echo_iov.evidence.store import (
    build_wd_direct, build_ext_counters, build_ext_watchdogs, build_queue,
    build_link, build_mobility, build_history,
)


def _case(wd):
    src = {} if wd is None else {"watchdog_direct_observation": wd}
    return {"case_id": "c_test", "window_duration_s": 12, "raw": {"raw_sources": src}}


FULL = {"packets_overheard_received": 100,
        "packets_overheard_forwarded": 80,
        "avg_forwarding_delay_ms": 12.5}


def test_ids_and_fields():
    recs = build_wd_direct(_case(FULL))
    assert [r.evidence_id for r in recs] == [
        "c_test:WD_DIRECT.packets_overheard_received",
        "c_test:WD_DIRECT.packets_overheard_forwarded",
        "c_test:WD_DIRECT.avg_forwarding_delay_ms",
    ]


def test_provenance_family_kind():
    for r in build_wd_direct(_case(FULL)):
        assert r.provenance == "direct"
        assert r.family == "overheard_forwarding"
        assert r.kind == "observed"
        assert r.group == "WD_DIRECT"


def test_values_units_present():
    recs = build_wd_direct(_case(FULL))
    assert recs[0].value == 100 and recs[0].unit == "packets"
    assert recs[2].value == 12.5 and recs[2].unit == "ms"
    assert all(r.availability == "present" and r.missing_reason is None for r in recs)


def test_null_delay_is_missing_not_zero():
    wd = dict(FULL, avg_forwarding_delay_ms=None)
    delay = build_wd_direct(_case(wd))[2]
    assert delay.value is None
    assert delay.availability == "missing"
    assert delay.missing_reason == "null_value"


def test_whole_group_absent():
    recs = build_wd_direct(_case(None))
    assert len(recs) == 3
    assert all(r.availability == "missing" and r.value is None for r in recs)
    assert all(r.missing_reason == "field_absent" for r in recs)


def test_zero_value_is_present():
    wd = dict(FULL, packets_overheard_forwarded=0)
    fwd = build_wd_direct(_case(wd))[1]
    assert fwd.availability == "present" and fwd.value == 0


def test_to_dict_is_plain():
    d = build_wd_direct(_case(FULL))[0].to_dict()
    assert d["evidence_id"].endswith("WD_DIRECT.packets_overheard_received")
    assert d["derived_from"] == []

def _full_case():
    return {"case_id": "c_test", "window_duration_s": 12, "raw": {"raw_sources": {
        "watchdog_direct_observation": {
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


def test_ext_counters():
    recs = build_ext_counters(_full_case())
    assert [r.value for r in recs] == [100, 80]
    assert all(r.family == "end_to_end_delivery" and r.provenance == "counter" for r in recs)


def test_ext_watchdogs_empty_is_missing():
    r = build_ext_watchdogs(_full_case())[0]
    assert r.availability == "missing" and r.missing_reason == "empty_list"


def test_queue_values_and_zero_drop_present():
    occ, drop = build_queue(_full_case())
    assert occ.value == [60.0]
    assert drop.availability == "present" and drop.value == 0.0


def test_link_families_and_empty_series():
    up, down, wd = build_link(_full_case())
    assert up.value == [-60.0] and up.family == "reported_conditions"
    assert down.availability == "missing" and down.missing_reason == "empty_list"
    assert wd.provenance == "direct" and wd.family is None


def test_mobility_route_change_zero_present_family_none():
    rc, speed, heading = build_mobility(_full_case())
    assert rc.value == 0 and rc.availability == "present" and rc.family is None
    assert speed.value == [10.0, 12.0] and speed.family == "reported_conditions"


def test_history_absent_key_is_missing():
    rep, por = build_history(_full_case())
    assert rep.value == 0.5 and rep.family == "history"
    assert por.availability == "missing" and por.missing_reason == "field_absent"


def test_all_groups_survive_empty_raw_sources():
    case = {"case_id": "c_x", "window_duration_s": 10, "raw": {"raw_sources": {}}}
    for builder in (build_ext_counters, build_ext_watchdogs, build_queue,
                    build_link, build_mobility, build_history):
        assert all(r.availability == "missing" for r in builder(case))
    