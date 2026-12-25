"""Tests for webhooks (SSRF + HMAC delivery), SIEM export, and DB-backed LoginLimiter."""

import hashlib
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_workspace import PASS
from test_workspace import env as env

from app.product import auth
from app.product.store import audit
from app.product.webhooks import validate_webhook_url


def test_webhook_url_ssrf_protection(monkeypatch):
    monkeypatch.delenv("AGENTGATE_ALLOW_LOCAL_WEBHOOKS", raising=False)
    for bad in (
        "http://example.com/hook",
        "https://user:pass@example.com/hook",
        "https://127.0.0.1:8443/hook",
        "http://127.0.0.1:8080/hook",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.5/hook",
        "https://metadata.google.internal/hook",
        "https://service.local/hook",
    ):
        with pytest.raises(ValueError):
            validate_webhook_url(bad)

    assert validate_webhook_url("https://hooks.slack.com/services/T/B/X") == (
        "https://hooks.slack.com/services/T/B/X"
    )
    monkeypatch.setenv("AGENTGATE_ALLOW_LOCAL_WEBHOOKS", "1")
    assert validate_webhook_url("http://127.0.0.1:9999/hook") == "http://127.0.0.1:9999/hook"


def test_webhook_hmac_test_and_post_commit_dispatch(env, monkeypatch):
    monkeypatch.setenv("AGENTGATE_ALLOW_LOCAL_WEBHOOKS", "1")
    received: list[tuple[str | None, bytes]] = []
    ready = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            received.append((self.headers.get("X-AgentGate-Signature"), body))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
            if len(received) >= 2:
                ready.set()

        def log_message(self, _fmt, *_args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        secret = "webhook-signing-secret-123"
        url = f"http://127.0.0.1:{port}/hook"
        assert env.staff.get("/v1/webhooks").status_code == 403
        created = env.admin.post(
            "/v1/webhooks",
            json={
                "name": "Local Receiver",
                "url": url,
                "secret": secret,
                "events": ["FIREWALL_BLOCK"],
                "enabled": True,
            },
        )
        assert created.status_code == 200, created.text
        body = created.json()
        assert body["has_secret"] is True
        assert "secret" not in body
        wid = body["id"]

        # Synchronous test ping.
        ping = env.admin.post(f"/v1/webhooks/{wid}/test", json={})
        assert ping.status_code == 200, ping.text
        assert ping.json()["ok"] is True

        # Rolled-back transaction must NOT dispatch.
        with env.sessions() as db:
            audit(db, "system", "FIREWALL_BLOCK", "rollback-ref", code="ROLLBACK_TEST")
            db.rollback()

        # Committed FIREWALL_BLOCK event MUST dispatch asynchronously.
        with env.sessions() as db:
            audit(db, "system", "FIREWALL_BLOCK", "commit-ref", code="DLP_BLOCKED")
            db.commit()

        assert ready.wait(timeout=5.0), f"Expected 2 webhook calls, got {len(received)}"
        time.sleep(0.1)
        assert len(received) == 2

        for sig, raw in received:
            expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
            assert sig == expected
            parsed = json.loads(raw)
            assert parsed["schema"] == "agentgate.webhook.v1"

        events = [json.loads(raw)["event"] for _, raw in received]
        assert events == ["WEBHOOK_TEST", "FIREWALL_BLOCK"]
        assert json.loads(received[1][1])["ref"] == "commit-ref"
    finally:
        server.shutdown()
        server.server_close()


def test_siem_audit_export_jsonl_and_cef(env):
    reviewer = env.create("rev_siem", "reviewer")[1]
    auditor = env.create("aud_siem", "auditor")[1]
    assert env.staff.get("/v1/audit/export?format=jsonl").status_code == 403
    assert reviewer.get("/v1/audit/export?format=cef").status_code == 403

    for client in (env.admin, auditor):
        jsonl = client.get("/v1/audit/export?format=jsonl&limit=50")
        assert jsonl.status_code == 200
        assert "ndjson" in jsonl.headers["content-type"]
        rows = [json.loads(line) for line in jsonl.text.strip().splitlines()]
        assert len(rows) >= 1
        assert {"id", "created", "actor", "kind", "ref", "detail"} <= set(rows[0])

        cef = client.get("/v1/audit/export?format=cef&limit=50")
        assert cef.status_code == 200
        lines = cef.text.strip().splitlines()
        assert len(lines) >= 1
        assert lines[0].startswith("CEF:0|AgentGate|AI-Firewall|0.6|")


def test_db_backed_login_limiter_shares_state_across_instances(env):
    worker_a = auth.LoginLimiter(per_user=2, per_ip=10, total=100)
    worker_b = auth.LoginLimiter(per_user=2, per_ip=10, total=100)
    with env.sessions() as db:
        worker_a.check(user="shared_user", ip="10.0.1.1", db=db)
        worker_b.check(user="shared_user", ip="10.0.1.2", db=db)
        with pytest.raises(Exception) as exc:
            worker_a.check(user="shared_user", ip="10.0.1.3", db=db)
        assert exc.value.status_code == 429

    # Failed HTTP 401 logins must persist across requests in DB and trigger 429.
    for _ in range(10):
        res = env.browser().post(
            "/v1/login", json={"name": "persist_victim", "password": "wrong-password-1"}
        )
        assert res.status_code == 401
    blocked = env.browser().post(
        "/v1/login", json={"name": "persist_victim", "password": "wrong-password-2"}
    )
    assert blocked.status_code == 429
    # Unrelated valid admin login still works.
    ok = env.browser().post("/v1/login", json={"name": "manager", "password": PASS})
    assert ok.status_code == 200
