"""Single admission and delivery path for interactive, model and delegated requests."""

import hashlib
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import Field

from app.services.decisions import decide

from .auth import Body, human, identify, session
from .behavior import baseline, control, measure
from .planner import models
from .proposals import APPROVAL_TTL
from .quarantine import restore_pending
from .source import SourceError
from .store import Assignment, Event, Grant, Job, Policy, User, Worker, audit, lock, now
from .tools import NAME, ORDER_STATUS

router = APIRouter(prefix="/v1")


class Query(Body):
    assignment: str = Field(pattern="^[a-f0-9]{32}$")
    agent: str = Field(pattern="^[a-f0-9]{32}$")
    tool: str = Field(default=ORDER_STATUS, pattern=NAME)
    arguments: dict = Field(default_factory=dict)
    profile: str = Field(default="default", pattern="^[a-z][a-z0-9_-]{0,31}$")
    task: str | None = Field(default=None, min_length=3, max_length=250)


class Review(Body):
    approve: bool
    reason: Literal["VERIFIED", "NOT_REQUIRED", "SCOPE_ERROR", "UNCONFIRMED"]
    version: int = Field(gt=0)
    proposal_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")


class Label(Body):
    label: Literal["EXPECTED", "REVIEW", "CONFIRMED", "TECHNICAL", "UNSURE"]


def tool_name(job):
    return (job.risk or {}).get("tool", ORDER_STATUS)


def resolve(request, config, name, assignment):
    if not assignment:
        return None
    registry = request.app.state.registry
    if name == ORDER_STATUS and isinstance(assignment, Assignment):
        return registry.bind(name, config.store, str(assignment.order_id))
    if not isinstance(assignment, Grant) or assignment.tool != name:
        return None
    action = registry.bind(name, config.store, assignment.resource, assignment.review)
    if action and action.target == assignment.target:
        return action
    return None


def summary(job):
    return {
        "id": job.id,
        "tool": tool_name(job),
        "assignment": job.assignment,
        "agent": job.agent,
        "user": job.user,
        "created": job.created,
        "updated": job.updated,
        "policy": job.policy,
        "decision": job.decision,
        "code": job.code,
        "stage": job.stage,
        "review": job.review,
        "expires": job.created + APPROVAL_TTL if job.review else None,
        "latency": job.latency,
        "label": job.label,
    }


def within_scope(actor, name, assignment):
    if not actor.agent:
        return True
    if not actor.grant_id:
        return name == ORDER_STATUS
    return name != ORDER_STATUS and assignment == actor.grant_id


def can_view(actor, job):
    return job and (
        (
            actor.user == job.user
            and (not actor.agent or actor.agent == job.agent)
            and within_scope(actor, tool_name(job), job.assignment)
        )
        or actor.role in ("admin", "reviewer", "auditor")
    )


def authorized(db, source, config, actor, agent, assignment, generation):
    return bool(
        actor.role == "support"
        and not config.paused
        and config.store == source.store
        and agent
        and agent.active
        and agent.owner == actor.user
        and agent.generation == generation
        and agent.expiry > now()
        and (not actor.agent or actor.agent == agent.id)
        and assignment
        and assignment.active
        and assignment.user == actor.user
        and (not isinstance(assignment, Grant) or assignment.agent == agent.id)
        and assignment.store == config.store
        and assignment.expiry > now()
        and (not isinstance(assignment, Grant) or not restore_pending(db, assignment))
    )


def finalize(db, job, stage, code, duration=None):
    job.stage, job.code, job.updated = stage, code, now()
    if stage == "CANCELLED" and job.review == "PENDING":
        job.review = "CANCELLED"
    job.finished = now()
    job.latency = duration
    audit(db, job.user, stage, job.id, code=code)
    db.commit()


def finish_error(db, job_id, code, response, status=503, elapsed=None):
    lock(db)
    job = db.get(Job, job_id)
    if job.stage in ("PLANNING", "RUNNING"):
        finalize(db, job, "FAILED", code, elapsed)
    response.status_code = status
    return summary(job)


def recheck(db, request, job_id, expected, *, exclusive=False):
    config = lock(db, shared=not exclusive)
    job = db.get(Job, job_id, populate_existing=True, with_for_update=True)
    if not job or job.stage != expected:
        raise HTTPException(409, "İşlem artık bu durumda değil.")
    try:
        actor = identify(db, request)
    except HTTPException:
        finalize(db, job, "CANCELLED", "ACCESS_CHANGED")
        raise
    if actor.user != job.user or not can_view(actor, job):
        raise HTTPException(404, "İşlem bulunamadı.")
    assignment = db.get(
        Assignment if tool_name(job) == ORDER_STATUS else Grant, job.assignment
    )
    agent = db.get(Worker, job.agent)
    if (
        job.policy != config.policy
        or now() >= job.created + APPROVAL_TTL
        or not authorized(
            db,
            request.app.state.source,
            config,
            actor,
            agent,
            assignment,
            job.generation,
        )
    ):
        finalize(db, job, "CANCELLED", "ACCESS_CHANGED")
        raise HTTPException(
            409, "Yetki, süre veya kural değişti. Yeni istek oluşturun."
        )
    action = resolve(request, config, tool_name(job), assignment)
    if not action or action.target != job.target:
        finalize(db, job, "CANCELLED", "ACCESS_CHANGED")
        raise HTTPException(409, "İşlem kapsamı değişti.")
    return job, action


def deliver(db, request, response, job_id, expected):
    job, action = recheck(db, request, job_id, expected)
    if expected == "READY":
        db.get(User, job.user, populate_existing=True, with_for_update=True)
        features = measure(
            db, job.user, job.agent, job.target, job.session, now(), exclude=job.id
        )
        if control(features, db.get(Policy, job.policy)).action == "BLOCK":
            finalize(db, job, "CANCELLED", "QUOTA_CHANGED")
            raise HTTPException(409, "Güncel kota işleme izin vermiyor.")
    if action.tool.prepare:
        proposal = request.app.state.proposals.get(job)
        if not proposal or job.review != "APPROVED":
            finalize(db, job, "CANCELLED", "PROPOSAL_LOST")
            raise HTTPException(409, "Talep artık geçerli değil.")
        proposal.reserve(db, job)
    job.stage = "RUNNING"
    audit(db, job.user, "SOURCE_STARTED", job_id)
    db.commit()
    if action.tool.prepare:
        return execute_write(db, request, response, job_id)
    return fetch_result(db, request, response, job_id, action)


def execute_write(db, request, response, job_id):
    # The RUNNING claim above is durable. Serialize the local write with other
    # writes, revocation and policy changes, including the last access check.
    job, action = recheck(db, request, job_id, "RUNNING", exclusive=True)
    proposal = request.app.state.proposals.get(job, consume=True)
    if not proposal or job.review != "APPROVED" or not action.tool.prepare:
        finalize(db, job, "CANCELLED", "PROPOSAL_LOST")
        raise HTTPException(409, "Taslak artık geçerli değil. Yeni talep oluşturun.")
    started = time.perf_counter()
    try:
        with proposal.stage(db, job):
            result = action.execute(proposal)
    except SourceError as error:
        proposal.finish(db, job, False)
        finalize(db, job, "FAILED", str(error))
        response.status_code = (
            409 if str(error) in ("FILE_EXISTS", "FILE_CHANGED") else 503
        )
        return summary(job)
    except Exception:
        finalize(db, job, "UNKNOWN", "WRITE_UNKNOWN")
        response.status_code = 503
        return summary(job)
    try:
        proposal.finish(db, job, True)
    except SourceError:
        # Publication may have happened. Leave the durable reservation for startup.
        finalize(db, job, "UNKNOWN", "WRITE_UNKNOWN")
        response.status_code = 503
        return summary(job)
    finalize(
        db, job, "SUCCESS", job.code, round((time.perf_counter() - started) * 1000, 2)
    )
    return {**summary(job), "result": result}


def fetch_result(db, request, response, job_id, action):
    t = time.perf_counter()
    try:
        result = action.execute()
    except SourceError as error:
        return finish_error(
            db, job_id, str(error), response, elapsed=(time.perf_counter() - t) * 1000
        )
    except Exception:
        return finish_error(db, job_id, "SOURCE_ERROR", response)
    elapsed = round((time.perf_counter() - t) * 1000, 2)
    job, _ = recheck(db, request, job_id, "RUNNING")
    finalize(db, job, "SUCCESS", job.code, elapsed)
    return {**summary(job), "result": result}


@router.post("/requests")
def submit(
    data: Query,
    request: Request,
    response: Response,
    idempotency_key: str = Header(pattern="^[A-Za-z0-9_-]{16,64}$"),
    db=Depends(session),
):
    if data.profile != "default" and (not data.task or data.profile not in models()):
        raise HTTPException(422, "Geçerli bir model ve Türkçe görev seçin.")
    started = time.perf_counter()
    source = request.app.state.source
    config = lock(db, shared=True)
    actor = identify(db, request, reserve=True)
    binding = Assignment if data.tool == ORDER_STATUS else Grant
    agent, assignment, policy, previous = db.query(
        Worker, binding, Policy, Job
    ).select_from(Worker).outerjoin(binding, binding.id == data.assignment).join(
        Policy, Policy.version == config.policy
    ).outerjoin(
        Job, (Job.user == actor.user) & (Job.request_key == idempotency_key)
    ).filter(Worker.id == data.agent).first() or (None, None, None, None)
    if (
        not agent
        or actor.role != "support"
        or agent.owner != actor.user
        or (actor.agent and actor.agent != data.agent)
    ):
        raise HTTPException(403, "Ajan kullanılamıyor.")
    excluded = {"profile"} if data.profile == "default" else set()
    if not data.arguments:
        excluded.add("arguments")
    signature = hashlib.sha256(
        data.model_dump_json(exclude=excluded).encode()
    ).hexdigest()
    if previous:
        if not can_view(actor, previous) or signature != previous.signature:
            raise HTTPException(409, "Bu istek numarası farklı bir işte kullanıldı.")
        response.status_code = {
            "BLOCKED": 429 if previous.code == "RATE_LIMIT" else 403,
            "WAITING": 202,
            "RUNNING": 202,
            "PLANNING": 202,
            "CANCELLED": 409,
            "FAILED": 503,
        }.get(previous.stage, 200)
        return {**summary(previous), "replayed": True}

    allowed = authorized(db, source, config, actor, agent, assignment, agent.generation)
    allowed = allowed and within_scope(actor, data.tool, data.assignment)
    if data.tool != ORDER_STATUS and data.task:
        allowed = False
    action = resolve(request, config, data.tool, assignment) if allowed else None
    if action and data.arguments and not action.tool.prepare:
        action = None
    allowed = action is not None
    target = action.target if allowed else ""
    t = now()
    features = measure(db, actor.user, agent.id, target, actor.session, t)
    floor = control(features, policy)
    if action:
        floor = action.floor(floor)
    risk = decide(allowed, floor, lambda: baseline(features))
    proposal = None
    if action and action.tool.prepare and risk["intervention"] != "BLOCK":
        if risk["intervention"] != "APPROVAL":
            raise HTTPException(403, "Yazma için onay gerekli.")
        try:
            proposal = action.tool.prepare(action.resource, data.arguments)
        except SourceError as error:
            risk.update(
                intervention="BLOCK",
                reason_code=str(error),
                explanation="Dosya isteği doğrulanamadı.",
            )
        else:
            risk.update(write=True, bytes=len(proposal.payload))
    risk["tool"] = data.tool
    if allowed and data.tool != ORDER_STATUS:
        risk["resource"] = action.resource
        risk["minimum"] = "APPROVAL" if action.review else action.tool.minimum.action
    risk["profile"] = data.profile if data.task else None
    risk["channel"] = "external" if actor.agent else ("model" if data.task else "form")
    risk["limits"] = {
        "monitor": policy.monitor_at,
        "review": policy.review_at,
        "orders": policy.max_orders,
        "calls": policy.max_calls,
    }
    decision = risk["intervention"]
    job = Job(
        id=secrets.token_hex(16),
        user=actor.user,
        agent=agent.id,
        generation=agent.generation,
        session=actor.session,
        assignment=data.assignment,
        target=target,
        request_key=idempotency_key,
        signature=signature,
        created=t,
        policy=config.policy,
        decision=decision,
        code=risk["reason_code"],
        features=features,
        risk=risk,
        stage="BLOCKED" if decision == "BLOCK" else "PLANNING",
    )
    db.add(job)
    audit(
        db,
        actor.user,
        "DECIDED",
        job.id,
        policy=config.policy,
        decision=decision,
        code=job.code,
    )
    if decision in ("BLOCK", "MONITOR") or features["unusual_volume"]:
        reason = "UNUSUAL_VOLUME" if decision == "ALLOW" else job.code
        audit(db, actor.user, "RISK_ALERT", job.id, code=reason)
    direct = not data.task and decision in ("ALLOW", "MONITOR")
    if proposal:
        if not request.app.state.proposals.add(job, proposal):
            raise HTTPException(
                503, "Taslak kapasitesi dolu. Bekleyen istekleri kontrol edin."
            )
        job.review, job.stage = "PENDING", "WAITING"
        audit(db, actor.user, "REVIEW_REQUESTED", job.id)
    if direct:
        job.stage = "RUNNING"
        audit(db, job.user, "SOURCE_STARTED", job.id)
    db.commit()
    response.headers["Server-Timing"] = (
        f"decision;dur={(time.perf_counter() - started) * 1000:.2f}"
    )
    if direct:
        return fetch_result(db, request, response, job.id, action)
    if proposal:
        response.status_code = 202
        return summary(job)
    if decision == "BLOCK":
        response.status_code = 429 if job.code == "RATE_LIMIT" else 403
        return summary(job)
    if data.task:
        try:
            proposal = (
                request.app.state.planner(data.task)
                if data.profile == "default"
                else request.app.state.planner(data.task, data.profile)
            )
        except Exception:
            return finish_error(db, job.id, "MODEL_UNAVAILABLE", response)
        if proposal != data.tool:
            return finish_error(
                db,
                job.id,
                "CLARIFY" if proposal == "clarify" else "UNSUPPORTED",
                response,
                status=422,
            )
    if decision == "APPROVAL":
        job, _ = recheck(db, request, job.id, "PLANNING")
        job.review, job.stage = "PENDING", "WAITING"
        audit(db, actor.user, "REVIEW_REQUESTED", job.id)
        db.commit()
        response.status_code = 202
        return summary(job)
    return deliver(db, request, response, job.id, "PLANNING")


@router.get("/requests/{job_id}")
def get_job(job_id: str, request: Request, db=Depends(session)):
    actor = identify(db, request)
    job = db.get(Job, job_id)
    if not can_view(actor, job):
        raise HTTPException(404, "İşlem bulunamadı.")
    events = db.query(Event).filter_by(ref=job.id).order_by(Event.id).all()
    privileged = actor.role in ("reviewer", "auditor", "admin")
    result = {
        **summary(job),
        "timeline": [
            {
                "kind": e.kind,
                "time": e.created,
                **({"detail": e.detail, "actor": e.actor} if privileged else {}),
            }
            for e in events
        ],
    }
    if privileged:
        result.update(features=job.features, risk=job.risk, reviewer=job.reviewer)
    if (
        actor.role == "reviewer"
        and job.stage == "WAITING"
        and job.user != actor.user
        and job.reviewer in (None, actor.user)
        and (job.risk or {}).get("write")
    ):
        grant = db.get(Grant, job.assignment)
        proposal = request.app.state.proposals.get(job)
        if proposal and grant and grant.active and grant.expiry > now():
            result["proposal"] = proposal.preview()
    return result


@router.post("/requests/{job_id}/execute")
def execute_approved(
    job_id: str,
    request: Request,
    response: Response,
    data: Body | None = None,
    db=Depends(session),
):
    actor = identify(db, request)
    job = db.get(Job, job_id)
    if not can_view(actor, job) or job.user != actor.user:
        raise HTTPException(404, "İşlem bulunamadı.")
    if job.review != "APPROVED":
        raise HTTPException(409, "Geçerli onay gerekli.")
    return deliver(db, request, response, job.id, "READY")


class AssignmentReview(Body):
    reviewer: str = Field(pattern="^[a-f0-9]{32}$")


@router.post("/reviews/{job_id}/assign")
def assign_review(
    job_id: str, data: AssignmentReview, actor=Depends(human), db=Depends(session)
):
    if actor.role != "admin" and not (
        actor.role == "reviewer" and data.reviewer == actor.user
    ):
        raise HTTPException(403, "Sorumlu atama izni gerekli.")
    config = lock(db)
    job = db.get(Job, job_id)
    reviewer = db.get(User, data.reviewer)
    if (
        not reviewer
        or reviewer.role != "reviewer"
        or not reviewer.active
        or not (reviewer.password or reviewer.external_id)
    ):
        raise HTTPException(422, "Etkin bir onay sorumlusu seçin.")
    if (
        not job
        or job.stage != "WAITING"
        or job.user == reviewer.id
        or job.policy != config.policy
        or job.created + APPROVAL_TTL <= now()
        or (job.reviewer and actor.role != "admin")
    ):
        raise HTTPException(409, "İşlem artık atamaya uygun değil.")
    job.reviewer = reviewer.id
    job.updated = now()
    audit(db, actor.user, "REVIEW_ASSIGNED", job.id, reviewer=reviewer.id)
    db.commit()
    return {"reviewer": reviewer.id}


@router.post("/reviews/{job_id}/decision")
def review(
    job_id: str,
    data: Review,
    request: Request,
    actor=Depends(human),
    db=Depends(session),
):
    if actor.role != "reviewer":
        raise HTTPException(403, "İnceleme yetkisi gerekli.")
    config = lock(db)
    job = db.get(Job, job_id)
    if (
        not job
        or job.user == actor.user
        or job.stage != "WAITING"
        or job.review != "PENDING"
    ):
        raise HTTPException(409, "İstek onay beklemiyor.")
    if (
        data.version != job.policy
        or job.policy != config.policy
        or config.paused
        or now() >= job.created + APPROVAL_TTL
    ):
        finalize(db, job, "CANCELLED", "ACCESS_CHANGED")
        raise HTTPException(409, "İstek artık geçerli değil.")
    if job.reviewer and job.reviewer != actor.user:
        raise HTTPException(403, "Bu talep başka bir onay sorumlusuna atandı.")
    if data.approve != (data.reason == "VERIFIED"):
        raise HTTPException(422, "Karar gerekçesini kontrol edin.")
    if (job.risk or {}).get("write"):
        proposal = request.app.state.proposals.get(job)
        grant = db.get(Grant, job.assignment)
        if data.approve:
            if not proposal or not grant or not grant.active or grant.expiry <= now():
                finalize(db, job, "CANCELLED", "PROPOSAL_LOST")
                raise HTTPException(409, "Taslak veya yetki artık geçerli değil.")
            if data.proposal_id != proposal.id:
                raise HTTPException(409, "Onaydan önce yazılacak içeriği inceleyin.")
            action = resolve(request, config, tool_name(job), grant)
            if not action or action.target != job.target or not action.tool.prepare:
                finalize(db, job, "CANCELLED", "ACCESS_CHANGED")
                raise HTTPException(409, "İşlem kapsamı değişti.")
            if action.tool.verify:
                try:
                    action.tool.verify(action.resource, proposal)
                except SourceError as error:
                    request.app.state.proposals.discard(job.id)
                    finalize(db, job, "CANCELLED", str(error))
                    raise HTTPException(
                        409, "Dosya değişti. Yeni bir istek oluşturun."
                    ) from None
        else:
            request.app.state.proposals.discard(job.id)
    job.review = "APPROVED" if data.approve else "REJECTED"
    job.stage = "READY" if data.approve else "REJECTED"
    job.reviewer, job.reviewed_at, job.updated = actor.user, now(), now()
    audit(db, actor.user, job.review, job.id, reason=data.reason)
    db.commit()
    return summary(job)


@router.post("/requests/{job_id}/label")
def label_job(job_id: str, data: Label, actor=Depends(human), db=Depends(session)):
    if actor.role not in ("reviewer", "auditor"):
        raise HTTPException(403, "İnceleme yetkisi gerekli.")
    lock(db)
    job = db.get(Job, job_id)
    if not job or job.user == actor.user or job.reviewer == actor.user:
        raise HTTPException(403, "Bağımsız değerlendirme gerekli.")
    if job.stage in ("WAITING", "READY", "RUNNING", "PLANNING"):
        raise HTTPException(409, "Etiketlemek için işlemin sonuçlanmasını bekleyin.")
    job.label = data.label
    audit(db, actor.user, "LABEL", job.id, label=data.label)
    db.commit()
    return summary(job)
