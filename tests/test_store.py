from echo_iov.evidence.store import build_wd_direct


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