from pytest import approx

from echo_iov.evidence.derived import (
    wd_loss_ratio, e2e_loss_ratio, counters_consistent, recon_gap,
    sample_mean, sample_range, heading_change_max, sample_values,
    indep_n_reports, indep_loss_mean, indep_diff, raw_value,
)


def test_normal_loss():
    r = wd_loss_ratio(100, 80)
    assert r.available
    assert r.value == approx(0.20)
    assert r.missing_reason is None


def test_no_loss_is_zero_but_present():
    # 0.0 is a real observation, NOT "missing".
    r = wd_loss_ratio(50, 50)
    assert r.available
    assert r.value == approx(0.0)


def test_full_loss():
    assert wd_loss_ratio(40, 0).value == approx(1.0)


def test_zero_received_is_missing():
    r = wd_loss_ratio(0, 0)
    assert not r.available
    assert r.value is None
    assert r.missing_reason == "zero_denominator"


def test_missing_received_is_missing():
    r = wd_loss_ratio(None, 10)
    assert r.value is None
    assert r.missing_reason == "input_missing"


def test_missing_forwarded_is_missing():
    r = wd_loss_ratio(10, None)
    assert r.value is None
    assert r.missing_reason == "input_missing"

# ---- e2e_loss_ratio ----
def test_e2e_normal():
    assert e2e_loss_ratio(100, 70).value == approx(0.30)


def test_e2e_negative_is_not_clamped():
    r = e2e_loss_ratio(100, 115)
    assert r.available
    assert r.value == approx(-0.15)


def test_e2e_zero_sent_is_missing():
    r = e2e_loss_ratio(0, 0)
    assert r.value is None and r.missing_reason == "zero_denominator"


def test_e2e_missing_input():
    r = e2e_loss_ratio(None, 5)
    assert r.value is None and r.missing_reason == "input_missing"


# ---- counters_consistent ----
def test_consistent_true():
    r = counters_consistent(100, 70)
    assert r.available and r.value is True


def test_consistent_equal_is_true():
    assert counters_consistent(100, 100).value is True


def test_consistent_false_is_available_not_missing():
    r = counters_consistent(100, 115)
    assert r.available          # False is a real answer
    assert r.value is False


def test_consistent_missing():
    r = counters_consistent(100, None)
    assert not r.available and r.missing_reason == "input_missing"


# ---- recon_gap ----
def test_recon_gap_value():
    gap = recon_gap(e2e_loss_ratio(100, 50), wd_loss_ratio(100, 80))
    assert gap.value == approx(0.30)    # 0.50 - 0.20


def test_recon_gap_missing_wd():
    gap = recon_gap(e2e_loss_ratio(100, 50), wd_loss_ratio(0, 0))
    assert gap.value is None and gap.missing_reason == "input_missing"


def test_recon_gap_missing_e2e():
    gap = recon_gap(e2e_loss_ratio(None, None), wd_loss_ratio(100, 80))
    assert not gap.available

    # ---- sample_mean ----
def test_mean_normal():
    assert sample_mean([10, 20, 30]).value == approx(20.0)


def test_mean_empty_is_missing():
    r = sample_mean([])
    assert r.value is None and r.missing_reason == "empty_list"


def test_mean_none_is_missing():
    assert sample_mean(None).missing_reason == "input_missing"


# ---- sample_range ----
def test_range_normal():
    assert sample_range([3.0, 9.0, 5.0]).value == approx(6.0)


def test_range_one_sample_is_missing():
    r = sample_range([5.0])
    assert r.value is None and r.missing_reason == "input_missing"


def test_range_empty_is_missing():
    assert sample_range([]).missing_reason == "empty_list"


# ---- heading_change_max ----
def test_heading_wraps_around():
    # 359 -> 1 is a 2 degree turn, not 358
    assert heading_change_max([359, 1]).value == approx(2.0)


def test_heading_normal():
    assert heading_change_max([10, 40]).value == approx(30.0)


def test_heading_max_over_series():
    # changes are 10, 90, 20 -> max 90
    assert heading_change_max([0, 10, 100, 80]).value == approx(90.0)


def test_heading_one_sample_is_missing():
    assert not heading_change_max([90]).available

# ---- sample_values ----
def test_sample_values_extracts_numbers():
    items = [{"t_s": 297, "value": -51.2}, {"t_s": 298, "value": -49.99}]
    assert sample_values(items) == [-51.2, -49.99]


def test_sample_values_none_stays_none():
    assert sample_values(None) is None


def test_sample_values_empty_stays_empty():
    assert sample_values([]) == []


def test_sample_values_skips_null_value_not_zero():
    items = [{"t_s": 1, "value": 5.0}, {"t_s": 2, "value": None}]
    assert sample_values(items) == [5.0]


def test_sample_values_feeds_mean_and_missing():
    items = [{"t_s": 1, "value": 10}, {"t_s": 2, "value": 30}]
    assert sample_mean(sample_values(items)).value == approx(20.0)
    assert sample_mean(sample_values([])).missing_reason == "empty_list"
    assert sample_mean(sample_values(None)).missing_reason == "input_missing"


def _rep(rx, fwd):
    return {"packets_overheard_received": rx, "packets_overheard_forwarded": fwd}


# ---- indep_n_reports ----
def test_n_reports_counts():
    assert indep_n_reports([_rep(10, 5), _rep(20, 10)]).value == 2


def test_n_reports_empty_is_missing():
    r = indep_n_reports([])
    assert not r.available and r.missing_reason == "empty_list"


def test_n_reports_key_absent():
    assert indep_n_reports(None).missing_reason == "field_absent"


# ---- indep_loss_mean ----
def test_indep_loss_mean_two_reports():
    # losses 0.5 and 0.3 -> mean 0.4
    assert indep_loss_mean([_rep(100, 50), _rep(100, 70)]).value == approx(0.4)


def test_indep_loss_mean_skips_zero_received():
    # the rx=0 report is skipped, not counted as 0 loss
    assert indep_loss_mean([_rep(0, 0), _rep(100, 50)]).value == approx(0.5)


def test_indep_loss_mean_no_usable_report():
    r = indep_loss_mean([_rep(0, 0)])
    assert not r.available and r.missing_reason == "input_missing"


def test_indep_loss_mean_empty():
    assert indep_loss_mean([]).missing_reason == "empty_list"


# ---- indep_diff ----
def test_indep_diff_value():
    d = indep_diff(indep_loss_mean([_rep(100, 50)]), wd_loss_ratio(100, 80))
    assert d.value == approx(0.3)       # |0.5 - 0.2|


def test_indep_diff_missing_input():
    d = indep_diff(indep_loss_mean([]), wd_loss_ratio(100, 80))
    assert not d.available and d.missing_reason == "input_missing"


# ---- raw_value ----
def test_raw_value_present():
    assert raw_value({"historical_reputation_score": 0.5},
                     "historical_reputation_score").value == 0.5


def test_raw_value_string():
    assert raw_value({"historical_por_summary": "clean_history"},
                     "historical_por_summary").value == "clean_history"


def test_raw_value_absent_key():
    assert raw_value({}, "historical_reputation_score").missing_reason == "field_absent"


def test_raw_value_null():
    assert raw_value({"x": None}, "x").missing_reason == "null_value"


def test_raw_value_zero_is_present_not_missing():
    r = raw_value({"x": 0.0}, "x")
    assert r.available and r.value == 0.0