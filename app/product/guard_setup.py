"""Explicit, reversible PreToolUse setup. Never overwrite an existing configuration."""

import argparse
import json
import os
import re
import secrets
import sys
from pathlib import Path

from . import guard_hook as hook

SCRIPT = Path(hook.__file__).resolve()
PROJECTS = {
    "claude": ".claude/settings.local.json",
    "codex": ".codex/hooks.json",
    "antigravity": ".agents/hooks.json",
}


def target(client, project=None):
    if project:
        root = Path(project).resolve(strict=True)
        path = root / PROJECTS[client]
        if not root.is_dir() or path.parent.resolve() != path.parent:
            raise ValueError("Proje ayar dizini bir bağlantı olamaz.")
        return path
    home = Path.home()
    if client == "claude":
        return (
            Path(os.getenv("CLAUDE_CONFIG_DIR") or home / ".claude") / "settings.json"
        )
    if client == "codex":
        return Path(os.getenv("CODEX_HOME") or home / ".codex") / "hooks.json"
    return home / ".gemini/config/hooks.json"


def definition(client, script=SCRIPT):
    python = str(Path(sys.executable).absolute())
    args = ["-I", "-S", "-B", str(script), client]
    if client == "claude":
        handler = {
            "type": "command",
            "command": python,
            "args": args,
            "timeout": 8,
            "onFailure": "block",
        }
        return {"hooks": {"PreToolUse": [{"hooks": [handler]}]}}
    if client in ("codex", "antigravity"):
        command = windows_command(client, script)
        handler = {"type": "command", "command": command, "timeout": 8}
        if client == "antigravity":
            return {
                "agentgate": {
                    "enabled": True,
                    "PreToolUse": [{"matcher": ".*", "hooks": [handler]}],
                }
            }
        return {"hooks": {"PreToolUse": [{"hooks": [handler]}]}}
    raise ValueError("Desteklenmeyen istemci.")


def windows_command(client, script):
    # Use a fixed command and absolute paths. Never interpolate data from a tool call.
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
    if not re.fullmatch(r"[\w.:/\\-]+", str(system)):
        raise ValueError("Windows komut yolu desteklenmiyor.")
    runner = Path(script).with_name("guard.cmd")
    if not re.fullmatch(r"[\w .:/\\-]+", str(runner)):
        raise ValueError("AgentGate yolunda desteklenmeyen karakter var.")
    return f'{system} /d /c call "{runner}" {client}'


def pair(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.parent.resolve() != path.parent:
        raise ValueError("Eşleştirme dosyası bir bağlantıda saklanamaz.")
    try:
        with path.open("xb") as stream:
            stream.write(secrets.token_bytes(32))
    except FileExistsError:
        hook.read_key(path)


def configure(action, client, path, *, key_path=hook.KEY_FILE, script=SCRIPT):
    spec = definition(client, script)
    content = (json.dumps(spec, ensure_ascii=False, indent=2) + "\n").encode()
    if action == "show":
        return content.decode()
    if path.is_symlink():
        raise ValueError("Bağlantı olan ayar dosyası kullanılamaz.")
    current = None
    if path.exists():
        with path.open("rb") as stream:
            current = stream.read(len(content) + 1)
    if action == "status":
        if current is None:
            return "Ayar dosyası yok."
        if current != content:
            return "Farklı ayarlar var. Bağlantı doğrulanamadı."
        try:
            hook.read_key(key_path)
        except (OSError, ValueError):
            return "Tanım mevcut. Eşleştirme anahtarı eksik veya okunamadı."
        return "Tanım mevcut. İstemcinin çalıştırdığını panelde doğrulayın."
    if action == "remove":
        if current != content:
            raise ValueError(
                "Yalnızca değiştirilmemiş AgentGate dosyası kaldırılabilir."
            )
        path.unlink()
        return "AgentGate tanımı kaldırıldı. İstemciyi yeniden başlatın."
    if action != "install":
        raise ValueError("Geçersiz işlem.")
    if current is not None and current != content:
        raise ValueError(
            "Mevcut ayarlar korundu. Birleştirme için show komutunu kullanın."
        )
    pair(key_path)
    if current is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content)
    return "Tanım hazır. İstemciyi yeniden başlatın ve denetim bağlantısını doğrulayın."


def wizard():
    print("AgentGate · Proje için işlem öncesi denetim")
    print("1 · Claude Code    2 · Codex    3 · Antigravity")
    choice = input("İstemci numarası > ").strip()
    client = {"1": "claude", "2": "codex", "3": "antigravity"}.get(choice)
    if not client:
        raise ValueError("İstemci seçilmedi.")
    folder = input("Denetlenecek projenin tam klasör yolu > ").strip().strip('"')
    if not Path(folder).is_absolute():
        raise ValueError("Var olan bir proje için tam yol gerekli.")
    path = target(client, folder)
    print("Hedef", path)
    print(configure("status", client, path))
    print("1 · Kur    2 · Kaldır    Enter · Çık")
    op = input("İşlem > ").strip()
    if op not in ("1", "2"):
        return
    if op == "1":
        print("Bu projede doğrudan dosya, komut ve diğer araç çağrıları engellenir.")
        print(
            "Önce agentgate adlı güvenilir MCP sunucusunu bağlayın. AgentGate açık olmalı."
        )
        print("İstemcinin kapsamadığı çağrılar denetlenmez. Bu ayarı Git'e eklemeyin.")
    if input("Devam etmek için EVET yazın > ").strip() != "EVET":
        return
    print(configure("install" if op == "1" else "remove", client, path))
    if op == "1" and client == "codex":
        print("Codex içinde /hooks ile komutu inceleyin. Güvenilmeden etkinleşmez.")


def main():
    if sys.platform != "win32":
        raise SystemExit("Bu bağlantı Windows masaüstü sürümü içindir.")
    if len(sys.argv) == 1:
        try:
            return wizard()
        except (OSError, EOFError, ValueError) as exc:
            raise SystemExit(str(exc)) from None
    parser = argparse.ArgumentParser(description="AgentGate işlem öncesi denetim")
    parser.add_argument(
        "action", choices=("install", "status", "show", "remove", "pair")
    )
    parser.add_argument("client", choices=hook.CLIENTS)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--project", type=Path)
    scope.add_argument("--user", action="store_true")
    options = parser.parse_args()
    try:
        path = target(options.client, options.project)
        print(path)
        if options.action == "pair":
            pair(hook.KEY_FILE)
            print("Yerel eşleştirme hazır. İstemci ayarları değişmedi.")
            return
        print(configure(options.action, options.client, path))
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
