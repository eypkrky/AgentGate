"""Version history and recovery on real temporary workspace files."""

from unittest.mock import patch

import pytest
from test_actions import call, delegated, grant, review_as
from test_actions import desktop as desktop
from test_file_actions import approve, change, execute, propose
from test_file_actions import creator as creator
from test_file_actions import updater as updater
from test_workspace import env as env

from app.product.store import Event, FileVersion, Grant, Job, now
from app.product.versions import VersionArchive


def rows(e, state="READY"):
    with e.sessions() as db:
        return (
            db.query(FileVersion).filter_by(state=state).order_by(FileVersion.seq).all()
        )


def write(e, text, *, create=False):
    job = (propose if create else change)(e, text).json()["id"]
    assert approve(e, job).status_code == 200
    response = execute(e, job)
    assert response.status_code == 200, response.text
    return job


def copy_path(e, row):
    return e.folder / ".versions" / row.id


def test_archive_only_executed_writes(updater):
    e = updater
    job = change(e, "never executed").json()["id"]
    assert review_as(e.lead, job, False).status_code == 200
    assert not rows(e) and not (e.folder / ".versions").exists()
    e.file.write_bytes(b"\xef\xbb\xbfsecret base\r\n")
    first = write(e, "first note\r\n")
    second = write(e, "son sürüm\n")
    new = write(e, "created file", create=True)
    history = rows(e)
    assert [(r.kind, r.number, r.operation) for r in history] == [
        ("BASE", 1, first),
        ("UPDATE", 2, first),
        ("UPDATE", 3, second),
        ("CREATE", 1, new),
    ]
    base, one, two, other = history
    assert base.lineage == one.lineage == two.lineage != other.lineage
    assert [copy_path(e, r).read_bytes() for r in history] == [
        b"\xef\xbb\xbfsecret base\r\n",
        b"\xef\xbb\xbffirst note\r\n",
        b"\xef\xbb\xbf" + "son sürüm\n".encode(),
        b"created file",
    ]
    assert e.file.read_bytes() == copy_path(e, two).read_bytes()
    for response in (e.admin.get("/v1/state"), e.staff.get("/v1/requests/" + first)):
        assert "secret base" not in response.text and "first note" not in response.text
    assert not e.reader.valid(".versions/" + base.id)


@pytest.mark.parametrize("failure", ["copy", "publish"])
def test_no_history_or_data_loss_on_failure(updater, failure):
    e = updater
    original = e.file.read_bytes()
    job = change(e, "must not replace").json()["id"]
    assert approve(e, job).status_code == 200
    fault = (
        patch.object(VersionArchive, "save_copy", side_effect=OSError())
        if failure == "copy"
        else patch("app.product.desktop.os.replace", side_effect=OSError())
    )
    with fault:
        assert execute(e, job).status_code == 503
    assert not rows(e) and not rows(e, "PENDING")
    assert not list((e.folder / ".versions").glob("*"))
    assert e.file.read_bytes() == original


def test_damaged_head_blocks_replacement(updater):
    e = updater
    write(e, "first")
    copy_path(e, rows(e)[-1]).write_bytes(b"forged")
    job = change(e, "second").json()["id"]
    assert approve(e, job).status_code == 200
    assert execute(e, job).status_code == 503
    assert e.file.read_bytes() == b"first"
    assert len(rows(e)) == 2


def test_history_admin_only_scoped_and_filtered(updater):
    from app.product.tools import Registry

    e = updater
    write(e, "secret history")
    write(e, "different file", create=True)
    base, head, other = rows(e)
    path = "/v1/versions"
    assert e.admin.get("/v1/state").json()["versions_enabled"]
    for client in (e.staff, e.lead):
        assert not client.get("/v1/state").json().get("versions_enabled")
        assert client.get(path).status_code == 403
        assert client.get(path + "/" + base.id).status_code == 403
    listing = e.admin.get(path + "?name=notlar.txt&offset=300")
    assert "secret history" not in listing.text and "Çalışma notu" not in listing.text
    assert [(r["id"], r["status"]) for r in listing.json()["items"]] == [
        (head.id, "CURRENT"),
        (base.id, "AVAILABLE"),
    ]
    assert listing.json()["total"] == 2 and listing.json()["offset"] == 0
    detail = e.admin.get(path + "/" + base.id).json()
    assert detail["preview"]["before"] == "secret history"
    assert detail["preview"]["text"] == "Çalışma notu"
    assert detail["current_id"] == head.id
    assert e.admin.get(path + "/missing").status_code == 404
    e.file.write_text("outside change", encoding="utf8")
    response = e.admin.get(path + "/" + base.id)
    assert (
        response.json()["status"] == "CHANGED" and "outside change" not in response.text
    )
    write(e, "another edit")
    assert e.admin.get(path + "/" + head.id).json()["status"] == "OTHER_LINEAGE"
    assert rows(e)[-1].number == 2
    copy_path(e, other).unlink()
    assert e.admin.get(path + "/" + other.id).status_code == 409
    e.app.state.registry = Registry([e.reader])
    assert e.admin.get(path).status_code == 404


def undo(client, target, current, **extra):
    return client.post(
        "/v1/versions/" + target.id + "/rollback",
        json={"current_id": current.id, **extra},
    )


@pytest.mark.parametrize("original", [b"", b"\xef\xbb\xbfold file\r\n"])
def test_undo_is_a_new_version_and_revokes_only_affected_access(updater, original):
    e = updater
    e.file.write_bytes(original)
    write(e, "edited content")
    edited = e.file.read_bytes()
    base, head = rows(e)
    read = grant(e)
    secret = e.admin.post("/v1/agents/" + e.agent + "/rotate").json()["key"]
    client = delegated(e, secret, read)
    assert call(e, "files.read", read, client=client).status_code == 200
    job = change(e, "pending change").json()["id"]
    assert approve(e, job).status_code == 200
    response = undo(e.admin, base, head)
    assert response.status_code == 200, response.text
    assert response.json()["revoked"] == 2
    assert e.file.read_bytes() == original
    assert undo(e.admin, base, head).status_code == 409
    assert call(e, "files.read", read, client=client).status_code == 401
    assert execute(e, job).status_code == 409
    with e.sessions() as db:
        assert db.get(Job, job).stage == "CANCELLED"
        assert not db.get(Grant, e.update).active and db.get(Grant, e.g).active
        events = db.query(Event).filter_by(kind="FILE_ROLLED_BACK").all()
        assert len(events) == 1 and events[0].detail["source"] == base.id
        assert "edited content" not in str([ev.detail for ev in db.query(Event)])
    third = rows(e)[-1]
    assert third.number == 3 and third.kind == "ROLLBACK" and third.source == base.id
    assert copy_path(e, third).read_bytes() == original
    assert undo(e.admin, base, third).status_code == 409
    assert undo(e.admin, head, third).status_code == 200
    assert e.file.read_bytes() == edited and [r.number for r in rows(e)] == [1, 2, 3, 4]


def test_rollback_requires_current_head_and_rejects_foreign_bytes(updater):
    e = updater
    write(e, "first")
    base, first = rows(e)
    for client in (e.staff, e.lead):
        assert undo(client, base, first).status_code == 403
    assert undo(e.admin, first, first).status_code == 409
    assert undo(e.admin, base, first, text="custom").status_code == 422
    assert (
        e.admin.post("/v1/versions/" + base.id + "/rollback", json={}).status_code
        == 422
    )
    write(e, "second")
    head = rows(e)[-1]
    assert undo(e.admin, base, first).status_code == 409
    e.file.write_bytes(b"outside")
    assert undo(e.admin, base, head).status_code == 409
    assert e.file.read_bytes() == b"outside"
    write(e, "new lineage")
    assert undo(e.admin, base, rows(e)[-1]).status_code == 409
    assert e.file.read_bytes() == b"new lineage"
    e.file.unlink()
    assert undo(e.admin, rows(e)[-2], rows(e)[-1]).status_code == 409
    assert not e.file.exists()


def test_damaged_archive_never_published(updater):
    e = updater
    write(e, "kept")
    base, head = rows(e)
    copy_path(e, base).write_bytes(b"forged")
    assert undo(e.admin, base, head).status_code == 409
    assert e.file.read_bytes() == b"kept" and len(rows(e)) == 2
    with e.sessions() as db:
        assert db.get(Grant, e.update).active


def test_failed_rollback_and_concurrent_retry(updater):
    from concurrent.futures import ThreadPoolExecutor

    e = updater
    before = e.file.read_bytes()
    write(e, "replacement")
    base, head = rows(e)
    with patch("app.product.desktop.os.replace", side_effect=OSError("private error")):
        blocked = undo(e.admin, base, head)
    assert blocked.status_code == 409 and "private error" not in blocked.text
    assert e.file.read_bytes() == b"replacement" and not rows(e, "PENDING")
    assert len(list((e.folder / ".versions").iterdir())) == 2
    with e.sessions() as db:
        assert db.get(Grant, e.update).active
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: undo(e.admin, base, head), range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert len(rows(e)) == 3 and e.file.read_bytes() == before


def test_history_survives_retention_but_never_crosses_workspaces(updater):
    from app.product.desktop import text_updater
    from app.product.manage import maintain
    from app.product.tools import Registry

    e = updater
    job = write(e, "after")
    base, head = rows(e)
    with e.sessions() as db:
        db.get(Job, job).created = now() - 100 * 86400
        db.commit()
        maintain(db)
        db.commit()
        assert db.get(Job, job) is None
    e.app.state.registry = Registry([text_updater(e.folder.parent / "other")])
    assert e.admin.get("/v1/versions").json()["total"] == 0
    assert undo(e.admin, base, head).status_code == 404
    e.app.state.registry = Registry([text_updater(e.folder)])
    assert undo(e.admin, base, head).status_code == 200


def restart(e):
    from app.product.recovery import sweep

    sweep(e.sessions, e.app.state.proposals, e.app.state.registry)


@pytest.fixture
def split_archives(updater, tmp_path):
    from app.product.desktop import text_creator, text_updater
    from app.product.tools import Registry

    e = updater
    e.path = tmp_path / "separate" / e.file.name
    e.app.state.registry = Registry(
        [text_creator(e.path.parent), e.reader, text_updater(e.folder)]
    )
    e.g = grant(e, "files.create", e.path.name)
    e.read = grant(e, "files.read", e.file.name)
    e.before = e.file.read_bytes()
    write(e, "separate file", create=True)
    write(e, "updated file")
    return e


def test_distinct_archives_with_same_name_have_independent_heads(split_archives):
    from app.product.tools import Registry

    e = split_archives
    created, base, updated = rows(e)
    path = "/v1/versions"
    listing = e.admin.get(path, params={"name": e.file.name})
    assert listing.json()["total"] == 3
    assert e.path.parent.name not in listing.text
    assert created.scope not in listing.text and base.scope not in listing.text
    assert [
        (item["archive_tool"], item["status"]) for item in listing.json()["items"]
    ] == [
        ("files.update", "CURRENT"),
        ("files.update", "AVAILABLE"),
        ("files.create", "CURRENT"),
    ]
    e.app.state.registry = Registry(reversed(list(e.app.state.registry.tools.values())))
    detail = e.admin.get(path + "/" + base.id).json()
    assert detail["preview"]["before"] == "updated file"
    assert detail["archive_tool"] == "files.update"
    assert detail["current_id"] == updated.id
    assert undo(e.admin, base, created).status_code == 409
    restored = undo(e.admin, base, updated)
    assert restored.status_code == 200, restored.text
    assert restored.json()["archive_tool"] == "files.update"
    assert restored.json()["revoked"] == 2
    assert e.path.read_text(encoding="utf-8") == "separate file"
    assert e.file.read_bytes() == e.before
    with e.sessions() as db:
        assert db.get(Grant, e.g).active
        assert not db.get(Grant, e.update).active and not db.get(Grant, e.read).active
    e.app.state.registry = Registry([e.app.state.registry.tools["files.create"]])
    assert e.admin.get(path).json()["total"] == 1
    assert e.admin.get(path + "/" + base.id).status_code == 404


def test_secondary_archive_reconciles_rollback_and_revokes_stale_grants(split_archives):
    from app.product.desktop import text_reader
    from app.product.tools import Registry

    e = split_archives
    created, base, updated = rows(e)
    with patch("app.product.version_api.close_file_grants", side_effect=RuntimeError):
        with pytest.raises(RuntimeError):
            undo(e.admin, base, updated)
    assert len(rows(e, "PENDING")) == 1
    # A stale reader grant must not survive just because the reader now points elsewhere.
    tools = e.app.state.registry.tools
    e.app.state.registry = Registry(
        [tools["files.create"], text_reader(e.path.parent), tools["files.update"]]
    )
    restart(e)
    restart(e)
    assert not rows(e, "PENDING")
    assert len(rows(e)) == 4 and rows(e)[-1].scope == base.scope != created.scope
    assert e.file.read_bytes() == e.before
    assert e.path.read_text(encoding="utf-8") == "separate file"
    with e.sessions() as db:
        assert db.get(Grant, e.g).active
        assert not db.get(Grant, e.update).active and not db.get(Grant, e.read).active


def test_interrupted_update_is_reconciled_without_replaying(updater):
    e = updater
    job = change(e, "published").json()["id"]
    assert approve(e, job).status_code == 200
    with patch.object(
        VersionArchive, "finish", side_effect=RuntimeError("interrupted")
    ):
        with pytest.raises(RuntimeError):
            execute(e, job)
    assert e.file.read_bytes() == b"published" and not rows(e)
    with patch("app.product.desktop.os.replace", side_effect=AssertionError):
        restart(e)
        restart(e)
    assert not rows(e, "PENDING") and len(rows(e)) == 2
    with e.sessions() as db:
        assert db.get(Job, job).stage == "UNKNOWN"
    assert execute(e, job).status_code == 409
    assert undo(e.admin, *rows(e)).status_code == 200


def test_second_worker_leaves_active_claim_and_recovers_stale_write(updater):
    from app.product.proposals import APPROVAL_TTL, Proposals
    from app.product.recovery import sweep

    e = updater
    job = change(e, "published").json()["id"]
    assert approve(e, job).status_code == 200
    with patch.object(VersionArchive, "finish", side_effect=RuntimeError("interrupted")):
        with pytest.raises(RuntimeError):
            execute(e, job)
    peer = Proposals()
    with patch("app.product.desktop.os.replace", side_effect=AssertionError):
        sweep(e.sessions, peer, e.app.state.registry)
        assert rows(e, "PENDING") and not rows(e)
        with e.sessions() as db:
            current = db.get(Job, job)
            assert current.stage == "RUNNING"
            current.created = now() - APPROVAL_TTL - 1
            db.commit()
        sweep(e.sessions, peer, e.app.state.registry, periodic=True)
        assert not rows(e, "PENDING") and len(rows(e)) == 2
        with e.sessions() as db:
            assert db.get(Job, job).stage == "UNKNOWN"
        assert e.file.read_bytes() == b"published"


@pytest.mark.parametrize("published", [True, False])
def test_interrupted_rollback_blocks_access_and_never_auto_replays(updater, published):
    e = updater
    original = e.file.read_bytes()
    read = grant(e)
    write(e, "live")
    base, head = rows(e)
    method = "close_file_grants" if published else "publish_text"
    with patch(
        "app.product.version_api." + method, side_effect=RuntimeError("interrupted")
    ):
        with pytest.raises(RuntimeError):
            undo(e.admin, base, head)
    actual = original if published else b"live"
    assert len(rows(e, "PENDING")) == 1 and e.file.read_bytes() == actual
    assert call(e, "files.read", read).status_code == 403
    assert undo(e.admin, base, head).status_code == 409
    with patch("app.product.desktop.os.replace", side_effect=AssertionError):
        restart(e)
        restart(e)
    assert e.file.read_bytes() == actual and not rows(e, "PENDING")
    assert len(rows(e)) == (3 if published else 2)
    assert call(e, "files.read", read).status_code == 403
    assert call(e, "files.read", grant(e)).status_code == 200
    with e.sessions() as db:
        assert db.query(Event).filter_by(kind="VERSION_RECONCILED").count() == 1


def test_quarantined_file_must_be_restored_before_undo(updater):
    from test_quarantine import remove_once, restore

    from app.product.quarantine import delete_tool
    from app.product.tools import Registry

    e = updater
    before = e.file.read_bytes()
    write(e, "current")
    base, head = rows(e)
    e.app.state.registry = Registry(
        [*e.app.state.registry.tools.values(), delete_tool(e.folder)]
    )
    e.g = grant(e, "files.delete", e.file.name)
    e.bin = e.folder / ".quarantine"
    _, item = remove_once(e)
    assert undo(e.admin, base, head).status_code == 409 and not e.file.exists()
    assert restore(e.admin, item).status_code == 200
    assert undo(e.admin, base, head).status_code == 200
    assert e.file.read_bytes() == before


def test_archive_refuses_linked_content_and_readonly_file(updater):
    import os
    import stat

    e = updater
    write(e, "keep")
    base, head = rows(e)
    alias = e.folder.parent / "alias"
    os.link(copy_path(e, base), alias)
    assert e.admin.get("/v1/versions/" + base.id).status_code == 409
    assert undo(e.admin, base, head).status_code == 409
    alias.unlink()
    mode = e.file.stat().st_mode
    e.file.chmod(stat.S_IREAD)
    try:
        assert undo(e.admin, base, head).status_code == 409
        assert e.file.read_bytes() == b"keep"
    finally:
        e.file.chmod(mode)
    assert not rows(e, "PENDING")


def test_same_name_recreated_does_not_inherit_history(updater):
    e = updater
    write(e, "before deletion")
    base, head = rows(e)
    e.file.unlink()
    e.g = grant(e, "files.create", e.file.name)
    write(e, "new file", create=True)
    new = rows(e)[-1]
    assert new.number == 1 and new.lineage != head.lineage
    assert undo(e.admin, base, new).status_code == 409
    assert e.file.read_bytes() == b"new file"


def test_paging_includes_only_finished_versions(updater):
    e = updater
    write(e, "record")
    base, head = rows(e)
    # Populate the previous pages without consuming the agent's operation quota.
    from app.product.store import uid

    with e.sessions() as db:
        for _ in range(20):
            db.add(
                FileVersion(
                    scope=base.scope,
                    name="other.txt",
                    lineage=uid(),
                    number=1,
                    kind="CREATE",
                    state="READY",
                    size=base.size,
                    digest=base.digest,
                    operation=uid(),
                )
            )
        db.commit()
    first = e.admin.get("/v1/versions").json()
    last = e.admin.get("/v1/versions?offset=20").json()
    assert len(first["items"]) == 20 and first["total"] == 22
    assert [item["id"] for item in last["items"]] == [head.id, base.id]
    assert all(item["status"] == "DAMAGED" for item in first["items"])
