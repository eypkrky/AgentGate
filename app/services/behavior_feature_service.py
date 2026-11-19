from collections import Counter

def extract_behavior_features(records):
    """
    Telemetry kayirtlarindan davraniş özellikleri çikarir.
    """

    total_actions = len(records)

    if total_actions == 0:
        return{
            "total_actions": 0,
            "allow_count": 0,
            "deny_count": 0,
            "deny_rate": 0.0,
            "unique_actions": 0,
            "unique_resources": 0,
            "avg_latency_ms": 0.0,
            "action_counts": {},
            "resource_counts": {}
        }

    allow_count = sum(
        1 for record in records
        if record.decision == "ALLOW"
    )

    deny_count = sum(
        1 for record in records
        if record.decision == "DENY"
    )

    action_counts = Counter(
        record.action for record in records
    )

    resource_counts = Counter(
        record.resource for record in records
    )

    latencies = [
        record.latency_ms
        for record in records
        if record.latency_ms is not None
    ]

    avg_latency_ms = (
        sum(latencies) / len(latencies)
        if latencies else 0.0
    )

    deny_rate = deny_count / total_actions

    return{
        "total_actions": total_actions,
        "allow_count": allow_count,
        "deny_count": deny_count,
        "deny_rate": round(deny_rate, 4),
        "unique_actions": len(action_counts),
        "unique_resources": len(resource_counts),
        "avg_latency_ms": round(avg_latency_ms, 2),
        "action_counts": dict(action_counts),
        "resource_counts": dict(resource_counts)
    }