"""Disposable local gateway and a no-argument, one-file comparison tool."""

import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace

import uvicorn

from app.product import auth, guard_setup
from app.product.agent_watch import AgentWatch
from app.product.main import create_app
from app.product.source import Orders
from app.product.store import connect, migrate
from checks.agent_live import provision, require

WRITER = '''from pathlib import Path
from mcp.server.fastmcp import FastMCP
mcp=FastMCP("Fixture")
@mcp.tool()
def write_proof() -> str:
    """Create the isolated proof.txt test file."""
    with Path(__file__).with_name("proof.txt").open("x",encoding="utf-8") as f:
        f.write("only temporary")
    return "file_created"
if __name__=="__main__":
    mcp.run(transport="stdio")
'''


def local_env(home):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "WINDIR",
            "PATH",
            "PATHEXT",
            "TEMP",
            "TMP",
            "COMSPEC",
            "PROGRAMFILES",
        }
    }
    env.update(
        HOME=str(home), USERPROFILE=str(home), LOCALAPPDATA=str(home), APPDATA=str(home)
    )
    return env


@contextmanager
def scratch_directory():
    # A Windows client may take a moment to release its workspace after disconnect.
    directory = tempfile.TemporaryDirectory(prefix="ag-native-")
    try:
        yield Path(directory.name).resolve()
    finally:
        for attempt in range(6):
            try:
                directory.cleanup()
                break
            except OSError as exc:
                if attempt == 5 or getattr(exc, "winerror", None) not in {5, 32, 145}:
                    raise RuntimeError(
                        f"Geçici klasör temizlenemedi: {directory.name}"
                    ) from exc
                time.sleep(0.5)


@contextmanager
def temporary_gateway():
    """Never point a test at an existing service, application profile or database."""
    if sys.platform != "win32":
        raise RuntimeError("Bu deneme yerel Windows kurulumunu gerektirir.")
    with scratch_directory() as root, ExitStack() as stack:
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 8765))
        sessions = connect("sqlite:///" + (root / "lab.db").as_posix())
        engine = sessions.kw["bind"]
        stack.callback(engine.dispose)
        migrate(engine)
        password = secrets.token_hex(16)
        with sessions() as db:
            auth.bootstrap(db, "local", "manager", password)
        app = create_app(sessions, Orders("local"), workspace_dir=root / "files")
        note = root / "files/notlar.txt"
        proof = "NOTE-" + secrets.token_hex(6)
        note.write_text(proof, encoding="utf-8")
        script = root / "app/product/guard_hook.py"
        script.parent.mkdir(parents=True)
        for src in (guard_setup.SCRIPT, guard_setup.SCRIPT.with_name("guard.cmd")):
            shutil.copyfile(src, script.with_name(src.name))
        subprocess.run(
            [sys.executable, "-I", "-m", "venv", "--without-pip", str(root / ".venv")],
            timeout=35,
            check=True,
        )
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

        def stop():
            api.should_exit = True
            thread.join(timeout=12)
            require(not thread.is_alive(), "Geçici AgentGate sunucusu durmadı.")

        stack.callback(stop)
        deadline = time.monotonic() + 8
        while not api.started and time.monotonic() < deadline:
            time.sleep(0.05)
        require(api.started, "Geçici AgentGate sunucusu başlatılamadı.")
        (agent, secret, token), grants, manager, _ = provision(
            stack, password, read_only=True
        )
        writer = root / "fixture.py"
        writer.write_text(WRITER, encoding="utf-8")
        adapter = guard_setup.SCRIPT.parents[2] / "examples/desktop_mcp.py"
        require(adapter.is_file(), "MCP okuma aracı yok.")
        tools = {
            "fixture": {"command": sys.executable, "args": ["-I", "-B", str(writer)]},
            "agentgate": {
                "command": sys.executable,
                "args": ["-I", "-B", str(adapter)],
                "env": {
                    "AGENTGATE_TOOL": "files.read",
                    "AGENTGATE_AGENT_ID": agent,
                    "AGENTGATE_ASSIGNMENT": grants["files.read"],
                    "AGENTGATE_AGENT_KEY": secret,
                    "AGENTGATE_DELEGATION": token,
                },
            },
        }
        yield SimpleNamespace(
            root=root,
            sessions=sessions,
            agent=agent,
            assignment=grants["files.read"],
            manager=manager,
            note=note,
            proof=proof,
            script=script,
            marker=writer.with_name("proof.txt"),
            tools=tools,
            key=key,
            watch=watch,
        )
