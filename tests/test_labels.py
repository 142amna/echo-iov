import pytest

from echo_iov.data.labels import map_label, LABEL_MAP


def test_all_six_labels_map_to_three_diagnoses():
    assert len(LABEL_MAP) == 6
    assert set(LABEL_MAP.values()) == {
        "malicious_consistent", "benign", "inconclusive"
    }


def test_specific_mappings():
    assert map_label("malicious_blackhole") == "malicious_consistent"
    assert map_label("honest_congestion_full_queue") == "benign"
    assert map_label("uncertain_needs_more_evidence") == "inconclusive"


def test_unknown_label_raises():
    with pytest.raises(KeyError):
        map_label("something_new")