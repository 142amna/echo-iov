"""SYNTHETIC case for demos and tests. NOT dataset evidence.

Values are invented to exercise the agent code paths and say nothing about the
real data. Nothing in the agent layer falls back to this module: it is used
only when a caller imports it explicitly. The shape matches the agent-side
output of data.loader.parse_record ({case_id, window_duration_s, raw}).
"""

# Real case IDs are "c_" + 10 hex characters (data/ids.py). "synth" is not hex,
# so a synthetic ID can never collide with a real one.
SYNTHETIC_PREFIX = "c_synth"
CASE_ID = SYNTHETIC_PREFIX + "00001"


def is_synthetic(case_id: str) -> bool:
    return case_id.startswith(SYNTHETIC_PREFIX)


def _samples(values):
    return [{"t_s": i, "value": v} for i, v in enumerate(values)]


def synthetic_agent_case(case_id: str = CASE_ID, *, with_indep: bool = True,
                         with_history: bool = True) -> dict:
    src = {
        "watchdog_direct_observation": {
            "packets_overheard_received": 120,
            "packets_overheard_forwarded": 90,
            "avg_forwarding_delay_ms": 14.0,
            "observed_route_change_count": 1,
            "watchdog_measured_rssi_from_node_dbm_samples": _samples([-70.0, -72.0, -71.0]),
        },
        "other_watchdog_query": {
            "upstream_sent_counter": 120,
            "downstream_received_counter": 88,
            "watchdog_reports": ([{"packets_overheard_received": 60,
                                   "packets_overheard_forwarded": 46}] if with_indep else []),
        },
        "node_or_neighbor_query": {
            "monitored_node_report": {
                "queue_occupancy_percent_samples": _samples([40.0, 45.0, 50.0]),
                "queue_drop_percent": 3.0,
            },
            "reported_link_quality_window": {
                "upstream_to_monitored_rssi_dbm_samples": _samples([-65.0, -66.0, -64.0]),
                "monitored_to_downstream_rssi_dbm_samples": _samples([-84.0, -86.0, -85.0]),
            },
        },
        "protocol_message": {
            "advertised_mobility_window": {
                "speed_samples_mps": _samples([12.0, 13.0, 12.5]),
                "heading_samples_deg": _samples([90.0, 92.0, 91.0]),
            },
        },
    }
    if with_history:
        src["blockchain_read"] = {"historical_reputation_score": 0.8,
                                  "historical_por_summary": "mostly_clean"}
    if not is_synthetic(case_id):
        raise ValueError(f"synthetic case IDs must start with {SYNTHETIC_PREFIX}")
    return {"case_id": case_id, "window_duration_s": 12, "raw": {"raw_sources": src}}


def synthetic_full_evidence(**kwargs) -> dict:
    """prepare_case() output for the synthetic case (same path real cases take)."""
    from echo_iov.agents.workflow import prepare_case
    return prepare_case(synthetic_agent_case(**kwargs))
