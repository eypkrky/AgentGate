"""Single-tenant administration. All access changes invalidate queued work."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import func

from app.core.security import generate_api_key, hash_api_key
from app.services.decisions import ORDER

from .auth import Body, admin, human, session
from .behavior import control
from .gateway import summary
from .planner import choices
from .quarantine import DeleteTool, restoring, same_file_name
from .shop import SHOP, Purchase
from .source import SourceError
from .store import (
    Assignment,
    Event,
    Grant,
    Installation,
    Job,
    Login,
    Policy,
    QuarantineItem,
    User,
    Worker,
    audit,
    lock,
    now,
)
from .tools import NAME, ORDER_STATUS
from .versions import archive_for

router = APIRouter(prefix="/v1")


class Invite(Body):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,47}$")
    role: Literal["support", "reviewer", "auditor"]


class AgentInput(Body):
    name: str = Field(min_length=2, max_length=64)
    owner: str = Field(pattern="^[a-f0-9]{32}$")


class AssignmentInput(Body):
    user: str = Field(pattern="^[a-f0-9]{32}$")
    order_id: int = Field(ge=1, le=2147483647)
    hours: int = Field(ge=1, le=168, default=8)


class GrantInput(Body):
    agent: str = Field(pattern="^[a-f0-9]{32}$")
    tool: str = Field(pattern=NAME)
    resource: str = Field(min_length=1, max_length=120)
    hours: int = Field(default=1, ge=1, le=168)
    review: bool = False


class Limits(Body):
    version: int = Field(ge=1)
    max_calls: int = Field(ge=4, le=1000)
    max_orders: int = Field(ge=3, le=500)
    monitor_at: int = Field(ge=1)
    review_at: int = Field(ge=2)


def cancel(db, actor_id, reason, *filters):
    jobs = db.query(Job).filter(
        Job.stage.in_(("WAITING", "READY", "PLANNING", "RUNNING")), *filters
    )
    for job in jobs:
        job.stage, job.code, job.updated = "CANCELLED", reason, now()
        if job.review == "PENDING":
            job.review = "CANCELLED"
        audit(db, actor_id, "CANCELLED", job.id, code=reason)


def policy_view(p):
    return {field: getattr(p, field) for field in Limits.model_fields}


def support(db, user_id):
    user = db.get(User, user_id)
    if not user or not user.active or user.role != "support":
        raise HTTPException(422, "Aktif bir destek hesabı seçin.")
    return user


@router.post("/users")
def invite(data: Invite, request: Request, actor=Depends(admin), db=Depends(session)):
    lock(db)
    user = db.query(User).filter_by(name=data.name).first()
    if user and (
        user.password or user.external_id or user.role != data.role or not user.active
    ):
        raise HTTPException(409, "Kullanıcı zaten var.")
    if not user:
        user = User(name=data.name, role=data.role)
        db.add(user)
    token = generate_api_key()
    if request.app.state.oidc:
        token = None
    user.invitation, user.expiry = (
        (hash_api_key(token), now() + 1800) if token else (None, None)
    )
    db.flush()
    audit(db, actor.user, "INVITE", user.id, role=user.role)
    db.commit()
    return {"id": user.id, "token": token, "expiry": user.expiry}


@router.post("/users/{user_id}/suspend")
def suspend_user(user_id: str, actor=Depends(admin), db=Depends(session)):
    lock(db)
    user = db.get(User, user_id)
    if not user or user.role == "admin":
        raise HTTPException(403, "Bu hesap kapatılamaz.")
    user.active = False
    user.invitation = None
    db.query(Login).filter_by(user=user_id).delete()
    db.query(Grant).filter_by(user=user_id).update({"active": False})
    db.query(Worker).filter_by(owner=user_id).update({"active": False, "digest": None})
    cancel(
        db,
        actor.user,
        "USER_DISABLED",
        (Job.user == user.id) | (Job.reviewer == user.id),
    )
    audit(db, actor.user, "USER_DISABLED", user.id)
    db.commit()
    return {"active": False}


@router.post("/agents")
def agent_add(data: AgentInput, actor=Depends(admin), db=Depends(session)):
    lock(db)
    support(db, data.owner)
    if db.query(Worker).filter_by(name=data.name).first():
        raise HTTPException(409, "Ajan adı kullanımda.")
    agent = Worker(owner=data.owner, name=data.name, expiry=now() + 90 * 86400)
    db.add(agent)
    db.flush()
    audit(db, actor.user, "WORKER_CREATED", agent.id, owner=agent.owner)
    db.commit()
    return {"id": agent.id}


@router.post("/agents/{agent_id}/{operation}")
def change_worker(
    agent_id: str,
    operation: Literal["suspend", "resume", "rotate"],
    actor=Depends(admin),
    db=Depends(session),
):
    lock(db)
    worker = db.get(Worker, agent_id)
    if not worker:
        raise HTTPException(404, "Ajan bulunamadı.")
    if operation != "suspend":
        support(db, worker.owner)
    if operation == "rotate" and not worker.active:
        raise HTTPException(409, "Önce ajanı etkinleştirin.")
    worker.generation += 1
    worker.active = operation != "suspend"
    if not worker.active:
        db.query(Grant).filter_by(agent=worker.id).update({"active": False})
    worker.expiry = now() + 90 * 86400
    token = generate_api_key() if operation == "rotate" else None
    worker.digest = hash_api_key(token) if token else None
    db.query(Login).filter_by(agent=worker.id).delete()
    cancel(db, actor.user, "AGENT_CHANGED", Job.agent == worker.id)
    audit(db, actor.user, "AGENT_" + operation.upper(), worker.id)
    db.commit()
    return {"active": worker.active, "key": token}


@router.post("/grants")
def issue_grant(
    data: GrantInput, request: Request, actor=Depends(admin), db=Depends(session)
):
    config = lock(db)
    agent = db.get(Worker, data.agent)
    if not agent or not agent.active or agent.expiry <= now():
        raise HTTPException(422, "Etkin bir ajan gerekli.")
    support(db, agent.owner)
    tool = request.app.state.registry.tools.get(data.tool)
    review = data.review or bool(tool and tool.minimum.action == "APPROVAL")
    action = request.app.state.registry.bind(
        data.tool, config.store, data.resource, review
    )
    if not action or data.tool == ORDER_STATUS or action.tool.minimum.action == "BLOCK":
        raise HTTPException(422, "Araç veya kaynak geçerli değil.")
    active = (
        db.query(Grant)
        .filter_by(agent=agent.id, tool=data.tool, resource=data.resource, active=True)
        .filter(Grant.expiry > now())
        .first()
    )
    if active:
        raise HTTPException(
            409, "Bu kaynak için etkin yetki var. Önce mevcut yetkiyi kaldırın."
        )
    grant = Grant(
        user=agent.owner,
        agent=agent.id,
        tool=data.tool,
        resource=data.resource,
        target=action.target,
        store=config.store,
        review=review,
        expiry=min(now() + data.hours * 3600, agent.expiry),
    )
    db.add(grant)
    db.flush()
    audit(
        db,
        actor.user,
        "GRANT_CREATED",
        grant.id,
        agent=agent.id,
        tool=grant.tool,
        expiry=grant.expiry,
    )
    db.commit()
    return {"id": grant.id, "expiry": grant.expiry}


@router.post("/grants/{grant_id}/revoke")
def revoke_grant(grant_id: str, actor=Depends(admin), db=Depends(session)):
    lock(db)
    grant = db.get(Grant, grant_id)
    if not grant:
        raise HTTPException(404, "Araç yetkisi bulunamadı.")
    grant.active = False
    db.query(Login).filter_by(grant_id=grant.id).delete()
    cancel(db, actor.user, "GRANT_REVOKED", Job.assignment == grant.id)
    audit(db, actor.user, "GRANT_REVOKED", grant.id)
    db.commit()
    return {"active": False}


def quarantine_storage(request):
    tool = request.app.state.registry.tools.get("files.delete")
    if not isinstance(tool, DeleteTool):
        raise HTTPException(404, "Karantina bu çalışma alanında açık değil.")
    return tool.storage


@router.get("/quarantine")
def quarantine_list(
    request: Request,
    offset: int = Query(0, ge=0),
    actor=Depends(admin),
    db=Depends(session),
):
    storage = quarantine_storage(request)
    entries = (
        db.query(QuarantineItem)
        .filter(
            QuarantineItem.scope == storage.scope,
            QuarantineItem.state.in_(("HELD", "MOVING", "CHECK", "RESTORING")),
        )
        .order_by(QuarantineItem.created.desc(), QuarantineItem.id.desc())
    )
    total = entries.count()
    page_size = 20
    offset = min(offset, max(0, (total - 1) // page_size * page_size))
    items = []
    for item in entries.offset(offset).limit(page_size):
        # An interrupted move can be recovered only when its reserved copy verifies.
        status = (
            storage.inspect(item)
            if item.state not in ("CHECK", "RESTORING")
            else "RESTORE_CHECK"
        )
        items.append(
            {
                "id": item.id,
                "job": item.job,
                "name": item.name,
                "size": item.size,
                "created": item.created,
                "status": status,
                "interrupted": item.state == "MOVING",
            }
        )
    return {"items": items, "offset": offset, "total": total, "page_size": page_size}


RESTORE_ERRORS = {
    "FILE_EXISTS": "Bu ad kullanılıyor. Mevcut dosyayı koruyarak başka bir adla saklayın.",
    "QUARANTINE_MODIFIED": "Karantina kopyası değişmiş. Geri yükleme engellendi.",
    "QUARANTINE_UNSAFE": "Karantina kopyası doğrulanamadı.",
    "QUARANTINE_MISSING": "Karantina kaydı diskte bulunamadı.",
    "RESTORE_FAILED": "Geri yüklenemedi. Dosya alanını kontrol edin.",
    "RESTORE_CHECK": "Hedefi ve karantina klasörünü kontrol edin. İşlemi tekrarlamayın.",
}


def close_file_grants(db, actor_id, config, name):
    match = same_file_name(Grant.resource, name)
    grants = (
        db.query(Grant)
        .filter(
            Grant.store == config.store,
            Grant.active.is_(True),
            Grant.tool.in_(
                ("files.read", "files.create", "files.update", "files.delete")
            ),
            match,
        )
        .all()
    )
    for grant in grants:
        grant.active = False
        db.query(Login).filter_by(grant_id=grant.id).delete()
        cancel(db, actor_id, "GRANT_REVOKED", Job.assignment == grant.id)
        audit(db, actor_id, "GRANT_REVOKED", grant.id, reason="FILE_RESTORED")
    return len(grants)


def reconcile_restores(db, config, registry):
    # Only called at local startup, before serving requests. A recovery never
    # replays a filesystem operation or overwrites an existing file.
    tool = registry.tools.get("files.delete")
    if not isinstance(tool, DeleteTool):
        return
    storage = tool.storage
    for item in db.query(QuarantineItem).filter_by(
        scope=storage.scope, state="RESTORING"
    ):
        state = storage.inspect(item)
        if state in ("AVAILABLE", "FILE_EXISTS"):
            item.state = "HELD"
        else:
            close_file_grants(db, "system", config, item.name)
            if state == "QUARANTINE_MISSING" and storage.restored_copy_matches(item):
                item.state = "RESTORED"
                item.restored = now()
            else:
                item.state = "CHECK"
        audit(
            db, "system", "RESTORE_RECONCILED", item.job, item=item.id, state=item.state
        )


@router.post("/quarantine/{item_id}/restore")
def restore_file(
    item_id: str,
    request: Request,
    data: Body | None = None,
    actor=Depends(admin),
    db=Depends(session),
):
    config = lock(db)
    storage = quarantine_storage(request)
    item = db.get(QuarantineItem, item_id)
    if not item or item.scope != storage.scope:
        raise HTTPException(404, "Karantina kaydı bulunamadı.")
    if item.state not in ("HELD", "MOVING") or restoring(db, item.name):
        raise HTTPException(409, "Bu kayıt geri yüklemeye açık değil.")
    # Persist the access barrier first. A process crash after publication must
    # not re-enable an older grant while recovery is pending.
    previous = item.state
    item.state = "RESTORING"
    audit(db, actor.user, "RESTORE_STARTED", item.job, item=item.id)
    db.commit()
    config = lock(db)
    item = db.get(QuarantineItem, item_id, populate_existing=True)
    if not item or item.state != "RESTORING" or item.scope != storage.scope:
        raise HTTPException(409, "Kayıt durumu değişti.")
    try:
        storage.restore(item)
    except SourceError as error:
        code = str(error)
        item.state = previous
        if code == "RESTORE_CHECK":
            item.state = "CHECK"
            close_file_grants(db, actor.user, config, item.name)
        audit(db, actor.user, "RESTORE_BLOCKED", item.job, item=item.id, code=code)
        db.commit()
        raise HTTPException(
            409, RESTORE_ERRORS.get(code, "Dosya doğrulanamadı.")
        ) from None
    revoked = close_file_grants(db, actor.user, config, item.name)
    item.state = "RESTORED"
    item.restored = now()
    audit(db, actor.user, "FILE_RESTORED", item.job, item=item.id, revoked=revoked)
    db.commit()
    return {
        "id": item.id,
        "name": item.name,
        "restored": item.restored,
        "revoked": revoked,
    }


@router.post("/assignments")
def assign(data: AssignmentInput, actor=Depends(admin), db=Depends(session)):
    config = lock(db)
    support(db, data.user)
    if config.store == SHOP and not db.get(Purchase, data.order_id):
        raise HTTPException(404, "Bu sipariş mağazada bulunamadı.")
    if config.store == SHOP and (
        db.query(Assignment.id)
        .filter_by(
            user=data.user, store=config.store, order_id=data.order_id, active=True
        )
        .filter(Assignment.expiry > now())
        .first()
    ):
        raise HTTPException(409, "Aynı sipariş için bu çalışanın açık bir ataması var.")
    a = Assignment(
        user=data.user,
        order_id=data.order_id,
        expiry=now() + data.hours * 3600,
        store=config.store,
    )
    db.add(a)
    db.flush()
    audit(db, actor.user, "ASSIGNED", a.id, user=a.user, expiry=a.expiry)
    db.commit()
    return {"id": a.id}


@router.post("/assignments/{assignment_id}/revoke")
def revoke(assignment_id: str, actor=Depends(admin), db=Depends(session)):
    lock(db)
    assignment = db.get(Assignment, assignment_id)
    if not assignment:
        raise HTTPException(404, "Atama bulunamadı.")
    assignment.active = False
    cancel(db, actor.user, "ASSIGNMENT_REVOKED", Job.assignment == assignment_id)
    audit(db, actor.user, "REVOKED", assignment_id)
    db.commit()
    return {"active": False}


@router.post("/pause")
def pause(paused: bool, actor=Depends(admin), db=Depends(session)):
    conf = lock(db)
    conf.paused = paused
    if paused:
        cancel(db, actor.user, "PAUSED")
    audit(db, actor.user, "PAUSED" if paused else "RESUMED", "installation")
    db.commit()
    return {"paused": paused}


@router.post("/policies/{operation}")
def policy(
    operation: Literal["preview", "publish"],
    data: Limits,
    actor=Depends(admin),
    db=Depends(session),
):
    if not data.monitor_at < data.review_at <= data.max_orders <= data.max_calls:
        raise HTTPException(422, "İzleme < onay ≤ kaynak sınırı ≤ istek sınırı olmalı.")
    config = lock(db)
    if data.version != config.policy:
        raise HTTPException(409, "Kural değişti. Önce güncelleyin.")
    if operation == "preview":
        current = db.get(Policy, config.policy)
        jobs = (
            db.query(Job)
            .filter(Job.created >= now() - 7 * 86400)
            .order_by(Job.created.desc(), Job.id.desc())
            .limit(1000)
        )
        result = {
            "evaluated": 0,
            "excluded": 0,
            "changed": 0,
            "new_blocks": 0,
            "new_reviews": 0,
        }
        for job in jobs:
            if not job.features or not job.target:
                result["excluded"] += 1
                continue
            old, new = (
                control(job.features, current).action,
                control(job.features, data).action,
            )
            minimum = (job.risk or {}).get("minimum", "ALLOW")
            old, new = (max((v, minimum), key=ORDER.index) for v in (old, new))
            result["evaluated"] += 1
            result["changed"] += old != new
            result["new_blocks"] += old != new and new == "BLOCK"
            result["new_reviews"] += old != new and new == "APPROVAL"
        return result
    config.policy += 1
    new = Policy(**{**data.model_dump(), "version": config.policy})
    db.add(new)
    cancel(db, actor.user, "POLICY_CHANGED")
    audit(db, actor.user, "POLICY", str(config.policy), previous=data.version)
    db.commit()
    return policy_view(new)


@router.get("/state")
def state(
    request: Request,
    before: int | None = None,
    stage: str | None = Query(None, pattern="^[A-Z_]{2,24}$"),
    decision: Literal["ALLOW", "MONITOR", "APPROVAL", "BLOCK"] | None = None,
    identifier: str | None = Query(None, pattern="^[a-f0-9]{8,32}$"),
    offset: int = Query(0, ge=0, le=100000),
    actor=Depends(human),
    db=Depends(session),
):
    config = db.get(Installation, 1)
    user = db.get(User, actor.user)
    source = request.app.state.source
    jobs = db.query(Job)
    data = {
        "user": {"id": user.id, "name": user.name, "role": user.role},
        "store": config.store,
        "paused": config.paused,
        "source": source.mode,
        "models": choices(),
        "policy": policy_view(db.get(Policy, config.policy)),
    }
    if actor.role in ("admin", "support"):
        registry = request.app.state.registry
        if actor.role == "admin":
            data["folder_name"] = getattr(request.app.state, "folder_name", None)
            data["versions_enabled"] = archive_for(registry) is not None
            data["quarantine_enabled"] = isinstance(
                registry.tools.get("files.delete"), DeleteTool
            )
        data["tools"] = [
            {
                "name": t.name,
                "title": t.title,
                "minimum": t.minimum.action,
                "hint": t.hint,
                "options": t.options,
                "write": t.prepare is not None,
            }
            for t in registry.tools.values()
            if t.name != ORDER_STATUS
        ]
        grants = db.query(Grant).filter(
            Grant.active.is_(True), Grant.expiry > now(), Grant.store == config.store
        )
        if actor.role == "support":
            grants = grants.filter_by(user=user.id)
        data["grants"] = [
            {
                "id": g.id,
                "agent": g.agent,
                "tool": g.tool,
                "resource": g.resource,
                "expiry": g.expiry,
                "review": g.review,
            }
            for g in grants.order_by(Grant.expiry.desc()).limit(200)
        ]
        agents = db.query(Worker)
        assignments = db.query(Assignment).filter(
            Assignment.active.is_(True), Assignment.expiry > now()
        )
        if actor.role == "support":
            agents = agents.filter_by(owner=user.id)
            assignments = assignments.filter_by(user=user.id)
            jobs = jobs.filter_by(user=user.id)
        data["agents"] = [
            {
                "id": w.id,
                "name": w.name,
                "owner": w.owner,
                "active": w.active,
                "external": bool(w.digest),
                "expiry": w.expiry,
            }
            for w in agents.order_by(Worker.name).limit(200)
        ]
        data["assignments"] = [
            {"id": a.id, "order_id": a.order_id, "user": a.user, "expiry": a.expiry}
            for a in assignments.order_by(Assignment.expiry.desc()).limit(200)
        ]
    if actor.role in ("admin", "reviewer", "auditor"):
        data["users"] = [
            {
                "id": u.id,
                "name": u.name,
                "role": u.role,
                "active": u.active,
                "pending": not u.password and not u.external_id,
            }
            for u in db.query(User).order_by(User.name).limit(200)
        ]
        data["audit"] = [
            {"kind": e.kind, "created": e.created, "actor": e.actor, "ref": e.ref}
            for e in db.query(Event).order_by(Event.id.desc()).limit(40)
        ]
    if actor.role == "admin":
        data["policies"] = [
            policy_view(p)
            for p in db.query(Policy).order_by(Policy.version.desc()).limit(15)
        ]
    if before:
        jobs = jobs.filter(Job.created <= before)
    data["pending"] = [
        summary(job)
        for job in jobs.filter(
            Job.stage.in_(("WAITING", "READY")), Job.created > now() - 300
        )
        .order_by(Job.created)
        .limit(80)
    ]
    data["counts"] = dict(
        jobs.with_entities(Job.stage, func.count())
        .filter(Job.created >= now() - 86400)
        .group_by(Job.stage)
        .all()
    )
    if stage:
        jobs = jobs.filter(Job.stage == stage)
    if decision:
        jobs = jobs.filter(Job.decision == decision)
    if identifier:
        jobs = jobs.filter(Job.id.startswith(identifier))
    data["jobs"] = [
        summary(job)
        for job in jobs.order_by(Job.created.desc(), Job.id.desc())
        .offset(offset)
        .limit(30)
    ]
    return data
