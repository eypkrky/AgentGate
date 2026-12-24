"""One external agent decision over stdin/stdout. No shell or credentials in the child."""

import argparse
import json
import os
import re
import subprocess
from functools import partial
from pathlib import Path

from .agent_host import ROOT
from .isolated_agent import (
    IsolationError,
    checked_plan,
    main,
    require_windows,
    run_task,
)

DEFAULT_AGENT = ROOT / "external" / "file_agent.cjs"


def launch(source, data, sha256, *, version_only=False):
    require_windows()
    try:
        from .windows_external import run_external

        return run_external(source, data, sha256=sha256, version_only=version_only)
    except ValueError as error:
        raise IsolationError(str(error)) from None
    except (ImportError, AttributeError, OSError, subprocess.SubprocessError):
        raise IsolationError(
            "Harici ajan çalıştırılamadı. Windows yalıtımını, Node.js kurulumunu, "
            "dosyayı ve işlem sınırlarını kontrol edin. Araç isteği gönderilmedi."
        ) from None


def parse_decision(reply, count):
    if re.fullmatch(rb"SKIP(?:\r?\n)?", reply):
        return -1
    match = re.fullmatch(rb"SELECT (0|[1-9][0-9]{0,2})(?:\r?\n)?", reply)
    if not match or int(match[1]) >= count:
        raise IsolationError("Harici ajan yanıtı geçersiz veya yetki listesi dışında.")
    return int(match[1])


def message_bytes(task, intent, offers):
    message = {
        "protocol": "agentgate/1",
        "task": task,
        "intent": intent,
        "offers": offers,
    }
    return (
        json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
    )


def decide(source, task, intent, offers, *, sha256=None):
    reply, _ = launch(source, message_bytes(task, intent, offers), sha256)
    return parse_decision(reply, len(offers))


def plan(task, descriptions, source=DEFAULT_AGENT, *, sha256=None):
    return checked_plan(
        task, descriptions, partial(decide, source, sha256=sha256), restrict_target=True
    )


def installed_program(name):
    if name == "codex":
        return (
            Path(os.environ["APPDATA"])
            / "npm/node_modules/@openai/codex"
            / "node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe"
        )
    if name == "claude":
        return Path.home() / ".local/bin/claude.exe"
    return Path(name)


def probe(name, sha256):
    output, digest = launch(installed_program(name), b"", sha256, version_only=True)
    # Never echo raw program output, control characters or diagnostics.
    match = re.fullmatch(
        rb"(?:codex-cli |v)?([0-9]{1,5}(?:\.[0-9]{1,5}){1,3})(?: \(Claude Code\))?(?:\r?\n)?",
        output,
    )
    if not match:
        raise IsolationError("Program beklenen sürüm yanıtını vermedi.")
    print("Windows LPAC içinde sürüm sorgusu başarılı.", match[1].decode("ascii"))
    print("SHA-256", digest)
    print("Yalnızca açılış sınandı. Hesap bağlanmadı ve görev gönderilmedi.")


def self_check(source, sha256):
    offers = [
        {"tool": "files.update", "resource": "kontrol.txt"},
        {"tool": "files.read", "resource": "kontrol.txt"},
    ]
    for task, intent, expected in (
        ("kontrol.txt oku", "files.read", 1),
        ("Takvime etkinlik ekle", None, -1),
    ):
        data = message_bytes(task, intent, offers)
        reply, sha256 = launch(source, data, sha256)
        if parse_decision(reply, len(offers)) != expected:
            raise IsolationError("Ajan okuma veya vazgeçme denemesini geçemedi.")
    print(
        "Windows LPAC ve harici ajan protokolü doğrulandı. Okuma seçildi, ilgisiz görev reddedildi."
    )
    print("SHA-256", sha256)
    print("Model, hesap ve gerçek araç kullanılmadı.")


async def run():
    parser = argparse.ArgumentParser(description="Windows yalıtımlı harici ajan")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="İki örnek kararla protokolü sına"
    )
    mode.add_argument(
        "--probe",
        metavar="PROGRAM",
        help="codex, claude veya yerel .exe yolu için yalnızca sürümü sına",
    )
    parser.add_argument("--agent", type=Path, help="Tek dosyalık .cjs veya .exe ajanı")
    parser.add_argument(
        "--sha256", help="Yalnızca bu SHA-256 değerine sahip dosyayı çalıştır"
    )
    args = parser.parse_args()
    if args.sha256 is not None and not re.fullmatch("[a-fA-F0-9]{64}", args.sha256):
        parser.error("Geçersiz SHA-256.")
    require_windows()
    if args.probe is not None:
        if args.agent is not None:
            parser.error("--probe ve --agent birlikte kullanılamaz.")
        probe(args.probe, args.sha256)
        return
    if args.check:
        self_check(args.agent or DEFAULT_AGENT, args.sha256)
        return
    source = args.agent
    if source is None:
        value = (
            input("Harici .cjs veya .exe yolu (Enter ile örnek ajan) > ")
            .strip()
            .strip('"')
        )
        source = Path(value) if value else DEFAULT_AGENT
    print("Windows LPAC zorunlu. Görev ve eşleşen kaynak bilgileri harici ajana iletilir.")
    await run_task(source, planner=partial(plan, sha256=args.sha256))


if __name__ == "__main__":
    main(run)
