"""Local agent. Only a verified offer index can leave the guest."""

import argparse
import asyncio
import getpass
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .agent_host import ROOT, available, call, choose, connect_agent

RUNTIME = ROOT / "isolated"
DEFAULT_AGENT = RUNTIME / "agent.js"


class IsolationError(RuntimeError):
    pass


def guest_decision(script, task, intent, offers):
    """One fresh VM per turn. No fallback to native JavaScript."""
    node = shutil.which("node")
    if (
        not node
        or not (
            RUNTIME / "node_modules" / "quickjs-emscripten" / "package.json"
        ).is_file()
    ):
        raise IsolationError("Node ve isolated klasöründeki bağımlılıklar gerekli.")
    if not task or len(task) > 2048 or len(offers) > 256:
        raise IsolationError("Görev veya araç listesi sınırı aşıldı.")
    try:
        if not script.is_file():
            raise IsolationError("Ajan dosyası bulunamadı.")
        with script.open("rb") as source:
            code = source.read(65537)
        if len(code) > 65536:
            raise IsolationError("Ajan dosyası 64 KiB sınırını aşıyor.")
        message = {
            "source": code.decode("utf-8-sig"),
            "input": {"task": task, "intent": intent, "offers": offers},
        }
        process = subprocess.run(
            [node, "--max-old-space-size=64", str(RUNTIME / "worker.cjs")],
            input=json.dumps(message).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=RUNTIME,
            env={k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ},
            timeout=6,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if not re.fullmatch(rb"-1|[0-9]{1,3}", process.stdout):
            raise IsolationError("Geçersiz ajan yanıtı.")
        index = int(process.stdout)
        if index >= len(offers):
            raise IsolationError("Seçim izin verilen araçlar arasında yok.")
        return index
    except (UnicodeError, OSError, subprocess.SubprocessError):
        raise IsolationError(
            "Ajan sınırları aştı veya çalıştırılamadı. İstek gönderilmedi."
        ) from None


def plan(task, descriptions, script=DEFAULT_AGENT):
    if not task or len(task) > 2048 or not descriptions or len(descriptions) > 256:
        return None
    selected = choose(task, descriptions)
    offers = []
    for description in descriptions:
        match = re.fullmatch(r"([a-z.]+) on '([^']+)' .*", description)
        if not match:
            raise IsolationError("Araç açıklaması tanınmadı.")
        offers.append({"tool": match[1], "resource": match[2]})
    intent = selected.split()[0] if selected else None
    index = guest_decision(script, task, intent, offers)
    if index == -1:
        return None
    if descriptions[index] != selected:
        raise IsolationError("Ajan seçimi görev veya yetkiyle uyuşmuyor.")
    return selected


async def execute(session, task, script):
    grants = await available(session)
    selected = await asyncio.to_thread(plan, task, list(grants), script)
    if not selected:
        print("Görevle eşleşen tek bir yetki bulunamadı. İşlem yapılmadı.")
        return
    print("Seçilen araç", selected.split(" (minimum=")[0])
    arguments = {}
    if selected.split()[0] in ("files.create", "files.update"):
        arguments["text"] = input("Onaya sunulacak metin > ")
    grant = grants[selected]
    if (await available(session)).get(selected) != grant:
        raise IsolationError("Yetki değişti. Görevi yeniden değerlendirin.")
    result = await call(session, grant, arguments)
    if result["stage"] == "WAITING":
        print("Ayrı bir inceleyicinin onayı bekleniyor.", result["request"], flush=True)
        request = {"request_id": result["request"]}
        until = time.monotonic() + 240
        while result["stage"] == "WAITING" and time.monotonic() < until:
            await asyncio.sleep(2)
            result = await call(session, "check_request", request)
        if result["stage"] == "READY":
            result = await call(session, "execute_approved", request)
    # Print escaped output only to the local operator. Never feed tool text into a model.
    print(json.dumps(result, ensure_ascii=True))


async def run():
    parser = argparse.ArgumentParser(description="AgentGate yalıtılmış dosya ajanı")
    parser.add_argument("--agent", type=Path, default=DEFAULT_AGENT)
    args = parser.parse_args()
    agent = os.getenv("AGENTGATE_AGENT_ID") or input("Ajan kimliği > ").strip()
    key = os.getenv("AGENTGATE_AGENT_KEY") or getpass.getpass("Ajan anahtarı > ")
    token = os.getenv("AGENTGATE_DELEGATION") or getpass.getpass("Geçici yetki kodu > ")
    task = input("Görev > ").strip()
    async with connect_agent(agent, key, token) as session:
        await execute(session, task, args.agent)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("Kapatıldı.") from None
    except Exception:
        raise SystemExit(
            "İşlem tamamlanamadı. Yerel modeli, bağlantıyı, yetkiyi ve işlem geçmişini kontrol edin."
        ) from None
