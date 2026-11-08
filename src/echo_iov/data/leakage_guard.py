"""Leakage guard: agent-visible objects must contain no label-revealing data."""

from echo_iov.data.labels import LABEL_MAP

FORBIDDEN_KEYS = {
    "ground_truth", "true_behavior", "behavior_class", "generation_case",
    "difficulty", "metadata", "sample_id", "confidence_level", "action_tier",
    "recommended_action", "actual_packets_received", "actual_packets_forwarded",
    "local_watchdog_rx_observation_probability",
    "local_watchdog_tx_observation_probability",
    "node_self_report_truthful", "actual_current_availability",
    "session_id", "monitored_node", "payment_status", "willingness_samples",
    "malicious_severity_score",
}

# The six dataset labels are forbidden as values in agent-visible text.
FORBIDDEN_VALUES = set(LABEL_MAP.keys())


class LeakageError(Exception):
    """Raised when an agent-visible object contains forbidden data."""


def check_no_leakage(obj, extra_forbidden_values=(), _path="root"):
    """Raise LeakageError if obj contains a forbidden key or value.

    Keys are compared as whole names (case-insensitive), never as substrings.
    Walks dicts and lists at any depth.
    """
    forbidden_values = FORBIDDEN_VALUES | set(extra_forbidden_values)

    if isinstance(obj, dict):
        for key, value in obj.items():
            if str(key).lower() in FORBIDDEN_KEYS:
                raise LeakageError(f"forbidden key '{key}' at {_path}")
            check_no_leakage(value, extra_forbidden_values, f"{_path}.{key}")
    elif isinstance(obj, (list, tuple)):
        for i, item in enumerate(obj):
            check_no_leakage(item, extra_forbidden_values, f"{_path}[{i}]")
    elif isinstance(obj, str):
        for bad in forbidden_values:
            if bad in obj:
                raise LeakageError(f"forbidden value '{bad}' at {_path}")