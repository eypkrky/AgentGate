"""Durable gateway outcomes across policy changes, retries and uncertain delivery."""

import hashlib
import json

import pytest
from test_actions import call, grant
from test_actions import desktop as desktop
from test_file_actions import approve, execute, propose
from test_file_actions import creator as creator
from test_workspace import env as env

from app.product import gateway
from app.product.mcp_proxy import build_upstream_tools
from app.product.source import SourceError
from app.product.store import BudgetUsage, FileVersion, Job
from app.product.tools import Registry


def _set_budget(e, tokens=100, cost=0.10):
    saved = e.admin.post(
        f"/v1/agents/{e.agent}/budget",
        json={"max_tokens_day": tokens, "max_usd_day": cost},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


@pytest.mark.parametrize("lower", [{"tokens": 50}, {"cost": 0.079999}, {}])
def test_approved_write_rechecks_current_budget_once(creator, lower):
    e = creator
    _set_budget(e)
    job = propose(e, usage={"tokens": 80, "cost_usd": 0.08}).json()["id"]
    assert approve(e, job).status_code == 200
    saved = _set_budget(e, **(lower or {"tokens": 80, "cost": 0.08}))
    assert (saved["used_tokens_24h"], saved["used_micro_usd_24h"]) == (80, 80000)
    response = execute(e, job)
    if lower:
        assert response.status_code == 409
        detail = e.staff.get("/v1/requests/" + job).json()
        assert (detail["stage"], detail["code"]) == ("CANCELLED", "BUDGET_LIMIT")
        assert not e.path.exists()
    else:
        assert response.status_code == 200
        assert e.path.exists()
    with e.sessions() as db:
        assert db.query(BudgetUsage).count() == 1


def test_reduced_budget_after_claim_releases_write_reservation(creator, monkeypatch):
    e = creator
    _set_budget(e)
    job = propose(e, usage={"tokens": 80}).json()["id"]
    assert approve(e, job).status_code == 200
    original = gateway.execute_write

    def lower_after_claim(*args):
        _set_budget(e, tokens=50)
        return original(*args)

    monkeypatch.setattr(gateway, "execute_write", lower_after_claim)
    assert execute(e, job).status_code == 409
    assert not e.path.exists()
    with e.sessions() as db:
        assert db.get(Job, job).code == "BUDGET_LIMIT"
        assert db.query(FileVersion).filter_by(operation=job).one().state == "FAILED"


def _proxy(e, minimum, handler):
    manifest = {
        "docs": {
            "tools": {
                "reply": {
                    "classification": "egress",
                    "minimum": minimum,
                    "allowed_args": ["body", "tags"],
                }
            }
        }
    }
    tools = build_upstream_tools(manifest, handlers={"mcp_docs.reply": handler})
    e.app.state.registry = Registry(tools)
    return grant(e, "mcp_docs.reply", "ticket-1")


@pytest.mark.parametrize("minimum", ["MONITOR", "APPROVAL"])
def test_uncertain_delivery_is_not_retried(creator, minimum):
    e = creator
    writes = []

    def deliver(resource, arguments):
        writes.append(resource)
        raise SourceError("WRITE_UNKNOWN")

    gid = _proxy(e, minimum, deliver)

    def send():
        return call(
            e, "mcp_docs.reply", gid, key="lost-response-001", arguments={"body": "Ok"}
        )

    response = send()
    job = response.json()["id"]
    if minimum == "APPROVAL":
        assert response.status_code == 202 and not writes
        assert approve(e, job).status_code == 200
        response = execute(e, job)
    assert response.status_code == 503
    assert response.json()["stage"] == "UNKNOWN"
    assert response.json()["code"] == "WRITE_UNKNOWN"
    replay = send()
    assert replay.status_code == 503 and replay.json()["replayed"]
    assert replay.json()["stage"] == "UNKNOWN"
    assert writes == ["ticket-1"]


def test_argument_order_and_v2_compatibility(env):
    writes = []

    def deliver(resource, arguments):
        writes.append(resource)
        return {"text": "Ok"}

    gid = _proxy(env, "MONITOR", deliver)
    replay_id = "arguments-order-001"
    args = {"tags": ["a", "b"], "body": "İyi"}

    def send(arguments):
        return call(env, "mcp_docs.reply", gid, key=replay_id, arguments=arguments)

    first = send(args).json()
    replay = send({"body": "İyi", "tags": ["a", "b"]})
    assert replay.status_code == 200 and replay.json()["id"] == first["id"]
    assert send({**args, "tags": ["b", "a"]}).status_code == 409
    payload = {
        "assignment": gid,
        "agent": env.agent,
        "tool": "mcp_docs.reply",
        "arguments": args,
        "task": None,
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    with env.sessions() as db:
        job = db.get(Job, first["id"])
        assert job.signature.startswith("v3:")
        job.signature = "v2:" + hashlib.sha256(raw.encode()).hexdigest()
        db.commit()
    assert send(args).json()["replayed"]
    assert send({**args, "body": "Different"}).status_code == 409
    assert writes == ["ticket-1"]


def test_unversioned_retries_preserve_usage_and_old_float_encoding(desktop):
    e = desktop
    gid = grant(e)
    # Recorded wire formats are literal so a serializer change cannot mask a mismatch.
    cases = [
        ("", None, {"tokens": 1}, None),
        (
            ',"usage":{"tokens":5,"cost_usd":0.0}',
            {"tokens": 5, "cost_usd": 0.0},
            {"tokens": 5},
            None,
        ),
        (
            ',"usage":{"tokens":5,"cost_usd":null}',
            {"tokens": 5},
            {"tokens": 5, "cost_usd": 0.0},
            None,
        ),
        (
            ',"usage":{"tokens":0,"cost_usd":0.0}',
            {"tokens": 0, "cost_usd": 0.0},
            {"tokens": 0},
            None,
        ),
        (
            ',"usage":{"tokens":5,"cost_usd":1e-6,"source":"reported"}',
            {"tokens": 5, "cost_usd": 0.000001},
            {"tokens": 5, "cost_usd": 0.000002},
            {"tokens": 5, "cost_usd": 0.000001, "source": "reported"},
        ),
        (
            ',"usage":{"tokens":5,"cost_usd":0.0}',
            {"tokens": 5},
            {"tokens": 6},
            {"tokens": 5, "cost_usd": 0.0},
        ),
    ]
    for index, (suffix, same, changed, old_budget) in enumerate(cases):
        key = f"historical-retry-{index}"
        first = call(e, "files.read", gid, key=key, usage=same)
        assert first.status_code == 200, first.text
        raw = (
            f'{{"assignment":"{gid}","agent":"{e.agent}","tool":"files.read",'
            '"task":null' + suffix + "}"
        )
        with e.sessions() as db:
            job = db.get(Job, first.json()["id"])
            job.signature = hashlib.sha256(raw.encode()).hexdigest()
            if old_budget:
                job.risk = {**job.risk, "budget": old_budget}
            db.commit()
            usage_count = db.query(BudgetUsage).count()
        replay = call(e, "files.read", gid, key=key, usage=same)
        assert replay.status_code == 200 and replay.json()["replayed"]
        assert replay.json()["id"] == first.json()["id"]
        assert call(e, "files.read", gid, key=key, usage=changed).status_code == 409
        with e.sessions() as db:
            assert db.query(BudgetUsage).count() == usage_count
