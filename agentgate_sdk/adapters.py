"""Adapters for OpenAI function calling, LangChain, CrewAI, and plain Python agents."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .client import AgentGateClient


def wrap_tool(
    client: AgentGateClient,
    *,
    assignment: str,
    tool: str,
    arg_name: str | None = None,
    wait_for_approval: bool = False,
):
    """Return a plain callable that routes every call through AgentGate."""

    def _call(value: Any = None, **kwargs) -> dict:
        args: dict[str, Any] = {}
        if isinstance(value, dict) and not kwargs:
            args = dict(value)
        elif arg_name is not None and value is not None:
            args[arg_name] = value
        if kwargs:
            args.update(kwargs)
        return client.request(
            assignment,
            tool,
            args,
            wait_for_approval=wait_for_approval,
        )

    return _call


def as_openai_tool(
    client: AgentGateClient,
    *,
    assignment: str,
    tool: str,
    name: str,
    description: str,
    parameters: dict | None = None,
    wait_for_approval: bool = False,
) -> dict:
    """Return an OpenAI/Gemini-style function schema paired with a guarded callable."""
    schema = {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": parameters or {"type": "object", "properties": {}},
        },
    }
    return {
        "schema": schema,
        "call": wrap_tool(
            client,
            assignment=assignment,
            tool=tool,
            wait_for_approval=wait_for_approval,
        ),
    }


@dataclass
class AgentGateTool:
    """Duck-typed LangChain-compatible tool when langchain_core is not installed."""

    name: str
    description: str
    _fn: Any

    def invoke(self, tool_input: Any) -> dict:
        return self._fn(tool_input)

    def run(self, tool_input: Any) -> dict:
        return self._fn(tool_input)


def as_langchain_tool(
    client: AgentGateClient,
    *,
    assignment: str,
    tool: str,
    name: str,
    description: str,
    arg_name: str | None = None,
    wait_for_approval: bool = False,
):
    fn = wrap_tool(
        client,
        assignment=assignment,
        tool=tool,
        arg_name=arg_name,
        wait_for_approval=wait_for_approval,
    )
    try:
        from langchain_core.tools import StructuredTool

        return StructuredTool.from_function(func=fn, name=name, description=description)
    except ImportError:
        return AgentGateTool(name=name, description=description, _fn=fn)


@dataclass
class AgentGateCrewTool:
    """CrewAI-compatible tool wrapper enforcing AgentGate policies."""

    name: str
    description: str
    _fn: Any

    def _run(self, **kwargs) -> dict:
        return self._fn(**kwargs)

    def run(self, **kwargs) -> dict:
        return self._fn(**kwargs)


def as_crewai_tool(
    client: AgentGateClient,
    *,
    assignment: str,
    tool: str,
    name: str,
    description: str,
    wait_for_approval: bool = False,
) -> AgentGateCrewTool:
    fn = wrap_tool(
        client,
        assignment=assignment,
        tool=tool,
        wait_for_approval=wait_for_approval,
    )
    return AgentGateCrewTool(name=name, description=description, _fn=fn)
