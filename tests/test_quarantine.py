"""Safety checks for the local removal ledger and the physical files it tracks."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from test_actions import call, delegated, grant, review_as
from test_actions import desktop as desktop
from test_file_actions import approve, execute
from test_workspace import env as env

from app.product.desktop import text_creator, text_updater
from app.product.quarantine import delete_tool
from app.product.store import Event, Job, QuarantineItem, now
from app.product.tools import Registry

ORIGINAL = b"\xef\xbb\xbfPrivate original\r\nsecond line\r\n"


@pytest.fixture
def removal(desktop):
    e = desktop
    e.file.write_bytes(ORIGINAL)
    e.remover = delete_tool(e.folder)
    e.app.state.registry = Registry(
        [e.reader, text_creator(e.folder), text_updater(e.folder), e.remover]
    )
    e.g = grant(e, "files.delete", e.file.name, review=False)
    e.bin = e.folder / ".quarantine"
    _, e.lead = e.create("lead", "reviewer")
    return e


def request_removal(e, **kwargs):
    return call(e, "files.delete", e.g, **kwargs)


def approved(e, **kwargs):
    pending = request_removal(e, **kwargs)
    assert pending.status_code == 202, pending.text
    job = pending.json()["id"]
    assert approve(e, job).status_code == 200
    return job


def item_for(e, job):
    with e.sessions() as db:
        return db.query(QuarantineItem).filter_by(job=job).one()


def held(e, job):
    item = item_for(e, job)
    return e.bin / item.id / "original"


def test_delete_is_a_reviewed_move_and_has_no_read_capability(removal):
    e = removal
    key = secrets.token_hex(16)
    request = request_removal(e, key=key)
    assert request.status_code == 202 and request.json()["decision"] == "APPROVAL"
    job = request.json()["id"]
    path = "/v1/requests/" + job
    assert execute(e, job).status_code == 409
    assert review_as(e.staff, job).status_code == 403
    assert review_as(e.lead, job).status_code == 409
    assert approve(e, job, token="1" * 32).status_code == 409
    preview = e.lead.get(path).json()["proposal"]
    assert set(preview) == {"id", "kind", "bytes", "modified"}
    assert preview["kind"] == "quarantine" and preview["bytes"] == len(ORIGINAL)
    assert approve(e, job, token=preview["id"]).status_code == 200
    assert e.file.read_bytes() == ORIGINAL and not e.bin.exists()
    assert execute(e, job, body={"name": "other.txt"}).status_code == 422
    result = execute(e, job)
    assert result.status_code == 200 and result.json()["stage"] == "SUCCESS", (
        result.text
    )
    assert not e.file.exists() and held(e, job).read_bytes() == ORIGINAL
    item = item_for(e, job)
    assert item.state == "HELD" and item.name == e.file.name
    assert execute(e, job).status_code == 409
    assert request_removal(e, key=key).json()["replayed"]
    assert request_removal(e).json()["code"] == "FILE_UNAVAILABLE"
    for response in (result, e.lead.get(path), e.admin.get(path), e.staff.get(path)):
        assert "Private original" not in response.text
        assert str(e.folder) not in response.text
    with e.sessions() as db:
        assert db.query(QuarantineItem).count() == 1
        assert db.query(Event).filter_by(ref=job, kind="FILE_QUARANTINED").count() == 1
        assert "Private original" not in str(db.get(Job, job).risk)


def test_delete_cannot_retarget_or_borrow_grants(removal):
    e = removal
    for name in ("files.read", "files.create", "files.update"):
        other = grant(e, name, e.file.name)
        assert call(e, "files.delete", other).status_code == 403
        assert call(e, name, e.g).status_code == 403
    for extra in (
        {"arguments": {"path": "other.txt"}},
        {"arguments": {"text": "new"}},
        {"task": "delete"},
    ):
        assert request_removal(e, **extra).status_code == 403
    for resource in ("../x.txt", ".quarantine", "C:/x.md", "a/b.txt", "x.exe"):
        assert (
            e.admin.post(
                "/v1/grants",
                json={"agent": e.agent, "tool": "files.delete", "resource": resource},
            ).status_code
            == 422
        )
    assert e.file.read_bytes() == ORIGINAL and not e.bin.exists()


def test_delete_denial_expiry_and_revocation_have_no_effect(removal):
    e = removal
    job = request_removal(e).json()["id"]
    assert review_as(e.lead, job, False).status_code == 200
    assert execute(e, job).status_code == 409
    job = approved(e)
    with e.sessions() as db:
        db.get(Job, job).created = now() - 301
        db.commit()
    assert execute(e, job).status_code == 409
    job = approved(e)
    e.admin.post("/v1/grants/" + e.g + "/revoke").raise_for_status()
    assert execute(e, job).status_code == 409
    assert e.file.read_bytes() == ORIGINAL and not e.bin.exists()


def test_delete_changed_at_review_or_execution_is_stopped(removal):
    e = removal
    job = request_removal(e).json()["id"]
    e.file.write_bytes(b"edited before review")
    assert approve(e, job).status_code == 409
    job = approved(e)
    e.file.write_bytes(b"edited after review")
    result = execute(e, job)
    assert result.status_code == 409 and result.json()["code"] == "FILE_CHANGED"
    assert item_for(e, job).state == "FAILED"
    assert e.file.read_bytes() == b"edited after review"
    job = approved(e)
    link = e.folder.parent / "hardlink.txt"
    os.link(e.file, link)
    assert execute(e, job).status_code == 409
    assert request_removal(e).status_code == 403
    assert e.file.samefile(link) and not e.bin.exists()


def test_delete_invalid_text_unsafe_directory_and_io_failure(removal):
    e = removal
    for raw in (b"\xff", b"\0", b"s" * 65537):
        e.file.write_bytes(raw)
        assert request_removal(e).json()["code"] == "FILE_INVALID"
        assert e.file.read_bytes() == raw
    e.file.write_bytes(ORIGINAL)
    job = approved(e)
    e.bin.write_bytes(b"occupied")
    assert execute(e, job).status_code == 503
    assert e.bin.read_bytes() == b"occupied" and e.file.read_bytes() == ORIGINAL
    e.bin.unlink()
    job = approved(e)
    with patch("app.product.quarantine.os.rename", side_effect=OSError("private path")):
        failed = execute(e, job)
    assert failed.status_code == 503 and "private path" not in failed.text
    assert e.file.read_bytes() == ORIGINAL and not list(e.bin.iterdir())


def test_concurrent_delete_and_reused_name(removal):
    e = removal
    jobs = [approved(e), approved(e)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda job: execute(e, job), jobs))
    assert sorted(r.status_code for r in results) == [200, 409]
    first = next(job for job, r in zip(jobs, results) if r.status_code == 200)
    assert held(e, first).read_bytes() == ORIGINAL
    e.file.write_bytes(b"different")
    second = approved(e)
    assert execute(e, second).status_code == 200
    assert (
        held(e, first).read_bytes() == ORIGINAL
        and held(e, second).read_bytes() == b"different"
    )
    assert held(e, first) != held(e, second)


def test_delegated_delete_needs_the_matching_token(removal):
    e = removal
    key = e.admin.post("/v1/agents/" + e.agent + "/rotate").json()["key"]
    client = delegated(e, key, e.g)
    other = delegated(e, key, grant(e))
    assert request_removal(e, client=other).status_code == 403
    job = approved(e, client=client)
    assert execute(e, job, client=other).status_code == 404
    assert execute(e, job, client=client).status_code == 200
    assert not e.file.exists() and held(e, job).read_bytes() == ORIGINAL
