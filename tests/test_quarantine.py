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


def remove_once(e):
    job = approved(e)
    assert execute(e, job).status_code == 200
    return job, item_for(e, job)


def restore(client, item, **body):
    return client.post("/v1/quarantine/" + item.id + "/restore", json=body)


def inventory(e):
    response = e.admin.get("/v1/quarantine")
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_only_admin_restores_the_original_without_reactivating_access(removal):
    e = removal
    secret = e.admin.post("/v1/agents/" + e.agent + "/rotate").json()["key"]
    read = grant(e)
    delegated_reader = delegated(e, secret, read)
    untouched = grant(e, resource="other.txt")
    job, item = remove_once(e)
    draft = grant(e, "files.create", e.file.name)
    waiting = call(e, "files.create", draft, arguments={"text": "another file"}).json()[
        "id"
    ]
    for client in (e.staff, e.lead, delegated_reader):
        assert client.get("/v1/quarantine").status_code == 403
        assert restore(client, item).status_code == 403
    assert restore(e.admin, item, name="elsewhere.txt").status_code == 422
    assert not e.file.exists()
    records = inventory(e)
    assert len(records) == 1 and records[0]["status"] == "AVAILABLE"
    assert records[0]["id"] == item.id and records[0]["size"] == len(ORIGINAL)
    assert item.digest not in str(records) and "Private original" not in str(records)
    response = restore(e.admin, item)
    assert response.status_code == 200, response.text
    assert response.json()["revoked"] == 3
    assert e.file.read_bytes() == ORIGINAL and not held(e, job).exists()
    assert restore(e.admin, item).status_code == 409 and inventory(e) == []
    assert item_for(e, job).state == "RESTORED"
    assert e.staff.get("/v1/requests/" + waiting).json()["stage"] == "CANCELLED"
    assert call(e, "files.read", read, client=delegated_reader).status_code == 401
    assert call(e, "files.read", read).status_code == 403
    assert request_removal(e).status_code == 403
    assert [g["id"] for g in e.staff.get("/v1/state").json()["grants"]] == [untouched]
    assert call(e, "files.read", grant(e)).status_code == 200
    with e.sessions() as db:
        assert db.query(Event).filter_by(ref=job, kind="FILE_RESTORED").count() == 1


def test_restore_conflict_does_not_modify_new_file_or_revoke_grant(removal):
    e = removal
    job, item = remove_once(e)
    e.file.write_bytes(b"new version")
    assert inventory(e)[0]["status"] == "FILE_EXISTS"
    assert restore(e.admin, item).status_code == 409
    assert e.file.read_bytes() == b"new version"
    assert held(e, job).read_bytes() == ORIGINAL
    assert item_for(e, job).state == "HELD"
    assert len(e.staff.get("/v1/state").json()["grants"]) == 1
    new_job, other = remove_once(e)
    assert len(inventory(e)) == 2
    assert restore(e.admin, item).status_code == 200
    assert e.file.read_bytes() == ORIGINAL
    assert restore(e.admin, other).status_code == 409
    assert held(e, new_job).read_bytes() == b"new version"


def test_restore_refuses_tampered_missing_or_linked_copy(removal):
    e = removal
    job, item = remove_once(e)
    source = held(e, job)
    source.write_bytes(b"X" * len(ORIGINAL))
    assert inventory(e)[0]["status"] == "QUARANTINE_MODIFIED"
    assert restore(e.admin, item).status_code == 409
    assert not e.file.exists() and source.read_bytes() == b"X" * len(ORIGINAL)
    source.write_bytes(ORIGINAL)
    elsewhere = e.folder.parent / "external.txt"
    os.link(source, elsewhere)
    assert inventory(e)[0]["status"] == "QUARANTINE_UNSAFE"
    assert restore(e.admin, item).status_code == 409
    assert not e.file.exists() and source.samefile(elsewhere)
    source.unlink()
    assert restore(e.admin, item).status_code == 409
    assert not e.file.exists() and elsewhere.read_bytes() == ORIGINAL
    with e.sessions() as db:
        assert db.query(Event).filter_by(ref=job, kind="RESTORE_BLOCKED").count() == 3


def test_restore_survives_restart_and_retention_but_never_crosses_workspaces(removal):
    from app.product.manage import maintain

    e = removal
    job, item = remove_once(e)
    with e.sessions() as db:
        db.get(Job, job).created = now() - 100 * 86400
        db.commit()
        maintain(db)
        db.commit()
        assert db.get(Job, job) is None
    e.app.state.registry = Registry([delete_tool(e.folder.parent / "other")])
    assert inventory(e) == [] and restore(e.admin, item).status_code == 404
    e.app.state.registry = Registry([delete_tool(e.folder)])
    assert inventory(e)[0]["status"] == "AVAILABLE"
    assert restore(e.admin, item).status_code == 200
    assert e.file.read_bytes() == ORIGINAL


def test_failed_restore_is_retryable_and_only_one_attempt_can_win(removal):
    e = removal
    job, item = remove_once(e)
    op = "os.rename" if os.name == "nt" else "os.link"
    with patch("app.product.quarantine." + op, side_effect=OSError("private detail")):
        blocked = restore(e.admin, item)
    assert blocked.status_code == 409 and "private detail" not in blocked.text
    assert held(e, job).read_bytes() == ORIGINAL and not e.file.exists()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: restore(e.admin, item), range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert e.file.read_bytes() == ORIGINAL
    assert not held(e, job).exists()


def test_interrupted_move_retains_verifiable_recovery_record(removal):
    e = removal
    job = approved(e)
    with patch(
        "app.product.quarantine.Removal.finish", side_effect=RuntimeError("interrupt")
    ):
        with pytest.raises(RuntimeError):
            execute(e, job)
    item = item_for(e, job)
    assert item.state == "MOVING" and held(e, job).read_bytes() == ORIGINAL
    assert inventory(e)[0]["interrupted"]
    assert restore(e.admin, item).status_code == 200
    assert e.file.read_bytes() == ORIGINAL


def test_interrupted_restore_blocks_old_grants_until_restart(removal):
    from app.product.recovery import sweep

    e = removal
    read = grant(e)
    job, item = remove_once(e)
    with patch(
        "app.product.admin.close_file_grants",
        side_effect=RuntimeError("interrupted after move"),
    ):
        with pytest.raises(RuntimeError):
            restore(e.admin, item)
    assert item_for(e, job).state == "RESTORING"
    assert e.file.read_bytes() == ORIGINAL
    assert call(e, "files.read", read).status_code == 403
    assert request_removal(e).status_code == 403
    assert inventory(e)[0]["status"] == "RESTORE_CHECK"
    sweep(e.sessions, e.app.state.proposals, e.app.state.registry)
    assert item_for(e, job).state == "RESTORED"
    assert inventory(e) == []
    assert call(e, "files.read", read).status_code == 403
    assert call(e, "files.read", grant(e)).status_code == 200
    with e.sessions() as db:
        assert (
            db.query(Event).filter_by(ref=job, kind="RESTORE_RECONCILED").count() == 1
        )


def test_interrupted_before_move_is_never_auto_replayed(removal):
    from app.product.recovery import sweep

    e = removal
    job, item = remove_once(e)
    with patch(
        "app.product.quarantine.Quarantine.restore",
        side_effect=RuntimeError("interrupted before move"),
    ):
        with pytest.raises(RuntimeError):
            restore(e.admin, item)
    assert item_for(e, job).state == "RESTORING"
    sweep(e.sessions, e.app.state.proposals, e.app.state.registry)
    assert item_for(e, job).state == "HELD"
    assert not e.file.exists() and held(e, job).read_bytes() == ORIGINAL
    assert restore(e.admin, item).status_code == 200 and e.file.read_bytes() == ORIGINAL


def test_quarantine_page_and_unknown_status_do_not_expose_content(removal):
    e = removal
    job, item = remove_once(e)
    with e.sessions() as db:
        for _ in range(21):
            db.add(
                QuarantineItem(
                    id=secrets.token_hex(16),
                    job=secrets.token_hex(16),
                    scope=item.scope,
                    name="missing.txt",
                    size=10,
                    digest="0" * 64,
                    created=now() - 10,
                    state="HELD",
                )
            )
        db.commit()
    assert len(inventory(e)) == 20
    second = e.admin.get("/v1/quarantine?offset=20").json()
    assert second["total"] == 22 and len(second["items"]) == 2
    assert all(row["status"] == "QUARANTINE_MISSING" for row in second["items"])
    assert e.admin.get("/v1/quarantine?offset=-1").status_code == 422
    assert (
        e.admin.post(
            "/v1/quarantine/" + secrets.token_hex(16) + "/restore", json={}
        ).status_code
        == 404
    )
    assert held(e, job).read_bytes() == ORIGINAL
