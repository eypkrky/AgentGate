"""Reviewed removal from the dedicated desktop directory. No permanent delete."""

import hashlib
import os
import re
import stat
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import func

from .decisions import Control

from .desktop import Snapshot, linked, snapshot, text_name, text_root, verify_previous
from .proposals import Proposal
from .source import SourceError
from .store import FileVersion, QuarantineItem, audit
from .tools import Tool


def same_file_name(column, name):
    # Desktop names use ASCII only. Windows grants are case insensitive.
    return func.lower(column) == name.lower() if os.name == "nt" else column == name


def restoring(db, name):
    return (
        db.query(QuarantineItem.id)
        .filter(
            QuarantineItem.state == "RESTORING",
            same_file_name(QuarantineItem.name, name),
        )
        .first()
        is not None
        or db.query(FileVersion.id)
        .filter(
            FileVersion.kind == "ROLLBACK",
            FileVersion.state == "PENDING",
            same_file_name(FileVersion.name, name),
        )
        .first()
        is not None
    )


def restore_pending(db, grant):
    return grant.tool.startswith("files.") and restoring(db, grant.resource)


@dataclass(frozen=True)
class Removal(Proposal):
    previous: Snapshot = field(repr=False)
    name: str
    scope: str

    @property
    def payload(self):
        return self.previous.raw

    def preview(self):
        # Permission to remove does not grant access to the file's contents.
        return {
            "kind": "quarantine",
            "id": self.id,
            "bytes": len(self.payload),
            "modified": self.previous.version[3] // 1_000_000_000,
        }

    def reserve(self, db, job):
        db.add(
            QuarantineItem(
                id=self.id,
                job=job.id,
                scope=self.scope,
                name=self.name,
                size=len(self.payload),
                digest=hashlib.sha256(self.payload).hexdigest(),
                state="MOVING",
            )
        )

    def finish(self, db, job, success):
        item = db.get(QuarantineItem, self.id)
        item.state = "HELD" if success else "FAILED"
        if success:
            audit(
                db, job.user, "FILE_QUARANTINED", job.id, item=self.id, bytes=item.size
            )


def directory_info(path):
    info = path.lstat()
    if linked(info) or not stat.S_ISDIR(info.st_mode):
        raise SourceError("QUARANTINE_UNSAFE")
    return info


class Quarantine:
    def __init__(self, folder):
        self.path, root_scope = text_root(folder)
        self.scope = hashlib.sha256(
            ("quarantine-v1:" + root_scope).encode()
        ).hexdigest()

    def prepare(self, name, arguments):
        if arguments:
            raise SourceError("POLICY_DENIED")
        saved = snapshot(self.path(name))
        return Removal("", saved, name, self.scope)

    def verify(self, name, proposal):
        if (
            not isinstance(proposal, Removal)
            or proposal.scope != self.scope
            or proposal.name != name
        ):
            raise SourceError("FILE_DENIED")
        verify_previous(self.path(name), proposal)

    def location(self, name, ticket, *, reserve=False):
        # The working name and the ticket are independent, server-owned components.
        if not re.fullmatch("[0-9a-f]{32}", ticket):
            raise SourceError("QUARANTINE_UNSAFE")
        directory = self.path(name).parent / ".quarantine"
        if reserve:
            directory.mkdir(mode=0o700, exist_ok=True)
        parent = directory_info(directory)
        entry = directory / ticket
        if reserve:
            entry.mkdir(mode=0o700, exist_ok=False)
        child = directory_info(entry)
        if child.st_dev != parent.st_dev or not os.path.samestat(
            parent, directory_info(directory)
        ):
            raise SourceError("QUARANTINE_UNSAFE")
        return entry / "original"

    def move(self, name, proposal):
        self.verify(name, proposal)
        destination = None
        try:
            destination = self.location(name, proposal.id, reserve=True)
            self.verify(name, proposal)
            # The destination lives in a freshly reserved private directory.
            os.rename(self.path(name), destination)
        except (OSError, SourceError) as error:
            if destination is not None:
                with suppress(OSError):
                    destination.parent.rmdir()
            if isinstance(error, SourceError):
                raise
            raise SourceError("QUARANTINE_FAILED") from None
        return {"text": f"{name} karantinaya taşındı.", "bytes": len(proposal.payload)}

    def checked_source(self, item):
        if item.scope != self.scope or item.state not in (
            "HELD",
            "MOVING",
            "RESTORING",
        ):
            raise SourceError("QUARANTINE_UNSAFE")
        try:
            file = self.location(item.name, item.id)
            file.lstat()
            saved = snapshot(file)
        except FileNotFoundError:
            raise SourceError("QUARANTINE_MISSING") from None
        except (OSError, SourceError):
            raise SourceError("QUARANTINE_UNSAFE") from None
        if (
            len(saved.raw) != item.size
            or hashlib.sha256(saved.raw).hexdigest() != item.digest
        ):
            raise SourceError("QUARANTINE_MODIFIED")
        return file

    def restored_copy_matches(self, item):
        try:
            saved = snapshot(self.path(item.name))
            return (
                len(saved.raw) == item.size
                and hashlib.sha256(saved.raw).hexdigest() == item.digest
            )
        except SourceError:
            return False

    def inspect(self, item):
        try:
            self.checked_source(item)
            self.path(item.name).lstat()
        except FileNotFoundError:
            return "AVAILABLE"
        except SourceError as error:
            return str(error)
        except OSError:
            return "QUARANTINE_UNSAFE"
        return "FILE_EXISTS"

    def restore(self, item):
        destination = self.path(item.name)
        source = self.checked_source(item)
        # Never use replace here. Both branches refuse an occupied destination,
        # including an entry created after an administrator opened the panel.
        try:
            if os.name == "nt":
                os.rename(source, destination)
            else:
                os.link(source, destination, follow_symlinks=False)
        except FileExistsError:
            raise SourceError("FILE_EXISTS") from None
        except OSError:
            raise SourceError("RESTORE_FAILED") from None
        if os.name != "nt":
            try:
                if not os.path.samestat(source.lstat(), destination.lstat()):
                    raise SourceError("RESTORE_CHECK")
                source.unlink()
            except OSError:
                raise SourceError("RESTORE_CHECK") from None
        with suppress(OSError):
            source.parent.rmdir()


@dataclass(frozen=True, kw_only=True)
class DeleteTool(Tool):
    storage: Quarantine


def delete_tool(folder):
    storage = Quarantine(folder)
    return DeleteTool(
        "files.delete",
        "Dosyayı karantinaya taşı",
        Control(
            "APPROVAL",
            "FILE_DELETE",
            "Dosyayı kaldırmak için ayrı bir kişinin onayı gerekli.",
            80,
            "HIGH",
        ),
        text_name,
        storage.move,
        storage.scope,
        hint="notlar.txt",
        prepare=storage.prepare,
        verify=storage.verify,
        storage=storage,
        classification="write",
        root_dir=str(Path(folder).resolve()),
    )
