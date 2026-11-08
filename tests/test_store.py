from echo_iov.evidence.store import (
    build_wd_direct, build_ext_counters, build_ext_watchdogs, build_queue,
    build_link, build_mobility, build_history, build_derived,
    build_case_evidence,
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

def _observed(case):
    from echo_iov.evidence import store
    out = {}
    for b in (store.build_wd_direct, store.build_ext_counters, store.build_ext_watchdogs,
              store.build_queue, store.build_link, store.build_mobility, store.build_history):
        for r in b(case):
            out[r.field] = r
    return out


def _derived_case():
    c = _full_case()
    c["raw"]["raw_sources"]["watchdog_direct_observation"].update(
        {"packets_overheard_received": 100, "packets_overheard_forwarded": 80})
    return c


def test_derived_values_and_families():
    case = _derived_case()
    d = {r.field: r for r in build_derived(case, _observed(case))}
    assert abs(d["wd_loss_ratio"].value - 0.2) < 1e-9
    assert abs(d["e2e_loss_ratio"].value - 0.2) < 1e-9
    assert d["counters_consistent"].value is True
    assert d["recon_gap"].family is None
    assert d["rssi_wd_mean"].family is None
    assert d["wd_loss_ratio"].family == "overheard_forwarding"


def test_derived_missing_propagates_not_zero():
    case = _derived_case()
    d = {r.field: r for r in build_derived(case, _observed(case))}
    assert d["indep_loss_mean"].availability == "missing"   # empty report list
    assert d["indep_diff"].availability == "missing"
    assert d["rssi_down_mean"].availability == "missing"    # empty series


def test_derived_from_ids():
    case = _derived_case()
    d = {r.field: r for r in build_derived(case, _observed(case))}
    assert d["wd_loss_ratio"].derived_from == (
        "c_test:WD_DIRECT.packets_overheard_received",
        "c_test:WD_DIRECT.packets_overheard_forwarded")


def test_derived_ids_have_derived_group():
    case = _derived_case()
    for r in build_derived(case, _observed(case)):
        assert r.evidence_id == f"c_test:DERIVED.{r.field}"
        assert r.kind == "derived" and r.provenance == "derived"

def test_case_evidence_structure():
    out = build_case_evidence(_derived_case())
    assert set(out) == {"case_id", "window_duration_s", "manifest", "evidence"}
    assert set(out["manifest"]) == {
        "WD_DIRECT", "EXT_COUNTERS", "EXT_WATCHDOGS", "QUEUE",
        "LINK", "MOBILITY", "HISTORY"}


def test_manifest_present_and_missing():
    m = build_case_evidence(_derived_case())["manifest"]
    assert m["WD_DIRECT"] == "present"
    assert m["EXT_WATCHDOGS"] == "missing"      # empty report list
    assert m["HISTORY"] == "present"            # reputation present, PoR absent


def test_evidence_ids_unique_and_in_case():
    out = build_case_evidence(_derived_case())
    ids = [r.evidence_id for r in out["evidence"]]
    assert len(ids) == len(set(ids))
    assert all(i.startswith("c_test:") for i in ids)


def test_observed_field_names_are_unique():
    out = build_case_evidence(_derived_case())
    observed = [r.field for r in out["evidence"] if r.kind == "observed"]
    assert len(observed) == len(set(observed))


def test_empty_raw_sources_all_missing_no_crash():
    case = {"case_id": "c_x", "window_duration_s": 10, "raw": {"raw_sources": {}}}
    out = build_case_evidence(case)
    assert all(v == "missing" for v in out["manifest"].values())
    assert all(r.availability == "missing" for r in out["evidence"])

def test_derived_keeps_empty_list_reason():
    case = _derived_case()
    d = {r.field: r for r in build_derived(case, _observed(case))}
    assert d["indep_n_reports"].missing_reason == "empty_list"
    assert d["indep_loss_mean"].missing_reason == "empty_list"
    assert d["rssi_down_mean"].missing_reason == "empty_list"
    assert d["indep_diff"].missing_reason == "input_missing"            