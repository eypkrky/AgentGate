from types import SimpleNamespace

from app.services.behavior_feature_service import(
    extract_behavior_features
)

def create_record(action, resource, decision, latency_ms):
    return SimpleNamespace(
        action = action,
        resource = resource,
        decision = decision,
        latency_ms = latency_ms
    )

def test_extract_behavior_features():
    records = [
        create_record("read", "reports", "ALLOW", 10.0),
        create_record("read", "reports", "ALLOW", 20.0),
        create_record("delete", "reports", "DENY", 30.0),
        create_record("read", "payments", "ALLOW", 40.0)
    ]

    result = extract_behavior_features(records)

    assert result["total_actions"] == 4
    assert result["allow_count"] == 3
    assert result["deny_count"] == 1
    assert result["deny_rate"] == 0.25
    assert result["unique_actions"] == 2
    assert result["unique_resources"] == 2
    assert result["avg_latency_ms"] == 25.0

    assert result["action_counts"] == {
        "read": 3,
        "delete": 1
    }

    assert result["resource_counts"] == {
            "reports": 3,
            "payments": 1
        }

def test_extract_behavior_features_empty_records():
    result = extract_behavior_features([])

    assert result["total_actions"] == 0
    assert result["allow_count"] == 0
    assert result["deny_count"] == 0
    assert result["deny_rate"] == 0.0
    assert result["unique_actions"] == 0
    assert result["unique_resources"] == 0
    assert result["avg_latency_ms"] == 0.0
    assert result["action_counts"] == {}
    assert result["resource_counts"] == {}

def test_extract_behavior_features_without_latency():
    records = [
        create_record("read", "reports", "ALLOW", None),
        create_record("delete", "reports", "DENY", None)
    ]

    result = extract_behavior_features(records)

    assert result["avg_latency_ms"] == 0.0
    assert result["total_actions"] == 2


def test_error_rate_with_success_failed_and_timeout():
    records = [
        create_record("read", "reports", "ALLOW", 10.0),
        create_record("read", "reports", "ALLOW", 20.0),
        create_record("create", "reports", "ALLOW", 30.0),
        create_record("delete", "reports", "ALLOW", 40.0),
    ]

    # Test kayıtlarının yürütme durumlarını belirle.
    records[0].execution_status = "SUCCESS"
    records[1].execution_status = "SUCCESS"
    records[2].execution_status = "FAILED"
    records[3].execution_status = "TIMEOUT"

    result = extract_behavior_features(records)

    assert result["success_count"] == 2
    assert result["failed_count"] == 1
    assert result["timeout_count"] == 1
    assert result["error_rate"] == 0.5


def test_error_rate_excludes_not_executed_records():
    records = [
        create_record("read", "reports", "ALLOW", 10.0),
        create_record("create", "reports", "ALLOW", 20.0),
        create_record("delete", "reports", "DENY", 30.0),
    ]

    records[0].execution_status = "SUCCESS"
    records[1].execution_status = "FAILED"
    records[2].execution_status = "NOT_EXECUTED"

    result = extract_behavior_features(records)

    assert result["success_count"] == 1
    assert result["failed_count"] == 1
    assert result["timeout_count"] == 0
    assert result["error_rate"] == 0.5

def test_error_rate_is_zero_when_no_action_was_executed():
    records = [
        create_record("read", "reports", "ALLOW", 10.0),
        create_record("delete", "reports", "DENY", 20.0),
    ]

    records[0].execution_status = "NOT_EXECUTED"
    records[1].execution_status = "NOT_EXECUTED"

    result = extract_behavior_features(records)

    assert result["success_count"] == 0
    assert result["failed_count"] == 0
    assert result["timeout_count"] == 0
    assert result["error_rate"] == 0.0
