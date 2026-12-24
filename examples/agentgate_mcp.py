"""Run with python -m examples.agentgate_mcp. No outbound credentials from the model."""

import os
import secrets

import httpx
from mcp.server.fastmcp import FastMCP

from examples.request_status import submit

mcp = FastMCP("AgentGate")


@mcp.tool()
def assigned_order_status() -> dict[str, str]:
    """Read the assigned order's current status once. Only run on an explicit status request."""
    try:
        data = submit(
            os.environ["AGENTGATE_AGENT_ID"],
            os.environ["AGENTGATE_ASSIGNMENT"],
            secrets.token_hex(16),
        )
    except (httpx.HTTPError, KeyError, ValueError):
        return {
            "stage": "UNAVAILABLE",
            "message": "İstek doğrulanamadı. Yetki ve işlem geçmişini kontrol edin.",
        }
    response = {"stage": data.get("stage"), "request": data.get("id")}
    if data.get("result"):
        response["status"] = data["result"]["status"]
    return response


if __name__ == "__main__":
    mcp.run(transport="stdio")
