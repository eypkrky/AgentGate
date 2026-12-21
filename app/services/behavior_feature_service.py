
from collections import Counter
from datetime import datetime
from sqlalchemy.orm import Session
from app.services.telemetry_service import get_telemetry_for_analysis


def extract_behavior_features(records):
    """
    Telemetry kayıtlarından davranış özellikleri çıkarır.
    """

    total_actions = len(records)

    if total_actions == 0:
        return {
            "total_actions": 0,
            "allow_count": 0,
            "deny_count": 0,
            "deny_rate": 0.0,
            "success_count": 0,
            "failed_count": 0,
            "timeout_count": 0,
            "error_rate": 0.0,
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

    success_count = sum(
        1 for record in records
        if getattr(record, "execution_status", "NOT_EXECUTED") == "SUCCESS"
    )

    failed_count = sum(
        1 for record in records
        if getattr(record, "execution_status", "NOT_EXECUTED") == "FAILED"
    )

    timeout_count = sum(
        1 for record in records
        if getattr(record, "execution_status", "NOT_EXECUTED") == "TIMEOUT"
    )

    action_counts = Counter(
        record.action.strip().lower()
        for record in records
    )

    resource_counts = Counter(
        record.resource.strip().lower()
        for record in records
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

    executed_actions = (
        success_count + failed_count + timeout_count
    )

    error_rate = (
        (failed_count + timeout_count) / executed_actions
        if executed_actions > 0 else 0.0
    )

    return {
        "total_actions": total_actions,
        "allow_count": allow_count,
        "deny_count": deny_count,
        "deny_rate": round(deny_rate, 4),
        "success_count": success_count,
        "failed_count": failed_count,
        "timeout_count": timeout_count,
        "error_rate": round(error_rate, 4),
        "unique_actions": len(action_counts),
        "unique_resources": len(resource_counts),
        "avg_latency_ms": round(avg_latency_ms, 2),
        "action_counts": dict(action_counts),
        "resource_counts": dict(resource_counts)
    }


def analyze_agent_behavior(
    db: Session,
    agent_id: int,
    session_id: str | None = None,
    start_time: datetime | None = None,
    end_time: datetime | None = None
):
    """
    Agent telemetri kayıtlarını getirir ve davranış özelliklerini hesaplar.
    """

    records = get_telemetry_for_analysis(
        db=db,
        agent_id=agent_id,
        session_id=session_id,
        start_time=start_time,
        end_time=end_time
    )

    features = extract_behavior_features(records)

    return features
