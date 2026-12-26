"""Standalone synchronous PreToolUse filter. Run with Python -I -S, no package imports."""

import hmac
import http.client
import json
import re
import secrets
import sys
from pathlib import Path

KEY_FILE = Path(__file__).resolve().parents[2] / ".local" / "guard.key"
CLIENTS = ("claude", "codex", "antigravity")
BRIDGE = ("request_action", "check_action", "execute_approved")
CATEGORIES = (*BRIDGE, "shell", "file", "network", "other", "invalid")
LIMIT = 512 * 1024
DENIAL = "AgentGate: Direct tool access denied. Use the assigned AgentGate MCP action."
UNAVAILABLE = "AgentGate: Local verification unavailable. Tool blocked."


def classify(client, event):
    """Discard all client-provided strings except exact known tool identifiers."""
    if not isinstance(event, dict):
        return "invalid"
    if client == "antigravity":
        call = event.get("toolCall")
        if event.get("hookEventName") != "PreToolUse" or not isinstance(call, dict):
            return "invalid"
        name, args = call.get("name"), call.get("args")
        prefix = "mcp_agentgate_"
    elif client in ("claude", "codex"):
        if event.get("hook_event_name") != "PreToolUse":
            return "invalid"
        name, args = event.get("tool_name"), event.get("tool_input")
        prefix = "mcp__agentgate__"
    else:
        return "invalid"
    if not isinstance(name, str) or not name or not isinstance(args, dict):
        return "invalid"
    if name in (
        "Bash",
        "PowerShell",
        "exec_command",
        "run_command",
        "send_command_input",
    ):
        return "shell"
    if name in (
        "Read",
        "Write",
        "Edit",
        "MultiEdit",
        "apply_patch",
        "read_file",
        "write_file",
        "edit_file",
        "view_file",
        "write_to_file",
        "replace_file_content",
    ):
        return "file"
    if name in (
        "WebFetch",
        "WebSearch",
        "web_search",
        "read_url_content",
        "search_web",
    ):
        return "network"
    if name.startswith(prefix):
        # Antigravity adds this display label to PreToolUse even for zero-input
        # MCP calls. Validate the remaining arguments without rewriting the event.
        if client == "antigravity" and "toolSummary" in args:
            if not isinstance(args["toolSummary"], str):
                return "invalid"
            args = {key: value for key, value in args.items() if key != "toolSummary"}
        action = name[len(prefix) :]
        if re.fullmatch(r"grant_[0-9a-f]{12}", action):
            # firewall_mcp validates the grant and its arguments on the server.
            return "request_action"
        if action in ("check_request", "execute_approved") and set(args) == {
            "request_id"
        }:
            if isinstance(args["request_id"], str) and re.fullmatch(
                r"[0-9a-f]{32}", args["request_id"]
            ):
                return "check_action" if action == "check_request" else action
            return "invalid"
    for action in BRIDGE:
        if name == prefix + action:
            if not args:
                return action
            if (
                action == "request_action"
                and set(args) == {"text"}
                and isinstance(args["text"], str)
                and args["text"].strip()
                and len(args["text"].encode("utf-8")) <= 65536
            ):
                return action
            return "invalid"
    return "other"


def read_key(path):
    with path.open("rb") as stream:
        key = stream.read(33)
    if len(key) != 32:
        raise ValueError("Invalid local guard key")
    return key


def signature(key, *fields):
    return hmac.digest(key, "|".join(fields).encode("ascii"), "sha256").hex()


def check(client, category, key, *, port=8765):
    nonce = secrets.token_hex(16)
    body = json.dumps({"client": client, "category": category, "nonce": nonce})
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request(
            "POST",
            "/v1/local-agents/check",
            body,
            headers={
                "Content-Type": "application/json",
                "X-AgentGate": "1",
                "X-Guard": signature(key, "request", client, category, nonce),
            },
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Local service unavailable")
        raw = response.read(1025)
        if len(raw) > 1024:
            raise ValueError("Oversized local reply")
        data = json.loads(raw, object_pairs_hook=unique_pairs)
        decision = data["decision"]
        if decision not in ("pass", "block") or not hmac.compare_digest(
            signature(key, "reply", client, category, nonce, decision), data["proof"]
        ):
            raise ValueError("Invalid local response")
        # The local service may tighten the policy, never open a direct tool.
        return decision == "pass" and category in BRIDGE
    finally:
        conn.close()


def unique_pairs(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate property")
    return data


def verdict(client, reason):
    if client == "antigravity":
        return (
            {"decision": "deny", "reason": reason} if reason else {"decision": "allow"}
        )
    if not reason:
        return {}  # Never grant permission or replace the caller's input.
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def evaluate(client, raw, *, path=KEY_FILE, port=8765):
    try:
        if client not in CLIENTS or len(raw) > LIMIT:
            return verdict(client, DENIAL)
        event = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs)
        category = classify(client, event)
        if category == "invalid":
            return verdict(client, DENIAL)
        allowed = check(client, category, read_key(path), port=port)
        return verdict(client, None if allowed else DENIAL)
    except Exception:
        # Clients may interpret a nonzero process exit as permission to continue.
        return verdict(client, UNAVAILABLE)


if __name__ == "__main__":
    client = sys.argv[1] if len(sys.argv) == 2 else ""
    try:
        result = evaluate(client, sys.stdin.buffer.read(LIMIT + 1))
    except Exception:
        result = verdict(client, UNAVAILABLE)
    print(json.dumps(result))
