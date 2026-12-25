"""Tests for the installable AgentGate Python SDK, approval resume lifecycle, and adapters."""

import httpx
import pytest
from fastapi.testclient import TestClient
from test_firewall_policy import _grant
from test_firewall_policy import fw_env as fw_env
from test_workspace import env as env

from agentgate_sdk import (
    AgentGateClient,
    AgentGateError,
    ApprovalPending,
    FirewallBlocked,
    as_crewai_tool,
    as_langchain_tool,
    as_openai_tool,
    wrap_tool,
)
from app.product.store import Job


class _SyncAppTransport(httpx.BaseTransport):
    def __init__(self, app):
        self._tc = TestClient(app)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        resp = self._tc.request(
            method=request.method,
            url=str(request.url.copy_with(scheme="http", host="127.0.0.1", port=8765)),
            headers=dict(request.headers),
            content=request.content,
        )
        return httpx.Response(
            status_code=resp.status_code,
            headers=dict(resp.headers),
            content=resp.content,
            request=request,
        )

    def close(self) -> None:
        self._tc.close()


def _delegated_client(fw_env):
    rotated = fw_env.admin.post(f"/v1/agents/{fw_env.agent}/rotate", json={})
    assert rotated.status_code == 200, rotated.text
    agent_key = rotated.json()["key"]

    delegated = fw_env.staff.post(
        f"/v1/agents/{fw_env.agent}/delegate", json={"all_grants": True}
    )
    assert delegated.status_code == 200, delegated.text
    token = delegated.json()["token"]

    return AgentGateClient(
        "http://127.0.0.1:8765",
        fw_env.agent,
        agent_key,
        token,
        transport=_SyncAppTransport(fw_env.app),
    )


def test_sdk_url_validation():
    with pytest.raises(ValueError):
        AgentGateClient("http://example.com", "a", "k", "t")
    with pytest.raises(ValueError):
        AgentGateClient("https://user@example.com", "a", "k", "t")


def test_sdk_grants_read_block_approval_and_adapters(fw_env):
    e = fw_env
    read_gid = _grant(e, "files.read", "notlar.txt")
    write_gid = _grant(e, "files.update", "notlar.txt")

    e.admin.post(
        "/v1/firewall/rules",
        json={
            "name": "Block updates",
            "tool_pattern": "files.read",
            "resource_pattern": "blocked.txt",
            "action": "BLOCK",
        },
    )
    (e.folder / "blocked.txt").write_text("nope", encoding="utf-8")
    blocked_gid = _grant(e, "files.read", "blocked.txt")

    with _delegated_client(e) as client:
        grants = client.list_grants()
        assert len(grants) == 3

        read_res = client.request(
            read_gid, "files.read", usage={"tokens": 12, "cost_usd": 0.001}
        )
        assert read_res["stage"] == "SUCCESS"
        assert "Güvenli not" in read_res["result"]["text"]

        with pytest.raises(FirewallBlocked) as blk:
            client.request(blocked_gid, "files.read")
        assert blk.value.code == "FIREWALL_RULE"

        with pytest.raises(ApprovalPending):
            client.request(write_gid, "files.update", {"text": "yeni metin"})

        plain = wrap_tool(
            client,
            assignment=read_gid,
            tool="files.read",
            usage_provider=lambda: {"tokens": 5, "cost_usd": 0.001, "source": "verified"},
        )
        assert plain()["stage"] == "SUCCESS"

        oai = as_openai_tool(
            client,
            assignment=read_gid,
            tool="files.read",
            name="read_notes",
            description="Read notes through AgentGate",
        )
        assert oai["schema"]["type"] == "function"
        assert oai["call"]()["stage"] == "SUCCESS"

        lc = as_langchain_tool(
            client,
            assignment=read_gid,
            tool="files.read",
            name="read_notes",
            description="Read notes",
        )
        assert lc.invoke({})["stage"] == "SUCCESS"

        crew = as_crewai_tool(
            client,
            assignment=read_gid,
            tool="files.read",
            name="read_notes",
            description="Read notes",
        )
        assert crew.run()["stage"] == "SUCCESS"


def test_sdk_resumes_approved_write_once_and_handles_reject_timeout_unknown(fw_env):
    e = fw_env
    write_gid = _grant(e, "files.update", "notlar.txt")
    _, reviewer = e.create("sdk_reviewer", "reviewer")
    target = e.folder / "notlar.txt"

    with _delegated_client(e) as client:
        # 1. Submit write -> ApprovalPending.
        key = "sdk-write-key-0001"
        with pytest.raises(ApprovalPending) as pending:
            client.request(
                write_gid,
                "files.update",
                {"text": "Onayli guncel metin"},
                idempotency_key=key,
            )
        req_id = pending.value.request_id
        detail = reviewer.get(f"/v1/requests/{req_id}").json()

        # 2. Separate reviewer approves.
        decision = reviewer.post(
            f"/v1/reviews/{req_id}/decision",
            json={
                "approve": True,
                "reason": "VERIFIED",
                "version": detail["policy"],
                "proposal_id": detail["proposal"]["id"],
            },
        )
        assert decision.status_code == 200, decision.text

        # 3. Retrying with SAME idempotency_key + wait_for_approval=True executes once.
        done = client.request(
            write_gid,
            "files.update",
            {"text": "Onayli guncel metin"},
            idempotency_key=key,
            wait_for_approval=True,
        )
        assert done["stage"] == "SUCCESS"
        assert target.read_text(encoding="utf-8") == "Onayli guncel metin"

        with e.sessions() as db:
            assert db.query(Job).count() == 1

        # 4. Calling resume_request on already-SUCCESS job returns without duplicating.
        replay = client.resume_request(req_id, wait_for_approval=False)
        assert replay["stage"] == "SUCCESS"

        # 5. Rejected write raises FirewallBlocked.
        with pytest.raises(ApprovalPending) as pending2:
            client.request(write_gid, "files.update", {"text": "Reddedilecek metin"})
        req_id2 = pending2.value.request_id
        detail2 = reviewer.get(f"/v1/requests/{req_id2}").json()
        reviewer.post(
            f"/v1/reviews/{req_id2}/decision",
            json={
                "approve": False,
                "reason": "UNCONFIRMED",
                "version": detail2["policy"],
                "proposal_id": detail2["proposal"]["id"],
            },
        )
        with pytest.raises(FirewallBlocked):
            client.resume_request(req_id2, wait_for_approval=False)

        # 6. Timeout while still WAITING raises ApprovalPending.
        with pytest.raises(ApprovalPending) as pending3:
            client.request(write_gid, "files.update", {"text": "Bekleyen metin"})
        with pytest.raises(ApprovalPending, match="timed out"):
            client.resume_request(
                pending3.value.request_id,
                wait_for_approval=True,
                poll_interval=0.01,
                poll_timeout=0.02,
            )

        # 7. UNKNOWN stage raises AgentGateError (never blindly retries).
        with e.sessions() as db:
            job = db.get(Job, pending3.value.request_id)
            job.stage = "UNKNOWN"
            db.commit()
        with pytest.raises(AgentGateError, match="UNKNOWN"):
            client.resume_request(pending3.value.request_id, wait_for_approval=False)
