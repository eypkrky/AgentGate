"""Ephemeral local Windows session inventory. A name match is never an identity."""

import asyncio
import ctypes as ct
import math
import os
import re
import time
from collections import Counter, deque
from pathlib import Path
from threading import Lock

INTERVAL = 5
DISCOVERY_INTERVAL = 60
OBSERVE_SECONDS = 60
CLIENT_NAMES = {"Claude": "claude", "Codex": "codex", "Antigravity": "antigravity"}
KNOWN = {
    "agy.exe": "Antigravity",
    "aider.exe": "Aider",
    "antigravity.exe": "Antigravity",
    "chatgpt.exe": "ChatGPT",
    "chatgpt-classic.exe": "ChatGPT",
    "chatgpt-desktop.exe": "ChatGPT",
    "claude.exe": "Claude",
    "claude-desktop.exe": "Claude Desktop",
    "cline.exe": "Cline",
    "codex.exe": "Codex",
    "copilot.exe": "Copilot",
    "cursor.exe": "Cursor",
    "gemini.exe": "Gemini",
    "goose.exe": "Goose",
    "kiro.exe": "Kiro",
    "kiro-cli.exe": "Kiro",
    "opencode.exe": "OpenCode",
    "opencode-cli.exe": "OpenCode",
    "opencode-desktop.exe": "OpenCode",
    "qwen.exe": "Qwen Code",
    "windsurf.exe": "Windsurf",
}


SOURCES = ("program", "local", "cargo", "npm", "alias")


def installation_sources(home=None):
    """Report only fixed launcher categories. Never run launchers or search PATH."""
    home = home or Path.home()
    local = home / "AppData/Local"
    folders = (
        ("local", home / ".local/bin", ".exe"),
        ("cargo", home / ".cargo/bin", ".exe"),
        ("npm", home / "AppData/Roaming/npm", ".cmd"),
        ("alias", local / "Microsoft/WindowsApps", ".exe"),
    )
    found = {}
    for exe, label in KNOWN.items():
        stem = exe[:-4]
        candidates = [("program", local / "Programs" / stem / exe)]
        candidates.extend(
            (kind, folder / (stem + suffix)) for kind, folder, suffix in folders
        )
        for kind, candidate in candidates:
            try:
                if candidate.is_file():
                    found.setdefault(label, set()).add(kind)
            except OSError:
                continue
    return found


def installed_names(home=None):
    return set(installation_sources(home))


class _Process(ct.Structure):
    _fields_ = [
        ("session", ct.c_uint32),
        ("pid", ct.c_uint32),
        ("name", ct.c_wchar_p),
        ("sid", ct.c_void_p),
    ]


def _counts(entries, session, catalog):
    result = Counter()
    for entry in entries:
        if entry.session == session:
            label = catalog.get((entry.name or "").lower())
            if label:
                result[label] += 1
    return result


def windows_snapshot(catalog):
    """Only inspect names from our session. No paths, command lines or process handles."""
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    wts = ct.WinDLL("wtsapi32", use_last_error=True)
    session = ct.c_uint32()
    lookup = kernel.ProcessIdToSessionId
    lookup.argtypes = [ct.c_uint32, ct.POINTER(ct.c_uint32)]
    lookup.restype = ct.c_int
    if not lookup(os.getpid(), ct.byref(session)):
        raise ct.WinError(ct.get_last_error())
    if not session.value:
        raise OSError("Interactive session required")
    count = ct.c_uint32()
    entries = ct.POINTER(_Process)()
    query = wts.WTSEnumerateProcessesW
    query.argtypes = [
        ct.c_void_p,
        ct.c_uint32,
        ct.c_uint32,
        ct.POINTER(ct.POINTER(_Process)),
        ct.POINTER(ct.c_uint32),
    ]
    query.restype = ct.c_int
    free = wts.WTSFreeMemory
    free.argtypes = [ct.c_void_p]
    free.restype = None
    if not query(None, 0, 1, ct.byref(entries), ct.byref(count)):
        raise ct.WinError(ct.get_last_error())
    try:
        return _counts((entries[i] for i in range(count.value)), session.value, catalog)
    finally:
        free(entries)


def catalog(extra=""):
    names = KNOWN.copy()
    if extra.strip():
        for token in extra.split(","):
            name = token.strip().lower()
            if not re.fullmatch(r"[^\W_][\w .-]{0,58}\.exe", name) or (
                name not in names and len(names) >= 64
            ):
                raise ValueError(
                    "Yalnızca .exe adları girin. Toplam en fazla 64 ad olabilir."
                )
            names.setdefault(name, name)
    return names


def local_watch(request):
    if (
        request.app.state.secure
        or request.scope.get("root_path")
        or not request.client
        or request.client.host != "127.0.0.1"
    ):
        return None
    return getattr(request.app.state, "agent_watch", None)


class AgentWatch:
    def __init__(
        self, extra="", scan=windows_snapshot, *, key_path=None, discover=None
    ):
        self.names = catalog(extra)
        self.key_path = key_path
        self.scan = scan
        self.discover = discover
        self._sampling = Lock()
        self._installed = {}
        self._discovery_tick = None
        self._discovered = None
        self._lock = Lock()
        self._seen = {}
        self._events = deque(maxlen=30)
        self._decisions = deque(maxlen=30)
        self._recent = deque(maxlen=512)
        self._observers = {}
        self._status = "starting"
        self._updated = None
        self._tick = None

    def sample(self, *, refresh=False):
        with self._sampling:
            if self.discover and (
                refresh
                or self._discovery_tick is None
                or time.monotonic() - self._discovery_tick >= DISCOVERY_INTERVAL
            ):
                try:
                    found = self.discover()
                    installed = {
                        name: [kind for kind in SOURCES if kind in found[name]]
                        if isinstance(found, dict)
                        else []
                        for name in set(KNOWN.values()).intersection(found)
                    }
                    checked = int(time.time())
                except Exception:
                    installed, checked = {}, None
                with self._lock:
                    self._installed = installed
                    self._discovered = checked
                    self._discovery_tick = time.monotonic()
            self._sample_processes()

    def _sample_processes(self):
        try:
            counts = self.scan(self.names)
        except Exception:
            # A failed query must never produce "all stopped" or leak OS details.
            with self._lock:
                self._status = "error"
            return
        stamp = int(time.time())
        with self._lock:
            before = self._seen.keys()
            for kind, labels in (
                ("missing", before - counts.keys()),
                ("seen", counts.keys() - before),
            ):
                for label in sorted(labels):
                    self._events.appendleft(
                        {"name": label, "kind": kind, "time": stamp}
                    )
            self._seen = {
                label: (count, self._seen.get(label, (None, stamp))[1])
                for label, count in counts.items()
            }
            self._updated = stamp
            self._tick = time.monotonic()
            self._status = "ok"

    async def run(self):
        while True:
            await asyncio.sleep(INTERVAL)
            await asyncio.to_thread(self.sample)

    def _prune_observers(self, tick):
        for owner, (_, end, _) in list(self._observers.items()):
            if tick >= end + OBSERVE_SECONDS:
                del self._observers[owner]

    def observe(self, owner, client):
        """Arm one passive, bounded wait per local admin session. Never invoke a tool."""
        with self._lock:
            tick = time.monotonic()
            self._prune_observers(tick)
            self._observers.pop(owner, None)
            if client is not None:
                if len(self._observers) >= 32:
                    del self._observers[next(iter(self._observers))]
                self._observers[owner] = (client, tick + OBSERVE_SECONDS, None)
            return self._observation(owner, tick)

    def _observation(self, owner, tick):
        waiting = self._observers.get(owner)
        if not waiting:
            return None
        client, end, result = waiting
        if result:
            return dict(result, status="received")
        if tick >= end:
            return {"client": client, "status": "timeout"}
        return {"client": client, "status": "waiting", "seconds": math.ceil(end - tick)}

    def record(self, client, category, decision, nonce):
        with self._lock:
            if nonce in self._recent:
                return False
            self._recent.append(nonce)
            event = {
                "client": client,
                "category": category,
                "decision": decision,
                "time": int(time.time()),
            }
            self._decisions.appendleft(event)
            tick = time.monotonic()
            self._prune_observers(tick)
            for owner, (target, end, result) in self._observers.items():
                if client == target and result is None and tick < end:
                    self._observers[owner] = (target, end, event)
            return True

    def status(self, owner=None):
        with self._lock:
            tick = time.monotonic()
            self._prune_observers(tick)
            status = self._status
            if status == "ok" and tick - self._tick > INTERVAL * 3:
                status = "stale"
            live = self._seen if status == "ok" else {}
            labels = self._installed.keys() | live.keys() | CLIENT_NAMES.keys()
            inventory = []
            for name in sorted(
                labels, key=lambda n: (n not in live, n not in self._installed, n)
            ):
                count, since = live.get(name, (0 if status == "ok" else None, None))
                inventory.append(
                    {
                        "name": name,
                        "client": CLIENT_NAMES.get(name),
                        "installed": name in self._installed
                        if self._discovered is not None
                        else None,
                        "sources": list(self._installed.get(name, ())),
                        "processes": count,
                        "since": since,
                    }
                )
            return {
                "status": status,
                "inventory": inventory,
                "discovered": self._discovered,
                "checked": self._updated,
                "interval": INTERVAL,
                "catalog": sorted(self.names),
                "active": [
                    {"name": name, "processes": count, "since": since}
                    for name, (count, since) in sorted(self._seen.items())
                ]
                if status == "ok"
                else [],
                "events": list(self._events),
                "decisions": list(self._decisions),
                "observation": self._observation(owner, tick),
            }
