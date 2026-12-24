"""Reviewed removal from the dedicated desktop directory. No permanent delete."""

import hashlib
import os
import re
import stat
from contextlib import suppress
from dataclasses import dataclass, field

from app.services.decisions import Control

from .desktop import Snapshot, linked, snapshot, text_name, text_root, verify_previous
from .proposals import Proposal
from .source import SourceError
from .store import QuarantineItem, audit
from .tools import Tool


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
    )
