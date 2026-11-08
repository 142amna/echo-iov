from echo_iov.data.ids import make_case_id


def test_same_input_gives_same_id():
    a = make_case_id("medium_train_sft.jsonl", "MEDIUM_00001")
    b = make_case_id("medium_train_sft.jsonl", "MEDIUM_00001")
    assert a == b


def test_id_format():
    cid = make_case_id("medium_train_sft.jsonl", "MEDIUM_00001")
    assert cid.startswith("c_")
    assert len(cid) == 12  # "c_" + 10 hex characters


def test_different_file_gives_different_id():
    a = make_case_id("medium_train_sft.jsonl", "MEDIUM_00001")
    b = make_case_id("medium_test_sft.jsonl", "MEDIUM_00001")
    assert a != b


def test_id_does_not_leak_sample_id():
    cid = make_case_id("medium_train_sft.jsonl", "MEDIUM_00001")
    assert "MEDIUM" not in cid
    assert "00001" not in cid