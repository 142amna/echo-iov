import hashlib


def make_case_id(split_file: str, sample_id: str) -> str:
    """Return the opaque case ID for one record.

    The same (split_file, sample_id) pair always gives the same ID.
    The ID reveals nothing about the split or the original sample_id.
    """
    text = f"{split_file}|{sample_id}"
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return "c_" + digest[:10]