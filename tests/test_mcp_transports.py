"""Exercise actual MCP sessions in addition to the existing one-shot JSON-RPC tests."""

import json
import sys
import textwrap

import httpx
import pytest
from fastapi.testclient import TestClient

from app.product import mcp_proxy
from app.product.source import SourceError


def _stdio(tmp_path, script, *, classification="read_trusted"):
    server = tmp_path / "server.py"
    server.write_text(textwrap.dedent(script), encoding="utf-8")
    manifest = {
        "notes": {
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-B", str(server)],
            "tools": {
                "lookup": {"allowed_args": ["topic"], "classification": classification}
            },
        }
    }
    return mcp_proxy.build_upstream_tools(manifest)[0]


def test_stdio_fastmcp_waits_for_async_result(tmp_path):
    pytest.importorskip("mcp")
    tool = _stdio(
        tmp_path,
        """
        import asyncio
        from pathlib import Path
        from mcp.server.fastmcp import FastMCP
        server = FastMCP("Notes")

        @server.tool()
        async def lookup(topic: str) -> str:
            with Path(__file__).with_suffix(".out").open("a", encoding="utf-8") as f:
                f.write(topic)
            await asyncio.sleep(0.15)
            return "ok:" + topic

        server.run(transport="stdio")
        """,
        classification="write",
    )
    assert tool.run("kb", {"topic": "notlar"}) == {"text": "ok:notlar"}
    assert (tmp_path / "server.out").read_text(encoding="utf-8") == "notlar"


_HANDSHAKE = """
import sys, json
from pathlib import Path
assert json.loads(input())["method"] == "initialize"
print(json.dumps({"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2024-11-05"}}), flush=True)
assert json.loads(input())["method"] == "notifications/initialized"
assert json.loads(input())["method"] == "tools/call"
Path(__file__).with_suffix(".out").write_text("called")
"""


@pytest.mark.parametrize(
    "reply",
    [
        "",
        "print('x' * 70000)",
        """print('{"jsonrpc":"2.0","id":3,"result":{"ok":true}}')""",
    ],
)
def test_stdio_unconfirmed_writes_are_unknown(tmp_path, reply):
    tool = _stdio(tmp_path, _HANDSHAKE + reply, classification="egress")
    with pytest.raises(SourceError, match="^WRITE_UNKNOWN$"):
        tool.run("kb", {})
    assert (tmp_path / "server.out").read_text() == "called"


@pytest.mark.parametrize(
    "after_dispatch,expected", [(False, "SOURCE_TIMEOUT"), (True, "WRITE_UNKNOWN")]
)
def test_stdio_timeout_is_bounded_and_respects_dispatch(
    tmp_path, monkeypatch, after_dispatch, expected
):
    monkeypatch.setattr(mcp_proxy, "STDIO_TIMEOUT", 1)
    script = (_HANDSHAKE if after_dispatch else "") + "import time; time.sleep(30)"
    tool = _stdio(tmp_path, script, classification="exec")
    with pytest.raises(SourceError, match=f"^{expected}$"):
        tool.run("kb", {})
    assert (tmp_path / "server.out").exists() == after_dispatch


def _http(handler, *, transport="streamable-http", classification="write"):
    manifest = {
        "notes": {
            "transport": transport,
            "url": "http://127.0.0.1:8765/mcp",
            "tools": {
                "lookup": {"allowed_args": ["topic"], "classification": classification}
            },
        }
    }
    return mcp_proxy.build_upstream_tools(
        manifest, transports={"notes": httpx.MockTransport(handler)}
    )[0]


@pytest.mark.parametrize(
    "json_response,stateless", [(True, False), (False, False), (True, True)]
)
def test_http_real_fastmcp_lifecycle(json_response, stateless):
    pytest.importorskip("mcp")
    from mcp.server.fastmcp import FastMCP

    server = FastMCP("Notes", json_response=json_response, stateless_http=stateless)
    calls = []
    methods = []
    sessions = []

    @server.tool()
    async def lookup(topic: str) -> str:
        calls.append(topic)
        return "ok:" + topic

    with TestClient(
        server.streamable_http_app(), base_url="http://127.0.0.1:8765"
    ) as client:

        def relay(request):
            methods.append(
                "DELETE"
                if request.method == "DELETE"
                else json.loads(request.content)["method"]
            )
            sessions.append(request.headers.get("Mcp-Session-Id"))
            response = client.request(
                request.method,
                str(request.url),
                headers=dict(request.headers),
                content=request.content,
            )
            return httpx.Response(
                response.status_code, headers=response.headers, content=response.content
            )

        assert _http(relay).run("kb", {"topic": "örnek"}) == {"text": "ok:örnek"}
    assert calls == ["örnek"]
    assert methods == ["initialize", "notifications/initialized", "tools/call"] + (
        [] if stateless else ["DELETE"]
    )
    assert sessions[0] is None
    if stateless:
        assert set(sessions) == {None}
    else:
        assert sessions[1] and len(set(sessions[1:])) == 1


@pytest.mark.parametrize(
    "failure,expected",
    [
        (httpx.ConnectError("down"), "SOURCE_DOWN"),
        (httpx.ConnectTimeout("down"), "SOURCE_TIMEOUT"),
        (httpx.ReadTimeout("late"), "WRITE_UNKNOWN"),
        (httpx.ReadError("gone"), "WRITE_UNKNOWN"),
        (httpx.Response(200, content=b""), "WRITE_UNKNOWN"),
        (httpx.Response(200, json={"id": 3, "result": {}}), "WRITE_UNKNOWN"),
        (
            httpx.Response(200, json={"id": 1, "result": {"isError": True}}),
            "SOURCE_ERROR",
        ),
        (httpx.Response(202), "WRITE_UNKNOWN"),
        (httpx.Response(500), "WRITE_UNKNOWN"),
        (httpx.Response(429), "SOURCE_BUSY"),
        (httpx.Response(403), "SOURCE_AUTH"),
    ],
)
def test_http_write_distinguishes_ambiguous_and_confirmed_failures(failure, expected):
    methods = []

    def handler(request):
        methods.append(json.loads(request.content)["method"])
        if isinstance(failure, Exception):
            raise failure
        return failure

    with pytest.raises(SourceError, match=f"^{expected}$"):
        _http(handler, transport="http").run("kb", {})
    assert methods == ["tools/call"]


def test_initialize_failure_does_not_send_tool_call():
    methods = []

    def handler(request):
        methods.append(json.loads(request.content)["method"])
        raise httpx.ReadTimeout("timeout")

    with pytest.raises(SourceError, match="^SOURCE_TIMEOUT$"):
        _http(handler).run("kb", {})
    assert methods == ["initialize"]


def test_streamable_lost_reply_closes_session_without_repeating_call():
    methods = []

    def handler(request):
        if request.method == "DELETE":
            methods.append("DELETE")
            return httpx.Response(204)
        method = json.loads(request.content)["method"]
        methods.append(method)
        if method == "initialize":
            return httpx.Response(
                200,
                headers={"Mcp-Session-Id": "temporary"},
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {"protocolVersion": "2025-06-18"},
                },
            )
        assert request.headers.get("Mcp-Session-Id") == "temporary"
        if method == "notifications/initialized":
            return httpx.Response(202)
        raise httpx.ReadTimeout("lost")

    with pytest.raises(SourceError, match="^WRITE_UNKNOWN$"):
        _http(handler).run("kb", {})
    assert methods == [
        "initialize",
        "notifications/initialized",
        "tools/call",
        "DELETE",
    ]


def test_read_timeout_remains_read_failure():
    def handler(request):
        raise httpx.ReadTimeout("timeout")

    with pytest.raises(SourceError, match="^SOURCE_TIMEOUT$"):
        _http(handler, transport="http", classification="read_untrusted").run("kb", {})
