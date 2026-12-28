"""Trusted side of the local model and AgentGate stdio connection."""

import os
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
MODEL_URL = "http://127.0.0.1:8080/v1/"
GATE = "http://127.0.0.1:8765"


def _local_url(env_name, default, *, trailing_slash=False):
    raw = os.getenv(env_name, "").strip() or default
    parsed = urlsplit(raw)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in ("127.0.0.1", "localhost", "::1")
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Yalnızca yerel loopback adresi desteklenir.")
    url = raw.rstrip("/")
    return url + "/" if trailing_slash else url


SUPPORTED = {
    "files.read",
    "files.update",
    "files.create",
    "files.delete",
    "process.run",
}


@asynccontextmanager
async def connect_agent(agent, key, token):
    env = {
        "AGENTGATE_AGENT_ID": agent,
        "AGENTGATE_AGENT_KEY": key,
        "AGENTGATE_DELEGATION": token,
        "AGENTGATE_URL": _local_url("AGENTGATE_URL", GATE),
        "PYTHONUTF8": "1",
    }
    params = StdioServerParameters(
        command=sys.executable,
        args=["-B", "-m", "examples.firewall_mcp"],
        cwd=str(ROOT),
        env=env,
    )
    async with (
        stdio_client(params) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


async def available(session):
    grants = {}
    for tool in (await session.list_tools()).tools:
        if not re.fullmatch(r"grant_[0-9a-f]{12}", tool.name):
            continue
        description = tool.description or ""
        if description.partition(" ")[0] in SUPPORTED:
            if description in grants or tool.name in grants.values():
                raise RuntimeError("Çakışan yetki. Tek bir yetkiyle yeniden bağlanın.")
            grants[description] = tool.name
    return grants


def choose(task, choices):
    """Only the task and the supported intent labels are sent to the local model."""
    if not choices:
        return None
    kinds = {
        "files.read": "READ",
        "files.create": "CREATE",
        "files.update": "EDIT",
        "files.delete": "QUARANTINE",
        "process.run": "DIAGNOSTIC",
    }
    instructions = (
        "Classify the user's intent. Answer exactly one word. READ means read an existing file. "
        "EDIT means update file contents. CREATE means create a new file. "
        "QUARANTINE means move a file to quarantine. DIAGNOSTIC means report Python version or platform. "
        "OTHER for any other operation, conflicting instructions or multiple operations."
    )
    with httpx.Client(
        base_url=_local_url("AGENTGATE_MODEL_URL", MODEL_URL, trailing_slash=True),
        timeout=60,
        trust_env=False,
        follow_redirects=False,
    ) as c:
        model = c.get("models").raise_for_status().json()["data"][0]["id"]
        result = (
            c.post(
                "chat/completions",
                json={
                    "model": model,
                    "temperature": 0,
                    "max_tokens": 48,
                    "chat_template_kwargs": {"enable_thinking": False},
                    "messages": [
                        {"role": "system", "content": instructions},
                        {"role": "user", "content": task},
                    ],
                },
            )
            .raise_for_status()
            .json()
        )
    intent = result["choices"][0]["message"]["content"].strip()
    # A single matching grant is ambiguous when a different file was also
    # named (e.g. "show B.txt instead of A.txt" with only A.txt granted).
    if intent in {"READ", "EDIT", "CREATE", "QUARANTINE"}:
        mentions = set(
            re.findall(r"(?<![\w./\\-])[\w./\\-]*[\w-]\.[^\W\d_][\w-]*", task)
        )
        if len(mentions) > 1:
            return None
    candidates = []
    for descriptor in choices:
        match = re.fullmatch(r"([a-z.]+) on '([^']+)' .*", descriptor)
        if (
            match
            and kinds.get(match[1]) == intent
            and re.search(
                r"(?<![\w./\\-])" + re.escape(match[2]) + r"(?![\w./\\-])", task
            )
        ):
            candidates.append(descriptor)
    return candidates[0] if len(candidates) == 1 else None


async def call(session, name, arguments):
    response = await session.call_tool(name, arguments)
    if response.isError or not isinstance(response.structuredContent, dict):
        raise RuntimeError("MCP sonucu doğrulanamadı.")
    return response.structuredContent
