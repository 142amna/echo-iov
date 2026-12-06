"""Aggregate resource usage across ECHO-IoV prediction records."""

from statistics import mean


FIELDS = (
    "runtime_s",
    "llm_calls",
    "initial_llm_calls",
    "retries",
    "prompt_tokens",
    "completion_tokens",
    "tool_calls",
    "challenges",
)


def resource_metrics(predictions):
    """Return totals and per-attempt averages, including failed runs."""
    if not predictions:
        return {
            "attempted_cases": 0,
            "totals": {field: 0 for field in FIELDS},
            "means_per_attempt": {field: None for field in FIELDS},
        }

    totals = {}

    for field in FIELDS:
        values = []
        for record in predictions:
            value = record.get(field, 0)
            if value is None:
                value = 0
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise ValueError(f"Invalid resource value for {field}: {value}")
            if value < 0:
                raise ValueError(f"Negative resource value for {field}: {value}")
            values.append(value)

        totals[field] = sum(values)

    return {
        "attempted_cases": len(predictions),
        "totals": totals,
        "means_per_attempt": {
            field: mean(
                (record.get(field) or 0) for record in predictions
            )
            for field in FIELDS
        },
    }
