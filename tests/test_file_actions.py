"""The filesystem, rather than an HTTP status alone, is the final assertion."""

import os
import secrets
from unittest.mock import patch

import pytest
from test_actions import call, delegated, grant, review_as
from test_actions import desktop as desktop
from test_workspace import env as env

from app.product.desktop import text_creator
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
    e.app.state.proposals.discard(job)
    sweep(e.sessions, e.app.state.proposals)
    assert execute(e, job).status_code == 409
    assert e.staff.get("/v1/requests/" + job).json()["code"] == "PROPOSAL_LOST"
    job = propose(e).json()["id"]
    assert approve(e, job).status_code == 200
    assert e.admin.post("/v1/grants/" + e.g + "/revoke").status_code == 200
    assert execute(e, job).status_code == 409
    assert not e.path.exists()


@pytest.mark.parametrize("ready", [False, True])
def test_other_worker_cannot_cancel_or_consume_live_proposal(creator, ready):
    from fastapi.testclient import TestClient
    from test_workspace import BASE

    from app.product.main import create_app

    e = creator
    job = propose(e).json()["id"]
    url = "/v1/requests/" + job
    token = e.lead.get(url).json()["proposal"]["id"]
    if ready:
        assert approve(e, job, token=token).status_code == 200
    other = create_app(e.sessions, e.source, tools=e.app.state.registry.tools.values())
    client = e.staff if ready else e.lead
    with TestClient(
        other, base_url=BASE, cookies=client.cookies, headers={"X-AgentGate": "1"}
    ) as peer:
        sweep(e.sessions, other.state.proposals)
        view = peer.get(url).json()
        assert view["proposal_elsewhere"] is True
        assert "proposal" not in view and "proposal_owner" not in view
        if ready:
            denied = peer.post(url + "/execute", json={})
        else:
            denied = peer.post(
                "/v1/reviews/" + job + "/decision",
                json=dict(version=1, approve=True, reason="VERIFIED", proposal_id=token),
            )
        assert denied.status_code == 409 and "korunuyor" in denied.json()["detail"]
        assert not e.path.exists()
        assert e.staff.get(url).json()["stage"] == ("READY" if ready else "WAITING")
        if not ready:
            assert approve(e, job, token=token).status_code == 200
        assert execute(e, job).json()["stage"] == "SUCCESS"
        assert execute(e, job).status_code == 409
        assert e.path.read_bytes() == TEXT.encode()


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


@pytest.fixture
def updater(creator):
    from app.product.desktop import text_updater

    e = creator
    e.app.state.registry = Registry(
        [*e.app.state.registry.tools.values(), text_updater(e.folder)]
    )
    e.update = grant(e, "files.update", e.file.name)
    return e


def change(e, text=TEXT, **kwargs):
    return call(e, "files.update", e.update, arguments={"text": text}, **kwargs)


def test_update_review_binds_old_and_new_text(updater):
    e = updater
    old = b"\xef\xbb\xbfPrivate previous line\r\n"
    e.file.write_bytes(old)
    pending = change(e)
    assert pending.status_code == 202, pending.text
    job = pending.json()["id"]
    path = "/v1/requests/" + job
    _, second = e.create("second", "reviewer")
    lead = e.lead.get("/v1/state").json()["user"]["id"]
    assert (
        e.admin.post(
            "/v1/reviews/" + job + "/assign", json={"reviewer": lead}
        ).status_code
        == 200
    )
    for user in (e.staff, e.admin, second):
        assert "proposal" not in user.get(path).json()
        assert "Private previous" not in user.get(path).text
    preview = e.lead.get(path).json()["proposal"]
    assert preview["before"] == "Private previous line\r\n" and preview["text"] == TEXT
    assert preview["previous_bytes"] == len(old)
    assert approve(e, job).status_code == 200
    assert e.file.read_bytes() == old
    assert execute(e, job, body={"text": "different"}).status_code == 422
    assert e.file.read_bytes() == old
    result = execute(e, job)
    assert result.status_code == 200 and result.json()["stage"] == "SUCCESS", (
        result.text
    )
    assert e.file.read_bytes() == b"\xef\xbb\xbf" + TEXT.encode()
    assert len(e.file.read_bytes()) == preview["bytes"]
    assert execute(e, job).status_code == 409
    for user in (e.staff, e.lead, e.admin):
        detail = user.get(path).text
        assert "Private previous" not in detail and "paylaşma" not in detail


def test_update_checks_file_between_request_review_and_execution(updater):
    e = updater
    job = change(e).json()["id"]
    e.file.write_bytes(b"edited before approval")
    assert approve(e, job).status_code == 409
    assert execute(e, job).status_code == 409
    assert e.file.read_bytes() == b"edited before approval"
    job = change(e).json()["id"]
    assert approve(e, job).status_code == 200
    saved = e.file.stat()
    e.file.write_bytes(b"edited after approval!")
    os.utime(e.file, ns=(saved.st_atime_ns, saved.st_mtime_ns))
    failed = execute(e, job)
    assert failed.status_code == 409 and failed.json()["code"] == "FILE_CHANGED"
    assert e.file.read_bytes() == b"edited after approval!"
    job = change(e).json()["id"]
    assert approve(e, job).status_code == 200
    twin = e.folder / "copy.txt"
    twin.write_bytes(e.file.read_bytes())
    twin.replace(e.file)
    assert execute(e, job).status_code == 409
    assert e.file.read_bytes() == b"edited after approval!"


def test_approved_updates_cannot_overwrite_each_other(updater):
    from concurrent.futures import ThreadPoolExecutor

    e = updater
    jobs = [change(e, value).json()["id"] for value in ("blue", "green")]
    assert (
        approve(
            e,
            jobs[0],
            token=e.lead.get("/v1/requests/" + jobs[1]).json()["proposal"]["id"],
        ).status_code
        == 409
    )
    for job in jobs:
        assert approve(e, job).status_code == 200
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda job: execute(e, job), jobs))
    assert sorted(r.status_code for r in responses) == [200, 409]
    winner = next(i for i, r in enumerate(responses) if r.status_code == 200)
    assert e.file.read_bytes() == (b"blue", b"green")[winner]
    assert responses[1 - winner].json()["code"] == "FILE_CHANGED"
    assert not list(e.folder.glob(".agentgate-*"))


def test_file_grants_are_not_interchangeable_and_no_implicit_create(updater):
    e = updater
    assert call(e, "files.update", e.g, arguments={"text": "A"}).status_code == 403
    assert call(e, "files.update", grant(e), arguments={"text": "A"}).status_code == 403
    assert call(e, "files.create", e.update, arguments={"text": "A"}).status_code == 403
    assert call(e, "files.read", e.update).status_code == 403
    assert change(e, "Çalışma notu").json()["code"] == "FILE_UNCHANGED"
    assert change(e, "").status_code == 403
    for content in (b"\x00", b"\xff", b"x" * 65537):
        e.file.write_bytes(content)
        assert change(e).json()["code"] == "FILE_INVALID"
        assert e.file.read_bytes() == content
    e.file.unlink()
    assert change(e).json()["code"] == "FILE_UNAVAILABLE"
    assert not e.file.exists()


def test_link_or_removed_file_after_approval_stays_untouched(updater):
    e = updater
    job = change(e).json()["id"]
    assert approve(e, job).status_code == 200
    e.file.unlink()
    assert execute(e, job).status_code == 409
    assert not e.file.exists()
    e.file.write_bytes(b"a")
    job = change(e).json()["id"]
    assert approve(e, job).status_code == 200
    outside = e.folder.parent / "outside.txt"
    outside.write_bytes(b"outside")
    e.file.unlink()
    os.link(outside, e.file)
    assert execute(e, job).status_code == 409
    assert change(e).json()["code"] == "FILE_DENIED"
    assert e.file.samefile(outside) and outside.read_bytes() == b"outside"


def test_update_publish_failure_and_last_moment_changes(updater):
    e = updater
    original = e.file.read_bytes()
    job = change(e).json()["id"]
    assert approve(e, job).status_code == 200
    with patch("app.product.desktop.os.replace", side_effect=OSError("internal path")):
        failed = execute(e, job)
    assert failed.status_code == 503 and failed.json()["code"] == "WRITE_FAILED"
    assert "internal path" not in failed.text and e.file.read_bytes() == original
    assert not list(e.folder.glob(".agentgate-*"))
    job = change(e).json()["id"]
    assert approve(e, job).status_code == 200
    with patch(
        "app.product.desktop.os.fsync",
        side_effect=lambda fd: e.file.write_bytes(b"manual save"),
    ):
        assert execute(e, job).status_code == 409
    assert e.file.read_bytes() == b"manual save"
    assert not list(e.folder.glob(".agentgate-*"))


def test_update_rejection_timeout_and_stop(updater):
    e = updater
    before = e.file.read_bytes()
    pending = change(e).json()["id"]
    assert review_as(e.lead, pending, False).status_code == 200
    assert execute(e, pending).status_code == 409
    pending = change(e).json()["id"]
    assert approve(e, pending).status_code == 200
    with e.sessions() as db:
        db.get(Job, pending).created = now() - 301
        db.commit()
    assert execute(e, pending).status_code == 409
    pending = change(e).json()["id"]
    assert approve(e, pending).status_code == 200
    assert e.admin.post("/v1/pause?paused=true").status_code == 200
    assert execute(e, pending).status_code == 409
    assert e.file.read_bytes() == before
