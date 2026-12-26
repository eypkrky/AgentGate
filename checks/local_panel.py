"""Isolated TestClient bridge for local_panel.cjs. No listening socket or real profile."""

import base64
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.product import agent_connections, agent_watch, auth, guard_hook, store
from app.product.main import create_app
from app.product.source import Orders

BASE = "http://127.0.0.1:8765"
HEADERS = {"X-AgentGate": "1", "Content-Type": "application/json"}


def probe(client, key):
    """Deliver a different client first, then the selected client."""
    for name in ("claude", "codex"):
        nonce = secrets.token_hex(16)
        proof = guard_hook.signature(key.read_bytes(), "request", name, "file", nonce)
        response = client.post(
            "/v1/local-agents/check",
            headers={"X-Guard": proof},
            json={"client": name, "category": "file", "nonce": nonce},
        )
        response.raise_for_status()
    return {"ok": True}


def dispatch(client, key, message):
    if message.get("probe"):
        return probe(client, key)
    response = client.request(
        message["method"], message["path"], content=message["body"] or ""
    )
    return {
        "status": response.status_code,
        "contentType": response.headers.get("content-type", "application/json"),
        "body": base64.b64encode(response.content).decode("ascii"),
    }


def run(root):
    sessions = store.connect("sqlite:///" + (root / "panel.db").as_posix())
    engine = sessions.kw["bind"]
    try:
        store.migrate(engine)
        with sessions() as db:
            auth.bootstrap(db, "Panel test", "manager", "test-only-password-91")
        app = create_app(sessions, Orders("Panel test", ""))
        key = root / "state" / "guard.key"
        app.state.agent_watch = agent_watch.AgentWatch(
            scan=lambda _: {"Codex": 3, "ChatGPT": 1},
            key_path=key,
            discover=lambda: {
                "Antigravity": ["program"],
                "Claude": ["local", "npm"],
                "Claude Desktop": ["alias"],
                "ChatGPT": ["alias"],
                "Codex": ["npm"],
            },
        )
        targets = {
            name: root / "profiles" / name / "settings.json"
            for name in guard_hook.CLIENTS
        }
        projects = [root / "Proje A", root / "Proje B"]
        for project in projects:
            project.mkdir()
        picks = iter(projects)
        app.state.agent_connections = agent_connections.Connections(
            key, targets=targets, choose=lambda: next(picks, "")
        )
        with TestClient(
            app, base_url=BASE, client=("127.0.0.1", 4587), headers=HEADERS
        ) as client:
            for line in sys.stdin:
                result = dispatch(client, key, json.loads(line))
                print(json.dumps(result), flush=True)
    finally:
        engine.dispose()


if __name__ == "__main__":
    for name in list(os.environ):
        if name.startswith("AGENTGATE_"):
            del os.environ[name]
    with tempfile.TemporaryDirectory(prefix="ag-panel-") as temp:
        run(Path(temp).resolve())
