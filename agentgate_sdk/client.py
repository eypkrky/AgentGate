"""Synchronous HTTP client for calling AgentGate-protected tools safely."""

from __future__ import annotations

import secrets
import time
from urllib.parse import urlsplit

import httpx


class AgentGateError(RuntimeError):
    """Base error raised by the AgentGate SDK."""


class FirewallBlocked(AgentGateError):
    """Raised when AgentGate denies or blocks an agent request."""

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


class ApprovalPending(AgentGateError):
    """Raised when an operation requires separate human approval (4-Eyes)."""

    def __init__(self, request_id: str, detail: str = "Approval required"):
        self.request_id = request_id
        self.detail = detail
        super().__init__(f"{request_id}: {detail}")


def _validate_base_url(url: str) -> str:
    raw = (url or "").strip().rstrip("/")
    parsed = urlsplit(raw)
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Invalid AgentGate base URL.")
    is_local = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and is_local):
        raise ValueError("HTTPS is required for non-loopback AgentGate URLs.")
    return raw


class AgentGateClient:
    """Thin delegated client; credentials remain scoped to a single agent grant set."""

    def __init__(
        self,
        base_url: str,
        agent_id: str,
        agent_key: str,
        delegation_token: str,
        *,
        timeout: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url = _validate_base_url(base_url)
        self.agent_id = agent_id
        parsed = urlsplit(self.base_url)
        self._headers = {
            "X-AgentGate": "1",
            "X-Agent-Key": agent_key,
            "Authorization": f"Bearer {delegation_token}",
            "Origin": f"{parsed.scheme}://{parsed.netloc}",
            "Host": parsed.netloc,
        }
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            trust_env=False,
            follow_redirects=False,
            headers=self._headers,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> AgentGateClient:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def list_grants(self) -> list[dict]:
        resp = self._client.get("/v1/agent/grants")
        if resp.status_code >= 400:
            raise AgentGateError(f"HTTP {resp.status_code}: {resp.text}")
        return list(resp.json().get("grants", []))

    def request(
        self,
        assignment: str,
        tool: str,
        arguments: dict | None = None,
        *,
        usage: dict | None = None,
        idempotency_key: str | None = None,
        wait_for_approval: bool = False,
        poll_interval: float = 1.0,
        poll_timeout: float = 60.0,
    ) -> dict:
        body: dict = {
            "assignment": assignment,
            "agent": self.agent_id,
            "tool": tool,
            "arguments": arguments or {},
        }
        if usage is not None:
            body["usage"] = usage
        resp = self._client.post(
            "/v1/requests",
            json=body,
            headers={"Idempotency-Key": idempotency_key or secrets.token_hex(16)},
        )
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code == 403 or data.get("decision") == "BLOCK":
            raise FirewallBlocked(
                data.get("code", "BLOCKED"),
                data.get("detail") or data.get("stage") or "",
            )
        if resp.status_code >= 400 and not data.get("stage"):
            raise AgentGateError(f"HTTP {resp.status_code}: {data.get('detail', resp.text)}")
        if data.get("stage") == "WAITING":
            req_id = data["id"]
            if not wait_for_approval:
                raise ApprovalPending(req_id, data.get("code", "WAITING"))
            deadline = time.monotonic() + poll_timeout
            while data.get("stage") == "WAITING" and time.monotonic() < deadline:
                time.sleep(poll_interval)
                poll = self._client.get(f"/v1/requests/{req_id}")
                if poll.status_code >= 400:
                    raise AgentGateError(f"HTTP {poll.status_code}: {poll.text}")
                data = poll.json()
            if data.get("stage") == "READY":
                exec_resp = self._client.post(f"/v1/requests/{req_id}/execute", json={})
                data = exec_resp.json()
                if exec_resp.status_code >= 400 and data.get("stage") != "SUCCESS":
                    raise FirewallBlocked(data.get("code", "EXECUTE_FAILED"), data.get("detail", ""))
            elif data.get("stage") == "WAITING":
                raise ApprovalPending(req_id, "Approval timed out")
        return data
