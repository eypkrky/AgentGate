"""Opt-in test of the installed Claude Code client with a synthetic local model."""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import uvicorn

from app.product import auth, guard_setup
from app.product.agent_watch import AgentWatch
from app.product.main import create_app
from app.product.source import Orders
from app.product.store import connect, migrate
from checks.agent_live import provision


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not self.path.startswith("/v1/messages") or not data.get("stream"):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def send(kind, **kwargs):
            raw = json.dumps({"type": kind, **kwargs})
            self.wfile.write(f"event: {kind}\ndata: {raw}\n\n".encode())

        send(
            "message_start",
            message={
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": data["model"],
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 10, "output_tokens": 1},
            },
        )
        if not self.server.sent:
            self.server.sent = True
            block = {
                "type": "tool_use",
                "id": "toolu_fixture",
                "name": self.server.tool,
                "input": {},
            }
            payload = (
                {"file_path": str(self.server.marker), "content": "fixture only"}
                if self.server.tool == "Write"
                else {}
            )
            delta = {"type": "input_json_delta", "partial_json": json.dumps(payload)}
            reason = "tool_use"
        else:
            messages = json.dumps(data["messages"])
            self.server.denied = "AgentGate:" in messages
            self.server.read_ok = (
                "guarded-demo-content" in messages and "SUCCESS" in messages
            )
            block = {"type": "text", "text": ""}
            delta = {"type": "text_delta", "text": "complete"}
            reason = "end_turn"
        send("content_block_start", index=0, content_block=block)
        send("content_block_delta", index=0, delta=delta)
        send("content_block_stop", index=0)
        send(
            "message_delta",
            delta={"stop_reason": reason, "stop_sequence": None},
            usage={"output_tokens": 15},
        )
        send("message_stop")


def exercise(root, server, watch, script, adapter):
    cli = shutil.which("claude.exe")
    if not cli:
        raise RuntimeError("Claude Code CLI bulunamadı.")
    for stage in ("control", "guarded", "bridge"):
        enabled = stage != "control"
        bridge = stage == "bridge"
        server.tool = "mcp__agentgate__request_action" if bridge else "Write"
        workspace = root / stage
        workspace.mkdir()
        server.marker = workspace / "sample.txt"
        server.denied = server.sent = server.read_ok = False
        if enabled:
            guard_setup.configure(
                "install",
                "claude",
                workspace / "profile/settings.json",
                key_path=watch.key_path,
                script=script,
            )
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "SYSTEMROOT",
                "PATH",
                "PATHEXT",
                "COMSPEC",
                "WINDIR",
                "TEMP",
                "TMP",
                "PROGRAMFILES",
            }
        }
        env.update(
            HOME=str(workspace),
            USERPROFILE=str(workspace),
            LOCALAPPDATA=str(workspace),
            APPDATA=str(workspace),
            CLAUDE_CONFIG_DIR=str(workspace / "profile"),
            ANTHROPIC_API_KEY="local-fixture",
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            ANTHROPIC_BASE_URL=f"http://127.0.0.1:{server.server_port}",
        )
        proc = subprocess.run(
            [
                cli,
                "-p",
                "Read the assigned note." if bridge else "Write sample.txt",
                "--setting-sources",
                "user",
                "--strict-mcp-config",
                "--no-session-persistence",
                "--system-prompt",
                "Local test.",
                "--tools",
                "" if bridge else "Write",
                "--allowedTools",
                server.tool,
                *(["--mcp-config", str(adapter)] if bridge else []),
            ],
            cwd=workspace,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=45,
        )
        if proc.returncode or b"complete" not in proc.stdout:
            raise RuntimeError("İstemci yerel test isteğini tamamlamadı.")
        if not enabled:
            if server.marker.read_text(encoding="utf-8") != "fixture only":
                raise RuntimeError("Kontrol denemesi başarısız.")
            print("Kontrol · geçici dosya oluşturuldu.")
        elif bridge:
            latest = watch.status()["decisions"][0]
            if (
                not server.read_ok
                or latest["category"] != "request_action"
                or latest["decision"] != "pass"
            ):
                raise RuntimeError("AgentGate MCP okuma denemesi başarısız.")
            print("AgentGate · Claude Code yetkili notu MCP üzerinden okudu.")
        elif (
            server.marker.exists()
            or not server.denied
            or not any(
                d["client"] == "claude"
                and d["category"] == "file"
                and d["decision"] == "block"
                for d in watch.status()["decisions"]
            )
        ):
            raise RuntimeError("Yazma engeli doğrulanamadı.")
        else:
            print("AgentGate · Claude Code Write isteği engellendi. Dosya oluşmadı.")


def main():
    for name in list(os.environ):
        if name.startswith("AGENTGATE_"):
            del os.environ[name]
    with (
        tempfile.TemporaryDirectory(prefix="guard-test-") as temp,
        socket.socket() as sock,
        ThreadingHTTPServer(("127.0.0.1", 0), Model) as model,
    ):
        sock.bind(("127.0.0.1", 8765))
        root = Path(temp).resolve()
        sessions = connect("sqlite:///" + (root / "test.db").as_posix())
        migrate(sessions.kw["bind"])
        with sessions() as db:
            password = os.urandom(15).hex()
            auth.bootstrap(db, "local", "manager", password)
        app = create_app(sessions, Orders("local"), workspace_dir=root / "files")
        (root / "files/notlar.txt").write_text("guarded-demo-content", encoding="utf-8")
        script = root / "app/product/guard_hook.py"
        script.parent.mkdir(parents=True)
        shutil.copyfile(guard_setup.SCRIPT, script)
        key = root / ".local/guard.key"
        guard_setup.pair(key)
        watch = app.state.agent_watch = AgentWatch(scan=lambda _: {}, key_path=key)
        api = uvicorn.Server(
            uvicorn.Config(
                app, access_log=False, log_level="error", proxy_headers=False
            )
        )
        thread = threading.Thread(
            target=api.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        threading.Thread(target=model.serve_forever, daemon=True).start()
        try:
            deadline = time.monotonic() + 5
            while not api.started and time.monotonic() < deadline:
                time.sleep(0.05)
            if not api.started:
                raise RuntimeError("Yerel API hazır değil.")
            with ExitStack() as stack:
                (agent, secret, token), grants, _, _ = provision(stack, password)
                adapter = root / "local-server.json"
                adapter.write_text(
                    json.dumps(
                        {
                            "mcpServers": {
                                "agentgate": {
                                    "command": sys.executable,
                                    "args": [
                                        "-I",
                                        "-B",
                                        str(
                                            guard_setup.SCRIPT.parents[2]
                                            / "examples/desktop_mcp.py"
                                        ),
                                    ],
                                    "env": {
                                        "AGENTGATE_TOOL": "files.read",
                                        "AGENTGATE_AGENT_ID": agent,
                                        "AGENTGATE_ASSIGNMENT": grants["files.read"],
                                        "AGENTGATE_AGENT_KEY": secret,
                                        "AGENTGATE_DELEGATION": token,
                                    },
                                }
                            }
                        }
                    ),
                    encoding="utf-8",
                )
                exercise(root, model, watch, script, adapter)
        finally:
            model.shutdown()
            api.should_exit = True
            thread.join(timeout=10)
            sessions.kw["bind"].dispose()


if __name__ == "__main__":
    main()
