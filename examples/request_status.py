"""Minimal delegated caller. Credentials come from the environment, never from an LLM."""

import os
import secrets

import httpx


def submit(agent, assignment, request_key):
    base = os.environ.get("AGENTGATE_ORIGIN", "http://127.0.0.1:8765")
    if not (base.startswith("https://") or base == "http://127.0.0.1:8765"):
        raise ValueError("HTTPS gerekli.")
    with httpx.Client(
        base_url=base,
        timeout=15,
        follow_redirects=False,
        trust_env=False,
        headers={
            "X-AgentGate": "1",
            "Authorization": "Bearer " + os.environ["AGENTGATE_DELEGATION"],
            "X-Agent-Key": os.environ["AGENTGATE_AGENT_KEY"],
        },
    ) as client:
        res = client.post(
            "/v1/requests",
            headers={"Idempotency-Key": request_key},
            json={
                "agent": agent,
                "assignment": assignment,
                "tool": "orders.get_status",
            },
        )
        body = res.json()
        if res.status_code == 202:
            return client.get("/v1/requests/" + body["id"]).raise_for_status().json()
        res.raise_for_status()
        return body


if __name__ == "__main__":
    key = os.environ.get("AGENTGATE_REQUEST_KEY", secrets.token_hex(16))
    print("İstek anahtarı", key)
    result = submit(
        os.environ["AGENTGATE_AGENT_ID"], os.environ["AGENTGATE_ASSIGNMENT"], key
    )
    print(result.get("id"), result.get("stage"), result.get("code"))
