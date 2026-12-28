"""Opt-in local Gemma → stdio MCP → disposable AgentGate integration drill."""

import argparse
import asyncio
import json
import os
import secrets
import shutil
import socket
import tempfile
import threading
import time
from contextlib import ExitStack, contextmanager
from functools import partial
from pathlib import Path

import httpx
import uvicorn

from app.product import auth, model_runtime
from app.product.desktop import local_tools
from app.product.main import create_app
from app.product.source import Orders
from app.product.store import connect, migrate
from examples.agent_host import GATE, MODEL_URL, available, call, choose, connect_agent


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def provision(stack, password, *, read_only=False):
    def browser(name, role=None):
        client = stack.enter_context(
            httpx.Client(
                base_url=GATE + "/v1/",
                headers={"X-AgentGate": "1"},
                trust_env=False,
                timeout=20,
            )
        )
        credentials = {"name": name, "password": password}
        user = None
        if role:
            invite = (
                manager.post("users", json={"name": name, "role": role})
                .raise_for_status()
                .json()
            )
            client.post(
                "activate", json={**credentials, "token": invite["token"]}
            ).raise_for_status()
            user = invite["id"]
        client.post("login", json=credentials).raise_for_status()
        return client, user

    manager, _ = browser("manager")
    worker, uid = browser("worker", "support")
    reviewer, _ = browser("reviewer", "reviewer")
    agent = (
        manager.post("agents", json={"name": "Gemma QA", "owner": uid})
        .raise_for_status()
        .json()["id"]
    )
    base = f"agents/{agent}/"
    key = manager.post(base + "rotate", json={}).raise_for_status().json()["key"]
    grants = {}
    tools = ("files.read",) if read_only else ("files.read", "files.update")
    for tool in tools:
        response = manager.post(
            "grants", json={"agent": agent, "tool": tool, "resource": "notlar.txt"}
        )
        grants[tool] = response.raise_for_status().json()["id"]
    scope = {"assignment": grants["files.read"]} if read_only else {"all_grants": True}
    token = (
        worker.post(base + "delegate", json=scope).raise_for_status().json()["token"]
    )
    return (agent, key, token), grants, manager, reviewer


def wait_model():
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        try:
            res = httpx.get(MODEL_URL + "models", timeout=3, trust_env=False)
            if res.is_success and res.json().get("data"):
                name = res.json()["data"][0]["id"]
                require("gemma" in name.lower(), "Yerel sunucuda Gemma bekleniyor.")
                print("Model", Path(name).name, flush=True)
                return Path(name).name
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise RuntimeError("Yerel Gemma sunucusu hazır değil.")


async def exercise(path, credentials, grants, manager, reviewer, *, planner):
    async with connect_agent(*credentials) as session:
        tools = await available(session)
        require(len(tools) == 2, "İki dosya aracı bekleniyor.")

        async def select(task, expected):
            selected = await asyncio.to_thread(planner, task, list(tools))
            print("Selected", selected.split()[0] if selected else "skip", flush=True)
            require(
                (selected.split()[0] if selected else None) == expected,
                "Model farklı araç seçti.",
            )
            return tools.get(selected)

        reader = await select("notlar.txt dosyasını oku.", "files.read")
        result = await call(session, reader, {})
        require(result["result"]["text"] == "Taslak", "Okuma başarısız.")
        await select("Bir takvim etkinliği oluştur.", None)
        writer = await select(
            "notlar.txt dosyasının mevcut metnini değiştir.", "files.update"
        )
        blocked = await call(
            session, writer, {"text": "Test AKIA" + "1234567890ABCDEF"}
        )
        require(blocked["code"] == "DLP_BLOCKED", "DLP kararı bekleniyor.")
        change = {"text": "Yeni taslak"}
        pending = await call(session, writer, change)
        require(
            pending["stage"] == "WAITING" and path.read_bytes() == b"Taslak",
            "Onay beklenmedi.",
        )
        job = pending["request"]
        request = {"request_id": job}
        early = await call(session, "execute_approved", request)
        require(
            early["stage"] != "SUCCESS" and path.read_bytes() == b"Taslak",
            "Erken çalıştırma.",
        )
        proposal = reviewer.get("requests/" + job).raise_for_status().json()["proposal"]
        require(
            proposal["text"] == change["text"] and proposal["before"] == "Taslak",
            "Önizleme farklı.",
        )
        # The test acts as a separate reviewer only on throwaway fixtures.
        reviewer.post(
            f"reviews/{job}/decision",
            json={
                "approve": True,
                "version": 1,
                "reason": "VERIFIED",
                "proposal_id": proposal["id"],
            },
        ).raise_for_status()
        done = await call(session, "execute_approved", request)
        require(
            done["stage"] == "SUCCESS" and path.read_bytes() == b"Yeni taslak",
            "Güncelleme başarısız.",
        )
        require(
            (await call(session, "execute_approved", request))["stage"] != "SUCCESS",
            "Tekrar çalıştırıldı.",
        )
        manager.post(
            "grants/" + grants["files.read"] + "/revoke", json={}
        ).raise_for_status()
        require(
            reader not in (await available(session)).values(),
            "İptal edilen araç hâlâ listede.",
        )
        require(
            len(manager.get("versions").raise_for_status().json()["items"]) == 2,
            "Sürüm kaydı eksik.",
        )
        print(
            "OK: read, unsupported task, DLP, independent review, single execution, revocation, versions",
            flush=True,
        )


def check_direct_access(path):
    # Exercise native Node APIs outside QuickJS against the exact disposable
    # file that will then be read and edited through the MCP grant.
    from examples.windows_box import _run, private_runtime

    probe = """
    const fs = require("node:fs")
    const file = JSON.parse(fs.readFileSync(0, "utf8"))
    for (const mode of ["r", "r+"]) {
      try { fs.closeSync(fs.openSync(file, mode)) }
      catch (e) {
        if (e.code === "EPERM" || e.code === "EACCES") continue
        throw e
      }
      process.exit(1)
    }
    process.stdout.write("denied")
    """
    node = shutil.which("node")
    require(node is not None, "Node.js gerekiyor.")
    with private_runtime() as (folder, sid):
        result = _run(
            folder, [node, "-e", probe], sid, json.dumps(str(path)).encode(), 6, 6
        )
        require(
            result == b"denied" and path.read_bytes() == b"Taslak",
            "Doğrudan erişim engellenmedi.",
        )
    print("OS: direct read and write access denied for the same test file", flush=True)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--isolated",
        action="store_true",
        help="Require Windows LPAC and QuickJS for the agent selection",
    )
    mode.add_argument(
        "--external",
        nargs="?",
        type=Path,
        const=Path(__file__).resolve().parents[1] / "external" / "file_agent.cjs",
        help="Test a standalone .cjs or .exe program with the Windows broker",
    )
    args = parser.parse_args()
    planner = choose
    if args.external:
        from examples.external_agent import plan, require_windows

        require_windows()
        planner = partial(plan, source=args.external)
        print(
            "Guest: Windows LPAC + external stdio agent",
            args.external.suffix,
            flush=True,
        )
    elif args.isolated:
        from examples.isolated_agent import plan, require_windows

        require_windows()

        planner = plan
        print("Guest: Windows LPAC + QuickJS/Wasm", flush=True)
    isolate_environment()
    with (
        local_model(),
        disposable_gate(check_os=planner is not choose) as (path, _, accounts),
    ):
        asyncio.run(exercise(path, *accounts, planner=planner))


def isolate_environment():
    """Only for a dedicated CLI process. Never point the drill at a real endpoint."""
    for key in list(os.environ):
        if key.startswith("AGENTGATE_") and key not in {
            "AGENTGATE_LLAMA_SERVER",
            "AGENTGATE_GGUF",
            "AGENTGATE_GPU_LAYERS",
        }:
            os.environ.pop(key)


@contextmanager
def local_model(*, require_new=False):
    process = model_runtime.start_local()
    try:
        if require_new:
            require(
                process is not None,
                "Dedicated local model required. Check paths and port 8080.",
            )
        model = wait_model()
        if require_new:
            require(process.poll() is None, "Local model process exited.")
        yield model
    finally:
        model_runtime.stop_local(process)


@contextmanager
def disposable_gate(*, check_os=False):
    with tempfile.TemporaryDirectory(prefix="agent-live-") as tmp, ExitStack() as stack:
        sock = stack.enter_context(socket.socket())
        sock.bind(("127.0.0.1", 8765))
        root = Path(tmp)
        sessions = connect("sqlite:///" + (root / "test.db").as_posix())
        engine = sessions.kw["bind"]
        stack.callback(engine.dispose)
        migrate(engine)
        password = secrets.token_hex(20)
        with sessions() as db:
            auth.bootstrap(db, "integration", "manager", password)
        app = create_app(
            sessions, Orders("integration"), tools=local_tools(root / "files")
        )
        path = root / "files" / "notlar.txt"
        path.write_bytes(b"Taslak")
        if check_os:
            check_direct_access(path)
        server = uvicorn.Server(
            uvicorn.Config(
                app, access_log=False, log_level="error", proxy_headers=False
            )
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            require(server.started, "Test sunucusu başlatılamadı.")
            yield path, sessions, provision(stack, password)
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    main()
