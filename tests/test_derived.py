from pytest import approx

from echo_iov.evidence.derived import (
    wd_loss_ratio, e2e_loss_ratio, counters_consistent, recon_gap,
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