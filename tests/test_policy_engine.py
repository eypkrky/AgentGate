from app.core.policy_engine import evaluate_policy

def test_admin_can_delete_reports():
    result = evaluate_policy("admin", "delete", "reports")
    assert result["decision"] == "ALLOW"

def test_viewer_can_read_reports():
    result = evaluate_policy("viewer", "read", "reports")
    assert result["decision"] == "ALLOW"

def test_viewer_cannot_delete_reports():
    result = evaluate_policy("viewer", "delete", "reports")
    assert result["decision"] == "DENY"

def test_unknown_resource_is_denied():
    result = evaluate_policy("viewer", "read", "payments")
    assert result["decision"] == "DENY"