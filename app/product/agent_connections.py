"""Local-only control plane for fixed PreToolUse definitions. Never accept a path from HTTP."""

import secrets
import stat
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from threading import Lock

from . import guard_hook, guard_setup

PREVIEW_SECONDS = 120


class ConnectionIssue(ValueError):
    """Safe to display. Never expose OSError paths, configuration or credentials."""


def choose_folder():
    # Isolate the native dialog's event loop from the web server and its worker threads.
    command = [
        # Use the base interpreter directly. A Windows venv launcher can exit on
        # timeout while its child keeps the dialog and the stdout pipe open.
        str(Path(sys.base_prefix) / "python.exe"),
        "-I",
        "-S",
        "-B",
        "-c",
        "import sys, tkinter as tk\n"
        "from tkinter import filedialog\n"
        "root=tk.Tk()\nroot.withdraw()\nroot.attributes('-topmost', True)\n"
        "folder=filedialog.askdirectory(parent=root, mustexist=True, "
        "title='AgentGate · Denetlenecek projeyi seçin')\n"
        "root.destroy()\nsys.stdout.buffer.write((folder or '').encode('utf-8'))",
    ]
    result = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=120,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return result.stdout.decode("utf-8")


def _plain(path, *, directory=False):
    """Reject links, junctions and non-regular targets before inspecting content."""
    if not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\\\"):
        raise ValueError
    for current in [*reversed(path.parents), path]:
        try:
            info = current.lstat()
        except FileNotFoundError:
            return None
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError
        if directory or current != path:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


class Connections:
    def __init__(
        self, key_path, *, script=guard_setup.SCRIPT, choose=choose_folder, targets=None
    ):
        self.key = key_path
        self.script = script
        self.choose = choose
        self.targets = targets or {
            name: guard_setup.target(name) for name in guard_hook.CLIENTS
        }
        self._projects = {}
        self._previews = {}
        self._lock = Lock()
        self._picker = Lock()

    def select(self, owner):
        if not self._picker.acquire(blocking=False):
            raise ConnectionIssue("Klasör seçici zaten açık.")
        try:
            selected = self.choose()
            if not selected:
                return None
            folder = Path(selected)
            identity = _plain(folder, directory=True)
            if not identity or not folder.name:
                raise ValueError
            with self._lock:
                for token, (session, root, fingerprint) in self._projects.items():
                    if (
                        session == owner
                        and root == folder
                        and fingerprint == identity[:2]
                    ):
                        return token
                token = secrets.token_hex(16)
                self._projects[token] = (owner, folder, identity[:2])
                if len(self._projects) > 32:
                    del self._projects[next(iter(self._projects))]
                return token
        except subprocess.TimeoutExpired:
            raise ConnectionIssue(
                "Klasör seçimi zaman aşımına uğradı. Tekrar deneyin."
            ) from None
        except (OSError, ValueError, subprocess.SubprocessError):
            raise ConnectionIssue(
                "Klasör seçilemedi. Bağlantı içermeyen yerel bir proje seçin."
            ) from None
        finally:
            self._picker.release()

    def _root(self, owner, scope):
        if scope == "user":
            return None
        row = self._projects.get(scope)
        if not row or row[0] != owner:
            raise ConnectionIssue(
                "Proje seçiminin süresi doldu. Klasörü yeniden seçin."
            )
        return row[1:]

    def _inspect(self, client, project):
        path = self.targets[client]
        if project:
            root, identity = project
            current = _plain(root, directory=True)
            if not current or current[:2] != identity:
                raise ValueError
            path = root / guard_setup.PROJECTS[client]
            if path in self.targets.values():
                raise ValueError
        config = _plain(path)
        key = _plain(self.key)
        expected = guard_setup.configure(
            "show", client, path, script=self.script
        ).encode()
        if config:
            with path.open("rb") as stream:
                if stream.read(len(expected) + 1) != expected:
                    return "conflict", path, config, key
        if key and key[2] != 32:
            return "invalid_key", path, config, key
        if key:
            guard_hook.read_key(self.key)
        if not self.script.is_file() or (
            client != "claude"
            and not (
                self.script.with_name("guard.cmd").is_file()
                and (self.script.parents[2] / ".venv/Scripts/python.exe").is_file()
            )
        ):
            return "missing_runtime", path, config, key
        state = "absent" if not config else "ready" if key else "unpaired"
        return state, path, config, key

    @staticmethod
    def _actions(snapshot):
        state, _, config, _ = snapshot
        if state == "absent":
            return ["install"]
        actions = ["pair"] if state == "unpaired" else ["show"]
        if config and state != "conflict":
            actions.append("remove")
        return actions

    def _scopes(self, owner):
        scopes = {"user": None}
        scopes.update(
            {
                k: (p, identity)
                for k, (s, p, identity) in self._projects.items()
                if s == owner
            }
        )
        return scopes

    def _overlaps(self, owner, scope, client, action):
        """Only known definitions at the opposite level of this session."""
        if action not in ("install", "pair"):
            return []
        matches = []
        for key, project in self._scopes(owner).items():
            if (key == "user") == (scope == "user"):
                continue
            try:
                state = self._inspect(client, project)[0]
            except (OSError, ValueError):
                continue
            if state in ("ready", "unpaired"):
                matches.append(key)
        return matches

    def status(self, owner, scope):
        with self._lock:
            self._root(owner, scope)
            scopes = self._scopes(owner)
            overview = {}
            actions = {}
            for key, project in scopes.items():
                clients = overview[key] = {}
                for client in guard_hook.CLIENTS:
                    try:
                        snapshot = self._inspect(client, project)
                        clients[client] = snapshot[0]
                        if key == scope:
                            actions[client] = self._actions(snapshot)
                    except (OSError, ValueError):
                        clients[client] = "unavailable"
                        if key == scope:
                            actions[client] = []
            choices = [(k, p[0]) for k, p in scopes.items() if p]
            counts = Counter(p.name.casefold() for _, p in choices)
            return {
                "scope": scope,
                "projects": [
                    {
                        "id": k,
                        "name": p.name
                        if counts[p.name.casefold()] == 1
                        else f"{p.parent.name}/{p.name} · {k[:6]}",
                    }
                    for k, p in choices
                ],
                "overview": overview,
                "clients": overview[scope],
                "actions": actions,
            }

    def preview(self, owner, scope, client, action):
        with self._lock:
            project = self._root(owner, scope)
            try:
                snapshot = self._inspect(client, project)
            except (OSError, ValueError):
                raise ConnectionIssue("Dosya konumu doğrulanamadı.") from None
            path = snapshot[1]
            info = {
                "client": client,
                "action": action,
                "scope": scope,
                "target": str(path),
                "definition": guard_setup.configure(
                    "show", client, path, script=self.script
                ),
            }
            if action == "show":
                return info
            if action not in self._actions(snapshot):
                raise ConnectionIssue(
                    "Bağlantı durumu değişti veya mevcut ayarlar korunuyor. Yeniden tarayın."
                )
            overlaps = self._overlaps(owner, scope, client, action)
            token = secrets.token_hex(16)
            self._previews[owner] = (
                token,
                time.monotonic() + PREVIEW_SECONDS,
                scope,
                client,
                action,
                snapshot,
                overlaps,
            )
            if len(self._previews) > 32:
                del self._previews[next(iter(self._previews))]
            return dict(
                info,
                token=token,
                expires_in=PREVIEW_SECONDS,
                overlaps=overlaps,
                creates_key=snapshot[3] is None and action != "remove",
            )

    def apply(self, owner, token):
        with self._lock:
            item = self._previews.get(owner)
            if not item or item[0] != token:
                raise ConnectionIssue("Önizlemeyi yeniden açın.")
            _, deadline, scope, client, action, before, overlaps = self._previews.pop(
                owner
            )
            if time.monotonic() >= deadline:
                raise ConnectionIssue("Önizlemenin süresi doldu. Tekrar açın.")
            project = self._root(owner, scope)
            if overlaps != self._overlaps(owner, scope, client, action):
                raise ConnectionIssue(
                    "Diğer kapsamlardaki bağlantılar değişti. Önizlemeyi yeniden açın."
                )
            try:
                if before != self._inspect(client, project):
                    raise ValueError
                if action == "pair":
                    guard_setup.pair(self.key)
                else:
                    guard_setup.configure(
                        action, client, before[1], key_path=self.key, script=self.script
                    )
                after = self._inspect(client, project)
                if (action == "remove" and after[2]) or (
                    action != "remove" and after[0] != "ready"
                ):
                    raise ValueError
            except (OSError, ValueError):
                raise ConnectionIssue(
                    "Ayarlar değişti veya dosya kullanılamıyor. Yeniden tarayın."
                ) from None
            return {
                "action": action,
                "client": client,
                "scope": "user" if not project else "project",
            }
