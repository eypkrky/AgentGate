"""Declarative firewall policy engine tests."""

import secrets

import pytest
from test_workspace import env as env

from app.product.desktop import text_reader, text_updater
from app.product.firewall import is_sensitive_resource
from app.product.tools import Registry, order_tool


@pytest.fixture
def fw_env(env, tmp_path):
    env.folder = tmp_path / "workspace"
    env.app.state.registry = Registry(
        [
            order_tool(lambda: env.app.state.source),
            text_reader(env.folder),
            text_updater(env.folder),
        ]
    )
    (env.folder / "notlar.txt").write_text("Güvenli not.", encoding="utf-8")
    (env.folder / "secret_key.md").write_text("should never be read", encoding="utf-8")
    return env


def _grant(env, tool, resource):
    r = env.admin.post(
        "/v1/grants", json={"agent": env.agent, "tool": tool, "resource": resource}
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _req(env, tool, grant_id, **extra):
    return env.staff.post(
        "/v1/requests",
        headers={"Idempotency-Key": secrets.token_hex(16)},
        json={"agent": env.agent, "assignment": grant_id, "tool": tool, **extra},
    )


def test_builtin_sensitive_path_guardrails(fw_env):
    for name in (".env", "app.env.prod", "server.pem", "id_rsa.txt", "secret_key.md"):
        assert is_sensitive_resource("files.read", name) is not None
    assert is_sensitive_resource("files.read", "notlar.txt") is None

    gid = _grant(fw_env, "files.read", "secret_key.md")
    res = _req(fw_env, "files.read", gid)
    assert res.status_code == 403
    assert res.json()["decision"] == "BLOCK"
    assert res.json()["code"] == "FIREWALL_SENSITIVE_PATH"
    assert "should never be read" not in res.text


def test_custom_rules_monotonic_and_crud(fw_env):
    e = fw_env
    # Try adding an ALLOW rule targeting files.update — must NEVER downgrade APPROVAL minimum!
    allow_rule = e.admin.post(
        "/v1/firewall/rules",
        json={
            "name": "Try relax update",
            "priority": 10,
            "tool_pattern": "files.update",
            "resource_pattern": "*",
            "action": "ALLOW",
            "dlp_mode": "MONITOR",
        },
    )
    assert allow_rule.status_code == 200
    gid_update = _grant(e, "files.update", "notlar.txt")
    res = _req(e, "files.update", gid_update, arguments={"text": "Yeni metin."})
    assert res.status_code == 202
    assert res.json()["decision"] == "APPROVAL"

    # Dry-run evaluation confirms monotonic floor
    sim = e.admin.post(
        "/v1/firewall/evaluate",
        json={"tool": "files.update", "resource": "notlar.txt"},
    ).json()
    assert sim["decision"] == "APPROVAL"
    assert sim["tool_minimum"] == "APPROVAL"

    # Add a restrictive BLOCK rule on files.read for notlar.txt
    block_rule = e.admin.post(
        "/v1/firewall/rules",
        json={
            "name": "Block notes read",
            "priority": 20,
            "tool_pattern": "files.read",
            "resource_pattern": "notlar.txt",
            "action": "BLOCK",
            "dlp_mode": "BLOCK",
        },
    )
    assert block_rule.status_code == 200
    rule_id = block_rule.json()["id"]
    gid_read = _grant(e, "files.read", "notlar.txt")
    blocked = _req(e, "files.read", gid_read)
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "FIREWALL_RULE"

    # Disable rule -> read works again!
    assert (
        e.admin.post(
            f"/v1/firewall/rules/{rule_id}/toggle", json={"enabled": False}
        ).status_code
        == 200
    )
    ok = _req(e, "files.read", gid_read)
    assert ok.status_code == 200
    assert ok.json()["result"]["text"] == "Güvenli not."

    # Support users cannot manage firewall rules
    assert e.staff.get("/v1/firewall/rules").status_code == 403
    assert (
        e.staff.post(f"/v1/firewall/rules/{rule_id}/delete", json={}).status_code == 403
    )

    # Delete rule
    assert (
        e.admin.post(f"/v1/firewall/rules/{rule_id}/delete", json={}).status_code == 200
    )
    assert all(
        r["id"] != rule_id for r in e.admin.get("/v1/firewall/rules").json()["rules"]
    )


def test_firewall_rule_export_and_atomic_import(fw_env):
    e = fw_env
    e.admin.post(
        "/v1/firewall/rules",
        json={
            "name": "Initial rule",
            "priority": 50,
            "tool_pattern": "files.read",
            "resource_pattern": "draft*.txt",
            "action": "MONITOR",
            "dlp_mode": "REDACT",
        },
    )
    exported = e.admin.get("/v1/firewall/export")
    assert exported.status_code == 200
    assert "attachment" in exported.headers["content-disposition"]
    bundle = exported.json()
    assert bundle["schema"] == "agentgate.firewall.v1"
    assert len(bundle["rules"]) == 1

    # Non-admin cannot import
    assert e.staff.post("/v1/firewall/import", json=bundle).status_code == 403

    # Bad pattern rejected atomically without mutating existing rules
    bad_bundle = {
        "schema": "agentgate.firewall.v1",
        "mode": "replace",
        "rules": [
            {
                "name": "Bad rule",
                "tool_pattern": "a*b*c*d*e*f*g*h*i*",
                "resource_pattern": "*",
                "action": "BLOCK",
            }
        ],
    }
    assert e.admin.post("/v1/firewall/import", json=bad_bundle).status_code == 422
    assert len(e.admin.get("/v1/firewall/rules").json()["rules"]) == 1

    # Merge adds a new rule and updates existing by name
    merge_bundle = {
        "schema": "agentgate.firewall.v1",
        "mode": "merge",
        "rules": [
            {
                "name": "Initial rule",
                "priority": 10,
                "tool_pattern": "files.read",
                "resource_pattern": "draft*.txt",
                "action": "APPROVAL",
                "dlp_mode": "BLOCK",
            },
            {
                "name": "Second rule",
                "priority": 20,
                "tool_pattern": "mcp_*",
                "resource_pattern": "*",
                "action": "MONITOR",
                "dlp_mode": "REDACT",
            },
        ],
    }
    res = e.admin.post("/v1/firewall/import", json=merge_bundle)
    assert res.status_code == 200 and res.json()["imported"] == 2
    rules = {r["name"]: r for r in e.admin.get("/v1/firewall/rules").json()["rules"]}
    assert set(rules) == {"Initial rule", "Second rule"}
    assert rules["Initial rule"]["action"] == "APPROVAL"

    # Replace wipes old rules cleanly
    replace_bundle = {
        "schema": "agentgate.firewall.v1",
        "mode": "replace",
        "rules": [
            {
                "name": "Only rule",
                "priority": 1,
                "tool_pattern": "*",
                "resource_pattern": "*",
                "action": "MONITOR",
                "dlp_mode": "REDACT",
            }
        ],
    }
    assert e.admin.post("/v1/firewall/import", json=replace_bundle).status_code == 200
    assert [r["name"] for r in e.admin.get("/v1/firewall/rules").json()["rules"]] == [
        "Only rule"
    ]

    # Dry-run simulator reports SSRF URL violations
    sim = e.admin.post(
        "/v1/firewall/evaluate",
        json={
            "tool": "mcp_hook.send",
            "resource": "default",
            "sample_text": "http://169.254.169.254/latest/meta-data/",
        },
    ).json()
    assert sim["decision"] == "BLOCK"
    assert "SSRF_INTERNAL_HOST" in sim["url_violations"]


def test_simulator_and_gateway_share_input_controls(fw_env):
    from test_inspector_dlp_taint import FAKE_AWS, VALID_IBAN

    e = fw_env
    gid = _grant(e, "files.update", "notlar.txt")
    for text in ("Export " + FAKE_AWS, "Yeni metin", VALID_IBAN, "http://localhost/"):
        simulation = e.admin.post(
            "/v1/firewall/evaluate",
            json={
                "tool": "files.update",
                "resource": "notlar.txt",
                "sample_text": text,
                "agent_id": e.agent,
            },
        ).json()
        actual = _req(e, "files.update", gid, arguments={"text": text}).json()
        assert simulation["decision"] == actual["decision"]
    assert (e.folder / "notlar.txt").read_text(encoding="utf-8") == "Güvenli not."


def test_simulator_context_and_agent_scope(fw_env):
    e = fw_env
    data = {"tool": "files.update", "resource": "notlar.txt"}

    def simulate(**extra):
        return e.admin.post("/v1/firewall/evaluate", json={**data, **extra}).json()

    assert simulate(tainted=True)["decision"] == "APPROVAL"
    result = simulate(severity="INJECTION_SUSPECT")
    assert result["decision"] == "BLOCK" and result["code"] == "TAINT_INJECTION_BLOCK"
    assert (
        e.admin.post(
            "/v1/firewall/rules",
            json={"name": "One agent", "agent_id": e.agent, "action": "BLOCK"},
        ).status_code
        == 200
    )
    assert simulate()["decision"] == "APPROVAL"
    assert simulate(agent_id=e.agent)["decision"] == "BLOCK"
    assert simulate(tool="files.read", review=True)["decision"] == "APPROVAL"
    assert simulate(tool="unknown.action")["decision"] == "BLOCK"
