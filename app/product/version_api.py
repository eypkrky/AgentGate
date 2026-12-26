"""Administrator-only history in the configured local workspace."""

import stat

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from .admin import close_file_grants
from .auth import Body, admin, human, session
from .desktop import publish_text, snapshot
from .proposals import APPROVAL_TTL
from .quarantine import restoring, same_file_name
from .source import SourceError
from .store import FileVersion, Job, audit, lock, now, uid
from .versions import RollbackChange, archive_tools, matches, operation_rows

router = APIRouter(prefix="/v1/versions")


def workspaces(request):
    archives = archive_tools(request.app.state.registry)
    if not archives:
        raise HTTPException(404, "Sürüm geçmişi bu çalışma alanında açık değil.")
    return archives


def ready(db, archives):
    return db.query(FileVersion).filter(
        FileVersion.scope.in_(tuple(archives)), FileVersion.state == "READY"
    )


def selected(db, archives, version_id):
    row = ready(db, archives).filter_by(id=version_id).first()
    if row is None:
        raise HTTPException(404, "Sürüm bulunamadı.")
    return row


def active_file(db, archive, name):
    head = archive.latest(db, name)
    try:
        current = snapshot(archive.path(name))
    except SourceError:
        return head, None, "MISSING"
    if not matches(head, current):
        return head, None, "CHANGED"
    if restoring(db, name):
        return head, None, "BUSY"
    if not current.version[-1] & stat.S_IWUSR:
        return head, None, "READ_ONLY"
    try:
        archive.read(head)
    except SourceError:
        return head, None, "DAMAGED_HEAD"
    return head, current, None


def status_of(row, active):
    head, _, problem = active
    if problem:
        return problem
    if head.lineage != row.lineage:
        return "OTHER_LINEAGE"
    if head.id == row.id:
        return "CURRENT"
    if head.digest == row.digest:
        return "IDENTICAL"
    return "AVAILABLE"


def metadata(row, status, archives):
    item = dict(
        id=row.id,
        name=row.name,
        number=row.number,
        kind=row.kind,
        created=row.created,
        actor=row.actor,
        agent=row.agent,
        operation=row.operation,
        size=row.size,
        source=row.source,
        status=status,
    )
    if len(archives) > 1:
        # The registry has unique tool names. No host paths or scope digests
        # need to leave the server to distinguish two files with the same name.
        item["archive_tool"] = archives[row.scope].name
    return item


@router.get("")
def history(
    request: Request,
    offset: int = Query(0, ge=0),
    name: str | None = Query(None, max_length=80),
    actor=Depends(admin),
    db=Depends(session),
):
    archives = workspaces(request)
    entries = ready(db, archives)
    if name:
        entries = entries.filter(same_file_name(FileVersion.name, name))
    total = entries.count()
    page_size = 20
    offset = min(offset, max(0, (total - 1) // page_size * page_size))
    items = []
    files = {}
    for row in entries.order_by(FileVersion.seq.desc()).offset(offset).limit(page_size):
        archive = archives[row.scope].archive
        key = (row.scope, row.name)
        if key not in files:
            files[key] = active_file(db, archive, row.name)
        status = status_of(row, files[key])
        try:
            archive.read(row)
        except SourceError:
            status = "DAMAGED"
        items.append(metadata(row, status, archives))
    return dict(items=items, total=total, offset=offset, page_size=page_size)


@router.get("/{version_id}")
def compare(
    version_id: str, request: Request, actor=Depends(admin), db=Depends(session)
):
    lock(db, shared=True)
    archives = workspaces(request)
    row = selected(db, archives, version_id)
    archive = archives[row.scope].archive
    active = active_file(db, archive, row.name)
    status = status_of(row, active)
    try:
        target = archive.read(row)
    except SourceError:
        raise HTTPException(409, "Arşiv kopyası eksik veya değiştirilmiş.") from None
    preview = dict(text=target.text, bytes=row.size)
    result = metadata(row, status, archives)
    if status == "AVAILABLE":
        head, current, _ = active
        preview.update(before=current.text, previous_bytes=head.size)
        result.update(current_id=head.id, current_number=head.number)
    return {**result, "preview": preview}


class RollbackInput(Body):
    current_id: str = Field(pattern=r"^[a-f0-9]{32}$")


@router.post("/{version_id}/rollback")
def rollback(
    version_id: str,
    data: RollbackInput,
    request: Request,
    actor=Depends(admin),
    db=Depends(session),
):
    # human() acquired the exclusive lock. Only server-side, verified bytes
    # from the current file's lineage can become the next version.
    archives = workspaces(request)
    row = selected(db, archives, version_id)
    tool = archives[row.scope]
    archive = tool.archive
    active = active_file(db, archive, row.name)
    head, current, _ = active
    if status_of(row, active) != "AVAILABLE" or data.current_id != head.id:
        raise HTTPException(
            409,
            "Güncel dosya veya sürüm değişti. Listeyi yenileyip yeniden karşılaştırın.",
        )
    try:
        target = archive.read(row)
    except SourceError:
        raise HTTPException(409, "Arşiv kopyası eksik veya değiştirilmiş.") from None
    change = RollbackChange(
        target.text, archive, head.name, current, original=target.raw
    )
    operation = uid()
    new = archive.reserve(db, operation, actor.user, change)
    new.kind = "ROLLBACK"
    new.source = row.id
    audit(
        db, actor.user, "ROLLBACK_STARTED", operation, source=row.id, previous=head.id
    )
    db.commit()

    # The committed PENDING row blocks all older file access even if the
    # process exits after os.replace but before closing grants.
    config = lock(db)
    try:
        if admin(human(request, db)).user != actor.user:
            raise HTTPException(403, "Oturum değişti.")
        if archive.read(row).raw != target.raw:
            raise SourceError("VERSION_MODIFIED")
        with archive.stage(db, operation, change):
            publish_text(archive.path, change.name, change, update=True)
    except (SourceError, HTTPException) as error:
        archive.finish(db, operation, False)
        audit(
            db,
            actor.user,
            "ROLLBACK_BLOCKED",
            operation,
            code=str(error) if isinstance(error, SourceError) else "ACCESS_CHANGED",
        )
        db.commit()
        if isinstance(error, HTTPException):
            raise
        raise HTTPException(
            409,
            "Dosya değiştirilemedi. Çalışma alanını ve arşiv kopyasını kontrol edin.",
        ) from None
    try:
        archive.finish(db, operation, True)
    except SourceError:
        raise HTTPException(
            503,
            "Sonuç doğrulanamadı. Yeniden denemeden önce AgentGate’i yeniden başlatın.",
        ) from None
    revoked = close_file_grants(
        db,
        actor.user,
        config,
        change.name,
        registry=request.app.state.registry,
        restored_root=tool.root_dir,
    )
    audit(
        db,
        actor.user,
        "FILE_ROLLED_BACK",
        operation,
        version=new.id,
        source=row.id,
        revoked=revoked,
    )
    db.commit()
    return {**metadata(new, "CURRENT", archives), "revoked": revoked}


def reconcile_versions(db, config, registry, proposals=None, *, stale_only=False):
    """Verify publication without replaying writes or taking a live worker's claim."""
    archives = archive_tools(registry)
    if not archives:
        return
    operations = (
        db.query(FileVersion.scope, FileVersion.operation)
        .filter(FileVersion.scope.in_(tuple(archives)), FileVersion.state == "PENDING")
        .distinct()
        .all()
    )
    for scope, operation in operations:
        tool = archives[scope]
        archive = tool.archive
        rows = operation_rows(db, operation)
        pending = rows[-1]
        job = db.get(Job, operation) if pending.kind != "ROLLBACK" else None
        if stale_only and (not job or job.created + APPROVAL_TTL > now()):
            continue
        if (
            job and job.stage == "RUNNING" and proposals is not None
            and proposals.is_remote(job) and job.created + APPROVAL_TTL > now()
        ):
            continue
        latest = archive.latest(db, pending.name)
        try:
            if latest and latest.seq > pending.seq:
                raise SourceError("VERSION_SUPERSEDED")
            for row in rows:
                archive.read(row)
            archive.finish(db, operation, True)
        except SourceError:
            archive.finish(db, operation, False)
        revoked = 0
        if pending.kind == "ROLLBACK":
            # A crash can leave the live file or its identity in doubt. Never
            # carry older access across an interrupted administrative restore.
            revoked = close_file_grants(
                db,
                "system",
                config,
                pending.name,
                registry=registry,
                restored_root=tool.root_dir,
            )
        else:
            if job and job.stage == "RUNNING":
                job.stage, job.code = "UNKNOWN", "WRITE_UNKNOWN"
                job.updated = job.finished = now()
                audit(db, "system", job.stage, job.id, code=job.code)
        audit(
            db,
            "system",
            "VERSION_RECONCILED",
            operation,
            state=pending.state,
            revoked=revoked,
        )
