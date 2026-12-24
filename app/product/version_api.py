"""Administrator-only history in the configured local workspace."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .auth import admin, session
from .desktop import snapshot
from .quarantine import same_file_name
from .source import SourceError
from .store import FileVersion, lock
from .versions import archive_for, matches

router = APIRouter(prefix="/v1/versions")


def workspace(request):
    archive = archive_for(request.app.state.registry)
    if archive is None:
        raise HTTPException(404, "Sürüm geçmişi bu çalışma alanında açık değil.")
    return archive


def ready(db, archive):
    return db.query(FileVersion).filter_by(scope=archive.scope, state="READY")


def selected(db, archive, version_id):
    row = ready(db, archive).filter_by(id=version_id).first()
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


def metadata(row, status):
    return dict(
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


@router.get("")
def history(
    request: Request,
    offset: int = Query(0, ge=0),
    name: str | None = Query(None, max_length=80),
    actor=Depends(admin),
    db=Depends(session),
):
    archive = workspace(request)
    entries = ready(db, archive)
    if name:
        entries = entries.filter(same_file_name(FileVersion.name, name))
    total = entries.count()
    page_size = 20
    offset = min(offset, max(0, (total - 1) // page_size * page_size))
    items = []
    files = {}
    for row in entries.order_by(FileVersion.seq.desc()).offset(offset).limit(page_size):
        if row.name not in files:
            files[row.name] = active_file(db, archive, row.name)
        status = status_of(row, files[row.name])
        try:
            archive.read(row)
        except SourceError:
            status = "DAMAGED"
        items.append(metadata(row, status))
    return dict(items=items, total=total, offset=offset, page_size=page_size)


@router.get("/{version_id}")
def compare(
    version_id: str, request: Request, actor=Depends(admin), db=Depends(session)
):
    lock(db, shared=True)
    archive = workspace(request)
    row = selected(db, archive, version_id)
    active = active_file(db, archive, row.name)
    status = status_of(row, active)
    try:
        target = archive.read(row)
    except SourceError:
        raise HTTPException(409, "Arşiv kopyası eksik veya değiştirilmiş.") from None
    preview = dict(text=target.text, bytes=row.size)
    result = metadata(row, status)
    if status == "AVAILABLE":
        head, current, _ = active
        preview.update(before=current.text, previous_bytes=head.size)
        result.update(current_id=head.id, current_number=head.number)
    return {**result, "preview": preview}
