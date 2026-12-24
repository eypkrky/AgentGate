"""Server-owned upstream MCP proxy and credential broker.

Clients never choose upstream URLs, commands, or secret environment variables.
Credentials are resolved exclusively on the server right before dispatch.
"""

import hashlib
import json
import os
import re
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .decisions import Control
from .proposals import JsonProposal
from .source import SourceError
from .tools import Tool

MAX_ARGS_BYTES = 16384
MAX_RESPONSE_BYTES = 65536
SERVER_RE = re.compile(r"^[a-z][a-z0-9_]{0,20}$")
TOOL_RE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
RESOURCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_./:\-]{0,119}$")
ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
HEADER_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9\-]{1,63}$")
VALID_CLASSES = frozenset({"read_untrusted", "read_trusted", "write", "exec", "egress"})
VALID_MINIMUMS = frozenset({"ALLOW", "MONITOR", "APPROVAL", "BLOCK"})


class UpstreamGuard:
    """Bounded concurrency with a 30s cooldown after repeated upstream failures."""

    def __init__(self, max_inflight: int = 4, cooldown: int = 30):
        self._slots = threading.BoundedSemaphore(max_inflight)
        self._lock = threading.Lock()
        self._cooldown = cooldown
        self.failures = 0
        self.retry_at = 0

    def call(self, fn: Callable[[], dict]) -> dict:
        with self._lock:
            if self.retry_at > time.time():
                raise SourceError("SOURCE_BUSY")
        if not self._slots.acquire(blocking=False):
            raise SourceError("SOURCE_BUSY")
        try:
            result = fn()
        except SourceError as error:
            if str(error) in ("SOURCE_BUSY", "SOURCE_TIMEOUT", "SOURCE_DOWN"):
                with self._lock:
                    self.failures += 1
                    if self.failures >= 3 or str(error) == "SOURCE_BUSY":
                        self.retry_at = int(time.time()) + self._cooldown
            raise
        else:
            with self._lock:
                self.failures = 0
            return result
        finally:
            self._slots.release()


def _valid_scalar(value) -> bool:
    if value is None or isinstance(value, (bool, int)):
        return True
    if isinstance(value, float):
        return value == value and abs(value) < 1e12
    if isinstance(value, str):
        return len(value.encode("utf-8")) <= 8192
    if isinstance(value, list) and len(value) <= 64:
        return all(
            isinstance(item, (bool, int, str))
            and (not isinstance(item, str) or len(item.encode("utf-8")) <= 512)
            for item in value
        )
    return False


def validate_arguments(arguments: dict, allowed_args: frozenset[str]) -> dict:
    if not isinstance(arguments, dict):
        raise SourceError("PROXY_INPUT")
    if set(arguments) - allowed_args:
        raise SourceError("PROXY_INPUT")
    for key, value in arguments.items():
        if not isinstance(key, str) or not _valid_scalar(value):
            raise SourceError("PROXY_INPUT")
    encoded = json.dumps(arguments, ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_ARGS_BYTES:
        raise SourceError("PROXY_INPUT")
    return dict(arguments)


def _valid_url(url: str) -> bool:
    parsed = urlsplit(url)
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        return False
    if parsed.scheme == "https":
        return True
    return parsed.scheme == "http" and parsed.hostname in (
        "127.0.0.1",
        "localhost",
        "::1",
    )


def _resolve_headers(headers_env: dict[str, str]) -> dict[str, str]:
    headers: dict[str, str] = {"Content-Type": "application/json"}
    for header_name, env_var in headers_env.items():
        if not HEADER_NAME_RE.fullmatch(header_name) or not ENV_NAME_RE.fullmatch(
            env_var
        ):
            raise SourceError("SOURCE_AUTH")
        value = os.getenv(env_var)
        if not value:
            raise SourceError("SOURCE_AUTH")
        headers[header_name] = value
    return headers


def _http_caller(
    url: str,
    headers_env: dict[str, str],
    remote_tool: str,
    transport=None,
) -> Callable[[str, dict], dict]:
    if not _valid_url(url):
        raise ValueError("Upstream MCP adresi HTTPS veya localhost olmalı.")

    def invoke(resource: str, arguments: dict) -> dict:
        headers = _resolve_headers(headers_env)
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": remote_tool,
                "arguments": {"_resource": resource, **arguments},
            },
        }
        try:
            with httpx.Client(
                timeout=10,
                follow_redirects=False,
                trust_env=False,
                transport=transport,
            ) as client:
                with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if resp.status_code in (401, 403):
                        raise SourceError("SOURCE_AUTH")
                    if resp.status_code == 429:
                        raise SourceError("SOURCE_BUSY")
                    if resp.status_code >= 500:
                        raise SourceError("SOURCE_DOWN")
                    if resp.status_code != 200:
                        raise SourceError("SOURCE_ERROR")
                    body = bytearray()
                    for chunk in resp.iter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_RESPONSE_BYTES:
                            raise SourceError("SOURCE_INVALID")
            data = json.loads(body)
        except httpx.TimeoutException:
            raise SourceError("SOURCE_TIMEOUT") from None
        except httpx.HTTPError:
            raise SourceError("SOURCE_DOWN") from None
        except (ValueError, RecursionError):
            raise SourceError("SOURCE_INVALID") from None
        if not isinstance(data, dict) or data.get("error"):
            raise SourceError("SOURCE_ERROR")
        result = data.get("result")
        if not isinstance(result, dict) or result.get("isError"):
            raise SourceError("SOURCE_ERROR" if isinstance(result, dict) and result.get("isError") else "SOURCE_INVALID")
        content = result.get("content")
        if isinstance(content, list) and content:
            text_parts = [
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            if text_parts:
                return {"text": "\n".join(text_parts)}
        return result

    return invoke


def _stdio_caller(
    command: str,
    args: list[str],
    env_passthrough: list[str],
    remote_tool: str,
) -> Callable[[str, dict], dict]:
    if not command or not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        raise ValueError("Geçersiz stdio upstream komutu.")

    def invoke(resource: str, arguments: dict) -> dict:
        env: dict[str, str] = {}
        if os.name == "nt" and "SystemRoot" in os.environ:
            env["SystemRoot"] = os.environ["SystemRoot"]
        for name in env_passthrough:
            if not ENV_NAME_RE.fullmatch(name):
                raise SourceError("SOURCE_AUTH")
            if name not in os.environ:
                raise SourceError("SOURCE_AUTH")
            env[name] = os.environ[name]
        messages = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "AgentGate", "version": "0.6.0"},
                },
            },
            {
                "jsonrpc": "2.0",
                "method": "notifications/initialized",
                "params": {},
            },
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": remote_tool,
                    "arguments": {"_resource": resource, **arguments},
                },
            },
        ]
        stream_input = (
            "\n".join(json.dumps(m, separators=(",", ":")) for m in messages) + "\n"
        ).encode("utf-8")
        try:
            proc = subprocess.run(
                [command, *args],
                input=stream_input,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                shell=False,
                timeout=15,
                check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise SourceError("SOURCE_TIMEOUT") from None
        except (OSError, subprocess.SubprocessError):
            raise SourceError("SOURCE_DOWN") from None
        if len(proc.stdout) > MAX_RESPONSE_BYTES:
            raise SourceError("SOURCE_INVALID")
        data = None
        for raw_line in proc.stdout.decode("utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                candidate = json.loads(line)
            except ValueError:
                continue
            if isinstance(candidate, dict) and candidate.get("id") == 2:
                data = candidate
                break
        if not isinstance(data, dict) or data.get("error"):
            raise SourceError("SOURCE_ERROR")
        result = data.get("result")
        if not isinstance(result, dict):
            raise SourceError("SOURCE_INVALID")
        if result.get("isError"):
            raise SourceError("SOURCE_ERROR")
        content = result.get("content")
        if isinstance(content, list) and content:
            text_parts = [
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            if text_parts:
                return {"text": "\n".join(text_parts)}
        return result

    return invoke


def _control_for(action: str, title: str) -> Control:
    score = {"ALLOW": 0, "MONITOR": 35, "APPROVAL": 75, "BLOCK": 95}[action]
    level = {"ALLOW": "LOW", "MONITOR": "MEDIUM", "APPROVAL": "HIGH", "BLOCK": "CRITICAL"}[
        action
    ]
    return Control(action, "PROXY_POLICY", f"{title} proxy denetiminde.", score, level)


def _valid_resource(value: str) -> bool:
    return bool(RESOURCE_RE.fullmatch(value)) and ".." not in value


def build_upstream_tools(
    config: dict,
    *,
    transports: dict[str, object] | None = None,
    handlers: dict[str, Callable[[str, dict], dict]] | None = None,
) -> tuple[Tool, ...]:
    """Build server-owned AgentGate Tools from an operator upstream manifest."""
    if not isinstance(config, dict) or len(config) > 16:
        raise ValueError("En fazla 16 upstream MCP sunucusu tanımlanabilir.")
    transports = transports or {}
    handlers = handlers or {}
    tools: list[Tool] = []

    for server_name, server_cfg in config.items():
        if not SERVER_RE.fullmatch(server_name) or not isinstance(server_cfg, dict):
            raise ValueError(f"Geçersiz upstream sunucu adı: {server_name}")
        transport_kind = server_cfg.get("transport", "http")
        declared = server_cfg.get("tools")
        if not isinstance(declared, dict) or not declared:
            raise ValueError(f"Upstream sunucu araçları eksik: {server_name}")
        guard = UpstreamGuard()
        headers_env = server_cfg.get("headers_env") or {}
        if not isinstance(headers_env, dict):
            raise ValueError("headers_env bir sözlük olmalı.")
        env_passthrough = server_cfg.get("env_passthrough") or []
        if not isinstance(env_passthrough, list):
            raise ValueError("env_passthrough bir liste olmalı.")

        for tool_name, tool_cfg in declared.items():
            if not TOOL_RE.fullmatch(tool_name) or not isinstance(tool_cfg, dict):
                raise ValueError(f"Geçersiz upstream araç adı: {tool_name}")
            qualified = f"mcp_{server_name}.{tool_name}"
            title = str(tool_cfg.get("title") or qualified)[:80]
            classification = str(tool_cfg.get("classification") or "read_untrusted")
            minimum = str(tool_cfg.get("minimum") or "MONITOR")
            if classification not in VALID_CLASSES or minimum not in VALID_MINIMUMS:
                raise ValueError(f"Geçersiz araç sınıfı veya düzeyi: {qualified}")
            allowed_list = tool_cfg.get("allowed_args") or []
            if not isinstance(allowed_list, list) or not all(
                isinstance(k, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,31}", k)
                for k in allowed_list
            ):
                raise ValueError(f"Geçersiz allowed_args: {qualified}")
            allowed_args = frozenset(allowed_list)

            if qualified in handlers:
                caller = handlers[qualified]
            elif transport_kind == "http":
                caller = _http_caller(
                    str(server_cfg.get("url", "")),
                    headers_env,
                    tool_name,
                    transport=transports.get(server_name),
                )
            elif transport_kind == "stdio":
                caller = _stdio_caller(
                    str(server_cfg.get("command", "")),
                    list(server_cfg.get("args") or []),
                    list(env_passthrough),
                    tool_name,
                )
            else:
                raise ValueError(f"Desteklenmeyen transport: {transport_kind}")

            scope_raw = json.dumps(
                {
                    "server": server_name,
                    "transport": transport_kind,
                    "url": server_cfg.get("url", ""),
                    "command": server_cfg.get("command", ""),
                    "tool": tool_name,
                    "classification": classification,
                    "minimum": minimum,
                    "allowed_args": sorted(allowed_args),
                    "headers_env": sorted(headers_env.items()),
                },
                sort_keys=True,
            )
            tool_scope = "mcp-v1:" + hashlib.sha256(scope_raw.encode()).hexdigest()[:24]

            def _make_runner(_caller=caller, _guard=guard, _allowed=allowed_args):
                def _run_direct(resource: str, arguments: dict) -> dict:
                    cleaned = validate_arguments(arguments, _allowed)
                    return _guard.call(lambda: _caller(resource, cleaned))

                def _run_proposal(resource: str, proposal: JsonProposal) -> dict:
                    return _guard.call(lambda: _caller(resource, proposal.arguments))

                return _run_direct, _run_proposal

            run_direct, run_proposal = _make_runner()
            if minimum == "APPROVAL":

                def _make_prepare(_allowed=allowed_args):
                    def _prepare(resource: str, arguments: dict) -> JsonProposal:
                        cleaned = validate_arguments(arguments, _allowed)
                        return JsonProposal("", arguments=cleaned)

                    return _prepare

                tools.append(
                    Tool(
                        qualified,
                        title,
                        _control_for(minimum, title),
                        _valid_resource,
                        run_proposal,
                        tool_scope,
                        hint="default",
                        prepare=_make_prepare(),
                        classification=classification,
                    )
                )
            else:
                tools.append(
                    Tool(
                        qualified,
                        title,
                        _control_for(minimum, title),
                        _valid_resource,
                        run_direct,
                        tool_scope,
                        hint="default",
                        classification=classification,
                        accepts_args=lambda args, _a=allowed_args: validate_arguments(
                            args, _a
                        ),
                    )
                )
    return tuple(tools)


def load_configured_upstreams() -> tuple[Tool, ...]:
    raw = os.getenv("AGENTGATE_UPSTREAMS", "").strip()
    path_env = os.getenv("AGENTGATE_UPSTREAMS_FILE", "").strip()
    if raw and path_env:
        raise ValueError("AGENTGATE_UPSTREAMS veya AGENTGATE_UPSTREAMS_FILE seçin.")
    if path_env:
        raw = Path(path_env).read_text(encoding="utf-8")
    if not raw:
        return ()
    data = json.loads(raw)
    return build_upstream_tools(data)
