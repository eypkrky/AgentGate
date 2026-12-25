"""Local agent. Only a verified offer index can leave the guest."""

import argparse
import asyncio
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import time
from functools import partial
from pathlib import Path

from .agent_host import ROOT, available, call, choose, connect_agent

RUNTIME = ROOT / "isolated"
DEFAULT_AGENT = RUNTIME / "agent.js"


class IsolationError(RuntimeError):
    pass


def require_windows():
    if os.name != "nt":
        raise IsolationError("Zorunlu işlem yalıtımı için 64 bit Windows gerekiyor.")
    try:
        from .windows_box import run_worker
    except (ImportError, AttributeError, OSError):
        raise IsolationError("Windows AppContainer desteği yüklenemedi.") from None
    return run_worker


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
        result = require_windows()(node, RUNTIME, message)
        if not re.fullmatch(rb"-1|[0-9]{1,3}", result):
            raise IsolationError("Geçersiz ajan yanıtı.")
        index = int(result)
        if index >= len(offers):
            raise IsolationError("Seçim izin verilen araçlar arasında yok.")
        return index
    except (UnicodeError, OSError, subprocess.SubprocessError):
        raise IsolationError(
            "Windows yalıtımı doğrulanamadı veya ajan sınırları aştı. Araç isteği gönderilmedi."
        ) from None


def plan(task, descriptions, script=DEFAULT_AGENT):
    return checked_plan(task, descriptions, partial(guest_decision, script))


def checked_plan(task, descriptions, decide, *, restrict_target=False):
    """Both runtimes return only an index. The host owns the actual grants."""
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
    if restrict_target:
        # An external program cannot enumerate unrelated resources, even if
        # the operator delegated multiple grants. Remap the index locally.
        pairs = list(zip(descriptions, offers, strict=True))
        target = next(
            (offer["resource"] for name, offer in pairs if name == selected), None
        )
        descriptions = [name for name, offer in pairs if offer["resource"] == target]
        offers = [offer for offer in offers if offer["resource"] == target]
    index = decide(task, intent, offers)
    if index == -1:
        return None
    if not 0 <= index < len(descriptions) or descriptions[index] != selected:
        raise IsolationError("Ajan seçimi görev veya yetkiyle uyuşmuyor.")
    return selected


async def execute(session, task, script, *, planner=None):
    grants = await available(session)
    selected = await asyncio.to_thread(planner or plan, task, list(grants), script)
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
    parser.add_argument(
        "--check",
        action="store_true",
        help="Model veya ajan anahtarı olmadan Windows yalıtımını doğrula",
    )
    args = parser.parse_args()
    require_windows()
    if args.check:
        index = guest_decision(
            DEFAULT_AGENT,
            "kontrol.txt oku",
            "files.read",
            [{"tool": "files.read", "resource": "kontrol.txt"}],
        )
        if index != 0:
            raise IsolationError("Deneme kararı doğrulanamadı.")
        print(
            "Windows LPAC doğrulandı. Deneme dosyasına doğrudan erişim ve 127.0.0.1 bağlantısı reddedildi."
        )
        print(
            "Alt süreç yasağı ve QuickJS kararı doğrulandı. AgentGate üzerinden işlem yapılmadı."
        )
        return
    await run_task(args.agent)


async def run_task(script, *, planner=None):
    agent = os.getenv("AGENTGATE_AGENT_ID") or input("Ajan kimliği > ").strip()
    key = os.getenv("AGENTGATE_AGENT_KEY") or getpass.getpass("Ajan anahtarı > ")
    token = os.getenv("AGENTGATE_DELEGATION") or getpass.getpass("Geçici yetki kodu > ")
    task = input("Görev > ").strip()
    async with connect_agent(agent, key, token) as session:
        await execute(session, task, script, planner=planner)


def main(entrypoint):
    for stream in (sys.stdout, sys.stderr):
        if (
            hasattr(stream, "reconfigure")
            and (stream.encoding or "").lower().replace("-", "") != "utf8"
        ):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        asyncio.run(entrypoint())
    except IsolationError as error:
        raise SystemExit(str(error)) from None
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("Kapatıldı.") from None
    except Exception:
        raise SystemExit(
            "İşlem tamamlanamadı. Yerel modeli, bağlantıyı, yetkiyi ve işlem geçmişini kontrol edin."
        ) from None


if __name__ == "__main__":
    main(run)
