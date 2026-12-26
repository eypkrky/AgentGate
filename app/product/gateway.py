"""Single admission and delivery path for interactive, model, proxy and delegated requests."""

import hashlib
import json
import secrets
import time
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import Field

from .auth import Body, human, identify, session
from .behavior import control, measure
from .budgets import budget_exceeded, check_budget, micro_to_usd, record_usage
from .decisions import escalate
from .firewall import inspect_request
from .ml_ops import invalidate_review_model, live_scorer
from .inspector import (
    get_taint,
    inspect_payload,
    record_taint,
    redact_payload,
    scan_payload_injection,
    taint_control,
)
from .planner import models
from .proposals import APPROVAL_TTL, JsonProposal
from .quarantine import restore_pending
from .source import SourceError
from .store import Assignment, Event, Grant, Job, Policy, User, Worker, audit, lock, now
from .tools import NAME, ORDER_STATUS

router = APIRouter(prefix="/v1")


class UsageInput(Body):
    tokens: int | None = Field(default=None, ge=0, le=10_000_000)
    cost_usd: float | None = Field(default=None, ge=0.0, le=10_000.0)


class Query(Body):
    assignment: str = Field(pattern="^[a-f0-9]{32}$")
    agent: str = Field(pattern="^[a-f0-9]{32}$")
    tool: str = Field(default=ORDER_STATUS, pattern=NAME)
    arguments: dict = Field(default_factory=dict)
    profile: str = Field(default="default", pattern="^[a-z][a-z0-9_-]{0,31}$")
    task: str | None = Field(default=None, min_length=3, max_length=250)
    usage: UsageInput | None = None


class Review(Body):
    approve: bool
    reason: Literal["VERIFIED", "NOT_REQUIRED", "SCOPE_ERROR", "UNCONFIRMED"]
    version: int = Field(gt=0)
    proposal_id: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")


class Label(Body):
    label: Literal["EXPECTED", "REVIEW", "CONFIRMED", "TECHNICAL", "UNSURE"]


def _hash_payload(raw_json: str) -> str:
    return hashlib.sha256(raw_json.encode()).hexdigest()


def _signature_exclusions(data: Query) -> set[str]:
    excluded = {"profile"} if data.profile == "default" else set()
    if not data.arguments:
        excluded.add("arguments")
    if data.usage is None:
        excluded.add("usage")
    return excluded


def _canonical_signature(data: Query) -> str:
    # New signatures ignore object key order but preserve list order and values.
    payload = data.model_dump(exclude=_signature_exclusions(data))
    return "v3:" + _hash_payload(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    )


class _LegacyUsageQuery(Query):
    """Reproduce pre-optional usage fields with the original JSON serializer."""

    usage: dict


def _matches_request(previous: Job, data: Query, signature: str) -> bool:
    saved = previous.signature
    if saved.startswith("v3:"):
        return saved == signature
    # Older hashes contain the original argument order, which cannot be recovered.
    excluded = _signature_exclusions(data)
    exact = _hash_payload(data.model_dump_json(exclude=excluded))
    if saved.startswith("v2:"):
        return saved == "v2:" + exact
    if saved == exact:
        return True
    if data.usage is None:
        # 6881127 and 6f52686 stored an explicit null. Never drop supplied usage.
        return saved == _hash_payload(
            data.model_dump_json(exclude=excluded - {"usage"})
        )

    # Older schemas normalized missing components to zero. The source field
    # distinguishes 6f52686. For 6881127 require evidence of its old budget
    # format before filling defaults: an untagged all-zero hash by itself could
    # also be a newer request that explicitly reported zero. Fail closed there.
    usage = {
        "tokens": data.usage.tokens if data.usage.tokens is not None else 0,
        "cost_usd": data.usage.cost_usd if data.usage.cost_usd is not None else 0.0,
    }
    variants = [{**usage, "source": "reported"}]
    budget = (previous.risk or {}).get("budget") or {}
    complete = data.usage.tokens is not None and data.usage.cost_usd is not None
    if complete or set(budget) == {"tokens", "cost_usd"}:
        variants.append(usage)
    base = data.model_dump(exclude=excluded)
    for variant in variants:
        payload = {**base, "usage": variant}
        # Pydantic used 1e-6 where the Python JSON encoder uses 1e-06.
        legacy = _LegacyUsageQuery(**payload)
        if saved == _hash_payload(legacy.model_dump_json(exclude=excluded)):
            return True
        for ascii_only in (False, True):
            raw = json.dumps(payload, ensure_ascii=ascii_only, separators=(",", ":"))
            if saved == _hash_payload(raw):
                return True
    return False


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
    if actor.grant_id == "*":
        return name != ORDER_STATUS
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
        stage = "UNKNOWN" if code == "WRITE_UNKNOWN" else "FAILED"
        finalize(db, job, stage, code, elapsed)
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
    taint = get_taint(db, job.session)
    t_ctrl = taint_control(taint, action.tool.classification)
    if t_ctrl and t_ctrl.action == "BLOCK":
        audit(
            db,
            job.user,
            "FIREWALL_BLOCK",
            job.id,
            code=t_ctrl.code,
            tool=action.tool.name,
        )
        finalize(db, job, "CANCELLED", t_ctrl.code)
        raise HTTPException(403, t_ctrl.explanation)
    return job, action


def _recheck_budget(db, request, job, reserved_proposal=None):
    if budget_exceeded(db, job.agent):
        if reserved_proposal is not None:
            reserved_proposal.finish(db, job, False)
        else:
            request.app.state.proposals.discard(job.id)
        finalize(db, job, "CANCELLED", "BUDGET_LIMIT")
        raise HTTPException(409, "Güncel ajan bütçesi işleme izin vermiyor.")


def deliver(db, request, response, job_id, expected, arguments=None):
    job, action = recheck(db, request, job_id, expected)
    _recheck_budget(db, request, job)
    if expected == "READY":
        db.get(User, job.user, populate_existing=True, with_for_update=True)
        features = measure(
            db, job.user, job.agent, job.target, job.session, now(), exclude=job.id
        )
        if control(features, db.get(Policy, job.policy)).action == "BLOCK":
            finalize(db, job, "CANCELLED", "QUOTA_CHANGED")
            raise HTTPException(409, "Güncel kota işleme izin vermiyor.")
    if action.tool.prepare or (job.risk or {}).get("write"):
        proposal = request.app.state.proposals.get(job)
        if not proposal or job.review != "APPROVED":
            finalize(db, job, "CANCELLED", "PROPOSAL_LOST")
            raise HTTPException(409, "Talep artık geçerli değil.")
        proposal.reserve(db, job)
    job.stage = "RUNNING"
    audit(db, job.user, "SOURCE_STARTED", job_id)
    db.commit()
    if action.tool.prepare or (job.risk or {}).get("write"):
        return execute_write(db, request, response, job_id)
    return fetch_result(db, request, response, job_id, action, arguments=arguments)


def _inspect_egress(db, job, action, result, elapsed, response):
    """Apply DLP and prompt-injection/taint controls to tool outputs."""
    dlp_mode = (job.risk or {}).get("dlp_mode", "REDACT")
    redacted_findings: dict[str, int] = {}
    if dlp_mode != "OFF":
        if dlp_mode == "BLOCK":
            findings = inspect_payload(result)
            if findings:
                audit(
                    db,
                    job.user,
                    "DLP_ALERT",
                    job.id,
                    code="DLP_OUTPUT_BLOCKED",
                    direction="egress",
                    findings=findings,
                )
                finalize(db, job, "BLOCKED", "DLP_OUTPUT_BLOCKED", elapsed)
                response.status_code = 403
                return None, {}, True
        elif dlp_mode == "REDACT":
            result, redacted_findings = redact_payload(result)
            if redacted_findings:
                audit(
                    db,
                    job.user,
                    "DLP_ALERT",
                    job.id,
                    code="DLP_REDACTED",
                    direction="egress",
                    mode="REDACT",
                    findings=redacted_findings,
                )
        elif dlp_mode == "MONITOR":
            findings = inspect_payload(result)
            if findings:
                audit(
                    db,
                    job.user,
                    "DLP_ALERT",
                    job.id,
                    code="DLP_MONITORED",
                    direction="egress",
                    mode="MONITOR",
                    findings=findings,
                )
    if action.tool.classification == "read_untrusted":
        signals = scan_payload_injection(result)
        record_taint(
            db,
            session_id=job.session,
            user_id=job.user,
            agent_id=job.agent,
            tool_name=action.tool.name,
            resource=action.resource,
            signals=signals,
            job_id=job.id,
        )
    return result, redacted_findings, False


def execute_write(db, request, response, job_id):
    # The RUNNING claim above is durable. Serialize the local write with other
    # writes, revocation and policy changes, including the last access check.
    job, action = recheck(db, request, job_id, "RUNNING", exclusive=True)
    proposal = request.app.state.proposals.get(job, consume=True)
    if (
        not proposal
        or job.review != "APPROVED"
        or (not action.tool.prepare and action.tool.accepts_args is None)
    ):
        finalize(db, job, "CANCELLED", "PROPOSAL_LOST")
        raise HTTPException(409, "Taslak artık geçerli değil. Yeni talep oluşturun.")
    # A budget change can commit between the RUNNING claim and this write lock.
    _recheck_budget(db, request, job, reserved_proposal=proposal)
    started = time.perf_counter()
    try:
        with proposal.stage(db, job):
            result = action.execute(proposal)
    except SourceError as error:
        if str(error) == "WRITE_UNKNOWN":
            # The upstream may already have applied this operation.
            finalize(db, job, "UNKNOWN", "WRITE_UNKNOWN")
            response.status_code = 503
            return summary(job)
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
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    redacted_findings: dict[str, int] = {}
    if action.tool.classification in (
        "read_untrusted",
        "egress",
    ) or action.tool.name.startswith("mcp_"):
        result, redacted_findings, blocked = _inspect_egress(
            db, job, action, result, elapsed, response
        )
        if blocked:
            return summary(job)
    finalize(db, job, "SUCCESS", job.code, elapsed)
    payload = {**summary(job), "result": result}
    if redacted_findings:
        payload["dlp_redacted"] = redacted_findings
    return payload


def fetch_result(db, request, response, job_id, action, arguments=None):
    t = time.perf_counter()
    try:
        result = action.execute(arguments=arguments)
    except SourceError as error:
        return finish_error(
            db, job_id, str(error), response, elapsed=(time.perf_counter() - t) * 1000
        )
    except Exception:
        return finish_error(db, job_id, "SOURCE_ERROR", response)
    elapsed = round((time.perf_counter() - t) * 1000, 2)
    job, _ = recheck(db, request, job_id, "RUNNING")
    result, redacted_findings, blocked = _inspect_egress(
        db, job, action, result, elapsed, response
    )
    if blocked:
        return summary(job)
    finalize(db, job, "SUCCESS", job.code, elapsed)
    payload = {**summary(job), "result": result}
    if redacted_findings:
        payload["dlp_redacted"] = redacted_findings
    return payload


@router.get("/agent/grants")
def agent_grants(request: Request, db=Depends(session)):
    actor = identify(db, request)
    if not actor.agent:
        raise HTTPException(403, "Ajan oturumu gerekli.")
    config = lock(db, shared=True)
    if config.paused:
        return {"grants": []}
    query = db.query(Grant).filter(
        Grant.user == actor.user,
        Grant.agent == actor.agent,
        Grant.store == config.store,
        Grant.active.is_(True),
        Grant.expiry > now(),
    )
    if actor.grant_id == "*":
        pass
    elif actor.grant_id:
        query = query.filter(Grant.id == actor.grant_id)
    else:
        return {"grants": []}
    registry = request.app.state.registry
    items = []
    for grant in query.order_by(Grant.expiry.desc()).limit(200):
        tool = registry.tools.get(grant.tool)
        if not tool:
            continue
        items.append(
            {
                "id": grant.id,
                "tool": grant.tool,
                "resource": grant.resource,
                "minimum": "APPROVAL" if grant.review else tool.minimum.action,
                "expiry": grant.expiry,
                "write": tool.prepare is not None,
            }
        )
    return {"grants": items}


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
    signature = _canonical_signature(data)
    if previous:
        if not can_view(actor, previous) or not _matches_request(
            previous, data, signature
        ):
            raise HTTPException(409, "Bu istek numarası farklı bir işte kullanıldı.")
        response.status_code = {
            "BLOCKED": 429 if previous.code == "RATE_LIMIT" else 403,
            "WAITING": 202,
            "RUNNING": 202,
            "PLANNING": 202,
            "CANCELLED": 409,
            "FAILED": 503,
            "UNKNOWN": 503,
        }.get(previous.stage, 200)
        return {**summary(previous), "replayed": True}

    allowed = authorized(db, source, config, actor, agent, assignment, agent.generation)
    allowed = allowed and within_scope(actor, data.tool, data.assignment)
    if data.tool != ORDER_STATUS and data.task:
        allowed = False
    action = resolve(request, config, data.tool, assignment) if allowed else None
    if (
        action
        and data.arguments
        and not action.tool.prepare
        and action.tool.accepts_args is None
    ):
        action = None
    allowed = action is not None
    target = action.target if allowed else ""
    resource_label = action.resource if allowed else ""
    validated_args = None
    arg_error = None
    if allowed and action.tool.accepts_args is not None:
        try:
            validated_args = action.tool.accepts_args(data.arguments)
        except SourceError as error:
            arg_error = str(error)

    t = now()
    features = measure(db, actor.user, agent.id, target, actor.session, t)
    taint = get_taint(db, actor.session)
    volume_ctrl = control(features, policy)
    payload_size = len(
        json.dumps(
            {"arguments": data.arguments, "task": data.task},
            ensure_ascii=False,
        ).encode("utf-8")
    )
    budget_ctrl, eff_tokens, eff_micro, token_source, cost_source = check_budget(
        db,
        agent.id,
        usage=data.usage,
        payload_bytes=payload_size,
    )
    if budget_ctrl is not None:
        volume_ctrl = escalate(volume_ctrl, budget_ctrl)
    report = inspect_request(
        db,
        action=action,
        tool=data.tool,
        resource=resource_label,
        agent_id=agent.id,
        taint=taint,
        arguments=data.arguments,
        task=data.task,
        volume=volume_ctrl,
        scorer=lambda: live_scorer(request.app, db, features),
    )
    fw, risk = report.rule, report.risk
    ingress_findings, dlp_blocked, url_violations = (
        report.findings,
        report.dlp_blocked,
        report.urls,
    )
    if arg_error and risk["intervention"] != "BLOCK":
        risk.update(
            intervention="BLOCK",
            reason_code=arg_error,
            explanation="Araç parametreleri doğrulanamadı.",
        )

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
    elif (
        action
        and action.tool.prepare is None
        and action.tool.accepts_args is not None
        and risk["intervention"] == "APPROVAL"
    ):
        proposal = JsonProposal("", arguments=validated_args or {})
        risk.update(write=True, bytes=len(proposal.payload))
    risk["tool"] = data.tool
    risk["dlp_mode"] = fw.dlp_mode
    if url_violations:
        risk["url_violations"] = url_violations
    if fw.rule_id or fw.guardrail:
        risk["firewall"] = fw.summary()
    if (
        taint is not None
        and action
        and action.tool.classification in ("write", "exec", "egress")
    ):
        risk["taint"] = {
            "severity": taint.severity,
            "source_tool": taint.source_tool,
            "signals": list(taint.signals or []),
        }
    if ingress_findings:
        risk["dlp_ingress"] = ingress_findings
    if allowed and data.tool != ORDER_STATUS:
        risk["resource"] = action.resource
        risk["minimum"] = "APPROVAL" if action.review else action.tool.minimum.action
    risk["profile"] = data.profile if data.task else None
    risk["channel"] = "external" if actor.agent else ("model" if data.task else "form")
    if eff_tokens > 0 or eff_micro > 0 or cost_source == "unknown":
        risk["budget"] = {
            "tokens": eff_tokens,
            "token_source": token_source,
            "cost_usd": micro_to_usd(eff_micro) or 0.0,
            "cost_micro_usd": eff_micro,
            "cost_source": cost_source,
        }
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
    if decision != "BLOCK":
        record_usage(
            db, agent.id, job.id, eff_tokens, eff_micro, token_source, cost_source
        )
    audit(
        db,
        actor.user,
        "DECIDED",
        job.id,
        policy=config.policy,
        decision=decision,
        code=job.code,
    )
    if ingress_findings and fw.dlp_mode != "OFF":
        audit(
            db,
            actor.user,
            "DLP_ALERT",
            job.id,
            code="DLP_BLOCKED" if dlp_blocked else "DLP_REVIEW",
            direction="ingress",
            findings=ingress_findings,
        )
    if decision == "BLOCK" and job.code in (
        "FIREWALL_SENSITIVE_PATH",
        "FIREWALL_RULE",
        "TAINT_INJECTION_BLOCK",
        "SSRF_BLOCKED",
    ):
        audit(db, actor.user, "FIREWALL_BLOCK", job.id, code=job.code, tool=data.tool)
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
        return fetch_result(
            db, request, response, job.id, action, arguments=validated_args
        )
    if proposal:
        response.status_code = 202
        return summary(job)
    if decision == "BLOCK":
        response.status_code = 429 if job.code == "RATE_LIMIT" else 403
        return summary(job)
    if data.task:
        try:
            proposal_tool = (
                request.app.state.planner(data.task)
                if data.profile == "default"
                else request.app.state.planner(data.task, data.profile)
            )
        except Exception:
            return finish_error(db, job.id, "MODEL_UNAVAILABLE", response)
        if proposal_tool != data.tool:
            return finish_error(
                db,
                job.id,
                "CLARIFY" if proposal_tool == "clarify" else "UNSUPPORTED",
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
    return deliver(db, request, response, job.id, "PLANNING", arguments=validated_args)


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
    if job.stage in ("WAITING", "READY") and request.app.state.proposals.is_remote(job):
        result["proposal_elsewhere"] = True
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


def require_local_proposal(request, job):
    if request.app.state.proposals.is_remote(job):
        raise HTTPException(
            409,
            "Taslak bu sunucuda değil. Talep korunuyor. İlk sunucuya bağlanın "
            "veya süre dolduktan sonra yeni bir talep açın.",
        )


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
    require_local_proposal(request, job)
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
            require_local_proposal(request, job)
            if not proposal or not grant or not grant.active or grant.expiry <= now():
                finalize(db, job, "CANCELLED", "PROPOSAL_LOST")
                raise HTTPException(409, "Taslak veya yetki artık geçerli değil.")
            if data.proposal_id != proposal.id:
                raise HTTPException(409, "Onaydan önce yazılacak içeriği inceleyin.")
            action = resolve(request, config, tool_name(job), grant)
            if (
                not action
                or action.target != job.target
                or (not action.tool.prepare and action.tool.accepts_args is None)
            ):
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
    invalidate_review_model(db, job, data.label)
    job.label = data.label
    audit(db, actor.user, "LABEL", job.id, label=data.label)
    db.commit()
    return summary(job)
