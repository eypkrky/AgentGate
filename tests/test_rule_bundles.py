"""Rules survive export, validation errors and large round trips."""

from test_workspace import env as env

ROOT = "/v1/firewall/"
SCHEMA = "agentgate.firewall.v1"


def test_invalid_replace_preserves_all_rules(env):
    admin = env.admin
    rule = {"name": "Keep this rule", "action": "BLOCK"}
    assert admin.post(ROOT + "rules", json=rule).status_code == 200
    initial = admin.get(ROOT + "rules").json()
    for bad in (
        {"schema": SCHEMA, "rules": []},
        {"schema": SCHEMA},
        {"note": "not a bundle"},
        {"rules": [rule]},
        {"schema": SCHEMA, "rules": [rule, rule]},
        {"schema": SCHEMA, "rules": [rule], "surprise": True},
        {"schema": "wrong", "rules": [rule]},
    ):
        response = admin.post(ROOT + "import", json={**bad, "mode": "replace"})
        assert response.status_code == 422, bad
        assert admin.get(ROOT + "rules").json() == initial


def test_large_export_round_trip_preserves_agent(env):
    admin = env.admin
    for start in (0, 100, 200):
        rules = [
            {
                "name": f"Rule {i}",
                "priority": i + 1,
                "agent_id": env.agent,
                "action": "BLOCK",
                "tool_pattern": "files.*",
                "enabled": i % 2 == 0,
            }
            for i in range(start, start + 100)
        ]
        assert (
            admin.post(
                ROOT + "import", json={"schema": SCHEMA, "rules": rules}
            ).status_code
            == 200
        )
    bundle = admin.get(ROOT + "export").json()
    assert len(bundle["rules"]) == 300
    assert all(r["agent_id"] == env.agent for r in bundle["rules"])
    assert (
        admin.post(ROOT + "import", json={**bundle, "mode": "replace"}).status_code
        == 200
    )
    assert admin.get(ROOT + "export").json()["rules"] == bundle["rules"]
    assert len(admin.get(ROOT + "rules").json()["rules"]) == 300


def test_evaluate_supports_full_unicode_sample(env):
    for sample in ("a" * 9000, "💡" * 65536):
        response = env.admin.post(
            ROOT + "evaluate", json={"tool": "files.read", "sample_text": sample}
        )
        assert response.status_code == 200, response.text
    assert (
        env.admin.post(
            ROOT + "evaluate", json={"tool": "files.read", "sample_text": "x" * 65537}
        ).status_code
        == 422
    )
