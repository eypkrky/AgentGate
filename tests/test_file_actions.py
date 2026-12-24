"""The filesystem, rather than an HTTP status alone, is the final assertion."""

import os
import secrets
from unittest.mock import patch

import pytest
from test_actions import call, delegated, grant, review_as
from test_actions import desktop as desktop
from test_workspace import env as env

from app.product.desktop import text_creator
from app.product.proposals import Proposals
from app.product.recovery import sweep
from app.product.store import Grant, Job, now
from app.product.tools import Registry

TEXT = "  İlk not\n<script>paylaşma</script>  \n"


@pytest.fixture
def creator(desktop):
    e = desktop
    e.app.state.registry = Registry([e.reader, text_creator(e.folder)])
    e.path = e.folder / "yeni.txt"
    e.g = grant(e, "files.create", e.path.name, review=False)
    _, e.lead = e.create("lead", "reviewer")
    return e


def propose(e, text=TEXT, **kwargs):
    return call(e, "files.create", e.g, arguments={"text": text}, **kwargs)


def approve(e, job, *, token=None):
    if token is None:
        token = e.lead.get("/v1/requests/" + job).json()["proposal"]["id"]
    return e.lead.post(
        "/v1/reviews/" + job + "/decision",
        json={
            "version": 1,
            "approve": True,
            "reason": "VERIFIED",
            "proposal_id": token,
        },
    )


def execute(e, job, *, body=None, client=None):
    return (client or e.staff).post("/v1/requests/" + job + "/execute", json=body or {})


def test_create_exact_preview_once_no_history(creator):
    e = creator
    key = secrets.token_hex(16)
    pending = propose(e, key=key)
    assert pending.status_code == 202 and pending.json()["decision"] == "APPROVAL"
    job = pending.json()["id"]
    path = "/v1/requests/" + job
    assert not e.path.exists() and list(e.folder.iterdir()) == [e.file]
    assert execute(e, job).status_code == 409
    assert review_as(e.staff, job).status_code == 403
    assert review_as(e.lead, job).status_code == 409
    assert approve(e, job, token="0" * 32).status_code == 409
    assert propose(e, "alternate", key=key).status_code == 409
    assert propose(e, key=key).json()["id"] == job
    preview = e.lead.get(path).json()["proposal"]
    assert preview["text"] == TEXT and preview["bytes"] == len(TEXT.encode())
    for client in (e.staff, e.admin):
        assert "proposal" not in client.get(path).json()
    assert "paylaşma" not in e.lead.get("/v1/state").text
    assert approve(e, job, token=preview["id"]).status_code == 200
    assert not e.path.exists()
    assert execute(e, job, body={"arguments": {"text": "alternate"}}).status_code == 422
    assert not e.path.exists()
    result = execute(e, job)
    assert result.status_code == 200 and result.json()["stage"] == "SUCCESS", (
        result.text
    )
    assert "paylaşma" not in result.text
    assert e.path.read_bytes() == TEXT.encode()
    assert execute(e, job).status_code == 409
    assert propose(e, key=key).json()["replayed"]
    assert "paylaşma" not in e.lead.get(path).text
    with e.sessions() as db:
        saved = db.get(Job, job)
        assert "paylaşma" not in str(saved.risk)
        assert not e.app.state.proposals.get(saved)
    assert not list(e.folder.glob(".agentgate-*"))


def test_create_denies_overwrite_and_bad_input(creator):
    e = creator
    for args in (
        {},
        {"text": " \n"},
        {"text": False},
        {"text": "\0"},
        {"text": "a\u202e"},
        {"text": "ü" * 32769},
        {"text": TEXT, "path": "other.txt"},
    ):
        assert call(e, "files.create", e.g, arguments=args).status_code == 403
    assert call(e, "files.read", e.g).status_code == 403
    assert (
        call(e, "files.create", grant(e), arguments={"text": "new"}).status_code == 403
    )
    assert propose(e, task="create").status_code == 403
    assert not e.path.exists()
    pending = propose(e, "a" * 65536)
    assert pending.status_code == 202, pending.text
    job = pending.json()["id"]
    assert approve(e, job).status_code == 200
    e.path.write_bytes(b"keep")
    conflict = execute(e, job)
    assert conflict.status_code == 409 and conflict.json()["code"] == "FILE_EXISTS"
    assert propose(e).json()["code"] == "FILE_EXISTS"
    assert e.path.read_bytes() == b"keep" and not list(e.folder.glob(".agentgate-*"))


def test_create_rejected_revoked_or_lost_never_writes(creator):
    e = creator
    job = propose(e).json()["id"]
    assert review_as(e.lead, job, False).status_code == 200
    assert execute(e, job).status_code == 409
    job = propose(e).json()["id"]
    assert approve(e, job).status_code == 200
    e.app.state.proposals = Proposals()
    sweep(e.sessions, e.app.state.proposals)
    assert execute(e, job).status_code == 409
    assert e.staff.get("/v1/requests/" + job).json()["code"] == "PROPOSAL_LOST"
    job = propose(e).json()["id"]
    assert approve(e, job).status_code == 200
    assert e.admin.post("/v1/grants/" + e.g + "/revoke").status_code == 200
    assert execute(e, job).status_code == 409
    assert not e.path.exists()


def test_create_delegated_and_expiry(creator):
    e = creator
    key = e.admin.post("/v1/agents/" + e.agent + "/rotate").json()["key"]
    client = delegated(e, key, e.g)
    forbidden = delegated(e, key, grant(e))
    assert propose(e, client=forbidden).status_code == 403
    job = propose(e, client=client).json()["id"]
    assert approve(e, job).status_code == 200
    assert execute(e, job, client=forbidden).status_code == 404
    with e.sessions() as db:
        db.get(Grant, e.g).expiry = now() - 1
        db.commit()
    assert execute(e, job, client=client).status_code == 409
    assert not e.path.exists()


def test_creation_error_and_link_do_not_change_any_file(creator):
    e = creator
    job = propose(e).json()["id"]
    assert approve(e, job).status_code == 200
    with patch("app.product.desktop.os.fsync", side_effect=OSError("secret detail")):
        result = execute(e, job)
    assert (
        result.json()["code"] == "WRITE_FAILED" and "secret detail" not in result.text
    )
    assert not e.path.exists() and not list(e.folder.glob(".agentgate-*"))
    job = propose(e).json()["id"]
    assert approve(e, job).status_code == 200
    os.link(e.file, e.path)
    assert execute(e, job).status_code == 409
    assert e.file.read_text(encoding="utf8") == "Çalışma notu"
    assert e.path.samefile(e.file)
