from pytest import approx

from echo_iov.evidence.derived import wd_loss_ratio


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