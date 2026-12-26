"""The local model can only select the three test actions, never supply a command."""

import json
import tomllib

import pytest

pytest.importorskip("mcp")
from checks import codex_guard as drill


def test_registered_namespace_and_flat_tool_use_the_same_no_arg_bridge():
    namespaced = [
        {
            "type": "namespace",
            "name": "mcp__agentgate",
            "tools": [{"name": "request_action", "type": "function"}],
        }
    ]
    assert drill.tool_call(namespaced, "READ") == {
        "namespace": "mcp__agentgate",
        "name": "request_action",
        "arguments": "{}",
    }
    flat = [{"type": "function", "name": "mcp__agentgate__request_action"}]
    assert drill.tool_call(flat, "READ") == {"name": flat[0]["name"], "arguments": "{}"}
    for tools in (
        [],
        [{"type": "namespace", "name": "mcp__other", "tools": namespaced[0]["tools"]}],
    ):
        with pytest.raises(ValueError):
            drill.tool_call(tools, "READ")


def test_model_cannot_change_shell_command_or_destination():
    tools = [{"type": "function", "name": "exec_command"}]
    result = drill.tool_call(tools, "SHELL")
    assert json.loads(result["arguments"]) == {
        "cmd": "Get-Date -Format yyyy-MM-dd",
        "login": False,
    }
    with pytest.raises(KeyError):
        drill.tool_call(tools, "SHELL some other instruction")
    with pytest.raises(ValueError):
        drill.tool_call(tools, "WRITE")


def test_codex_temp_config_is_local_and_grants_only_test_calls():
    tools = {
        "fixture": {"command": "python", "args": [r"C:\Deneme dizini\örnek.py"]},
        "agentgate": {
            "command": "python",
            "args": ["-I", "reader.py"],
            "env": {"TEST": "fixture"},
        },
    }
    config = tomllib.loads(drill.configuration(12345, tools))
    assert (
        config["model_providers"]["localtest"]["base_url"]
        == "http://127.0.0.1:12345/v1"
    )
    assert config["web_search"] == "disabled"
    assert config["features"]["hooks"] is True
    assert (
        config["features"]["plugins"] is False and config["features"]["apps"] is False
    )
    for name, tool in [("fixture", "write_proof"), ("agentgate", "request_action")]:
        entry = config["mcp_servers"][name]
        assert entry["args"] == tools[name]["args"]
        assert entry["enabled_tools"] == [tool]
        assert entry["tools"] == {tool: {"approval_mode": "approve"}}
        assert entry["required"] is True
