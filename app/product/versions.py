"""Workspace-bound immutable copies of successful local text writes."""

import hashlib
import os
import re
import stat
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field

from .desktop import Snapshot, linked, snapshot, verify_previous
from .proposals import Proposal
from .quarantine import same_file_name
from .source import SourceError
from .store import FileVersion, audit, uid
from .tools import Tool


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def stamp(saved):
    # A quarantine move can change ctime while retaining identity and content.
    dev, inode, size, modified, _, mode = saved.version
    return digest(repr((dev, inode, size, modified, mode)).encode())


def matches(version, saved):
    return (
        version is not None
        and version.stamp == stamp(saved)
        and version.digest == digest(saved.raw)
    )


def operation_rows(db, operation):
    return (
        db.query(FileVersion)
        .filter_by(operation=operation)
        .order_by(FileVersion.seq)
        .all()
    )


class VersionArchive:
    def __init__(self, path, scope):
        self.path = path
        self.scope = digest(("versions-v1:" + scope).encode())

    def location(self, row, *, create=False):
        if row.scope != self.scope or not re.fullmatch("[a-f0-9]{32}", row.id):
            raise SourceError("VERSION_UNSAFE")
        directory = self.path(row.name).parent / ".versions"
        if create:
            directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if linked(info) or not stat.S_ISDIR(info.st_mode):
            raise SourceError("VERSION_UNSAFE")
        return directory / row.id

    def read(self, row):
        try:
            saved = snapshot(self.location(row))
        except (OSError, SourceError):
            raise SourceError("VERSION_UNAVAILABLE") from None
        if len(saved.raw) != row.size or digest(saved.raw) != row.digest:
            raise SourceError("VERSION_MODIFIED")
        return saved

    def latest(self, db, name):
        return (
            db.query(FileVersion)
            .filter_by(scope=self.scope, state="READY")
            .filter(same_file_name(FileVersion.name, name))
            .order_by(FileVersion.seq.desc())
            .first()
        )

    def reserve(self, db, operation, actor, change):
        previous = change.previous
        head = self.latest(db, change.name) if previous else None
        common = dict(
            scope=self.scope, name=change.name, operation=operation, state="PENDING"
        )
        if previous and matches(head, previous):
            lineage, number = head.lineage, head.number + 1
        else:
            lineage, number = uid(), 1
            if previous:
                # First edit of an unmanaged or externally replaced file.
                db.add(
                    FileVersion(
                        **common,
                        lineage=lineage,
                        number=1,
                        kind="BASE",
                        size=len(previous.raw),
                        digest=digest(previous.raw),
                        stamp=stamp(previous),
                    )
                )
                db.flush()
                number = 2
        row = FileVersion(
            **common,
            lineage=lineage,
            number=number,
            kind="UPDATE" if previous else "CREATE",
            size=len(change.payload),
            digest=digest(change.payload),
            actor=actor,
        )
        db.add(row)
        return row

    def save_copy(self, row, raw, created):
        file = self.location(row, create=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(file, flags, 0o600), "wb") as handle:
            created.append((row, os.fstat(handle.fileno())))
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        self.read(row)

    @contextmanager
    def stage(self, db, operation, change):
        rows = operation_rows(db, operation)
        created = []
        try:
            if not rows or any(
                r.state != "PENDING" or r.name != change.name for r in rows
            ):
                raise SourceError("VERSION_UNAVAILABLE")
            if change.previous:
                verify_previous(self.path(change.name), change)
                if rows[0].kind == "BASE":
                    self.save_copy(rows[0], change.previous.raw, created)
                else:
                    current = self.latest(db, change.name)
                    if (
                        not matches(current, change.previous)
                        or current.lineage != rows[-1].lineage
                    ):
                        raise SourceError("FILE_CHANGED")
                    # An existing copy must still be usable before replacing the live file.
                    self.read(current)
            self.save_copy(rows[-1], change.payload, created)
            yield
        except (SourceError, OSError) as error:
            # Only remove artifacts created here, never a colliding path.
            for row, identity in created:
                with suppress(OSError, SourceError):
                    file = self.location(row)
                    if os.path.samestat(file.lstat(), identity):
                        file.unlink()
            if isinstance(error, SourceError):
                raise
            raise SourceError("WRITE_FAILED") from None

    def finish(self, db, operation, success):
        rows = operation_rows(db, operation)
        if not success:
            for row in rows:
                row.state = "FAILED"
            return
        head = rows[-1]
        saved = snapshot(self.path(head.name))
        if digest(saved.raw) != head.digest:
            raise SourceError("FILE_CHANGED")
        head.stamp = stamp(saved)
        for row in rows:
            row.state = "READY"
        audit(
            db,
            head.actor,
            "FILE_VERSION",
            operation,
            version=head.id,
            number=head.number,
        )


@dataclass(frozen=True)
class FileChange(Proposal):
    archive: VersionArchive = field(repr=False)
    name: str
    previous: Snapshot | None = field(default=None, repr=False)

    @property
    def payload(self):
        bom = b"\xef\xbb\xbf"
        prefix = bom if self.previous and self.previous.raw.startswith(bom) else b""
        return prefix + super().payload

    def preview(self):
        preview = super().preview()
        if self.previous:
            preview.update(
                before=self.previous.text, previous_bytes=len(self.previous.raw)
            )
        return preview

    def reserve(self, db, job):
        self.archive.reserve(db, job.id, job.user, self).agent = job.agent

    def stage(self, db, job):
        return self.archive.stage(db, job.id, self)

    def finish(self, db, job, success):
        self.archive.finish(db, job.id, success)


@dataclass(frozen=True, kw_only=True)
class RollbackChange(FileChange):
    # Previous content can be empty or include a BOM. Restore the exact bytes.
    original: bytes = field(repr=False)

    @property
    def payload(self):
        return self.original


@dataclass(frozen=True, kw_only=True)
class VersionedTool(Tool):
    archive: VersionArchive


def archive_tools(registry) -> dict[str, VersionedTool]:
    """One representative tool per active archive, regardless of registry order."""
    return {
        tool.archive.scope: tool
        for tool in sorted(registry.tools.values(), key=lambda item: item.name)
        if isinstance(tool, VersionedTool)
    }


def archive_for(registry):
    """Backwards-compatible availability check for the admin panel."""
    tool = next(iter(archive_tools(registry).values()), None)
    return tool.archive if tool else None
