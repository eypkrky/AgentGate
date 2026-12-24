"""Version history and recovery on real temporary workspace files."""

from unittest.mock import patch

import pytest
from test_actions import desktop as desktop
from test_actions import review_as
from test_file_actions import approve, change, execute, propose
from test_file_actions import creator as creator
from test_file_actions import updater as updater
from test_workspace import env as env

from app.product.store import FileVersion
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
