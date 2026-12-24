"""Sample upstream MCP stdio server for testing AgentGate proxy & credential brokering.

Speaks standard MCP JSON-RPC 2.0 (initialize, notifications/initialized, tools/list, tools/call).
Run with: python -m examples.sample_upstream_mcp
"""

import json
import os
import sys


def _reply(msg_id, result):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result}) + "\n")
    sys.stdout.flush()


def _error(msg_id, code, message):
    sys.stdout.write(
        json.dumps(
            {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}
        )
        + "\n"
    )
    sys.stdout.flush()


def handle_call(name: str, arguments: dict) -> dict:
    secret = os.getenv("SAMPLE_UPSTREAM_SECRET", "")
    if not secret:
        return {
            "isError": True,
            "content": [{"type": "text", "text": "Missing server credential"}],
        }
    resource = str(arguments.get("_resource", "default"))
    if name == "lookup_note":
        topic = str(arguments.get("topic", ""))
        return {
            "content": [
                {
                    "type": "text",
                    "text": f"[{resource}] Konu '{topic}' için doğrulanmış yanıt (auth_ok={len(secret) > 0}).",
                }
            ]
        }
    if name == "post_ticket":
        summary = str(arguments.get("summary", ""))
        return {
            "content": [
                {
                    "type": "text",
                    "text": f"[{resource}] Talep kaydedildi: {summary}",
                }
            ]
        }
    return {
        "isError": True,
        "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
    }


def main():
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        method = msg.get("method")
        msg_id = msg.get("id")
        if method == "initialize":
            _reply(
                msg_id,
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "SampleKnowledgeBase", "version": "1.0.0"},
                },
            )
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            _reply(
                msg_id,
                {
                    "tools": [
                        {
                            "name": "lookup_note",
                            "description": "Lookup a note by topic.",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"topic": {"type": "string"}},
                                "required": ["topic"],
                            },
                        },
                        {
                            "name": "post_ticket",
                            "description": "Submit a support ticket summary.",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"summary": {"type": "string"}},
                                "required": ["summary"],
                            },
                        },
                    ]
                },
            )
        elif method == "tools/call":
            params = msg.get("params") or {}
            _reply(msg_id, handle_call(params.get("name", ""), params.get("arguments") or {}))
        elif msg_id is not None:
            _error(msg_id, -32601, f"Unsupported method: {method}")


if __name__ == "__main__":
    main()
