"""Atomic, administrator-only history of the whole firewall configuration."""

import fnmatch
import os

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field

from .auth import Body, admin, session
from .store import FirewallRevision, FirewallRule, Job, audit, lock, now

router = APIRouter(prefix="/v1/firewall/history")


def ordered_rules(db):
    return (
        db.query(FirewallRule)
        .order_by(FirewallRule.priority, FirewallRule.created, FirewallRule.id)
        .all()
    )


def snapshot(db):
    return [
        {c.name: getattr(rule, c.name) for c in FirewallRule.__table__.columns}
        for rule in ordered_rules(db)
    ]


def latest(db):
    return db.query(FirewallRevision).order_by(FirewallRevision.version.desc()).first()


def changes(before, after):
    def index(items):
        return {
            r["name"]: {
                k: v for k, v in r.items() if k not in ("id", "updated", "created")
            }
            for r in items
        }

    old, new = index(before), index(after)
    return [
        {"name": name, "before": old.get(name), "after": new.get(name)}
        for name in sorted(old.keys() | new.keys())
        if old.get(name) != new.get(name)
    ]


def affects(rule, job):
    if not rule or not rule["enabled"] or rule["agent_id"] not in (None, job.agent):
        return False
    risk = job.risk or {}
    tool = risk.get("tool", "orders.get_status")
    if not fnmatch.fnmatchcase(tool, rule["tool_pattern"]):
        return False
    resource = risk.get("resource")
    if not resource:
        return True
    pattern = rule["resource_pattern"]
    if os.name == "nt" and tool.startswith("files."):
        resource, pattern = resource.lower(), pattern.lower()
    return fnmatch.fnmatchcase(resource, pattern)


def save_revision(db, actor, operation, source=None):
    """The caller holds the installation lock and commits only after this succeeds."""
    db.flush()
    previous = latest(db)
    rules = snapshot(db)
    diff = changes(previous.rules, rules)
    if not diff:
        return previous, 0
    # The installation lock serializes writers. A failed transaction consumes no version.
    revision = FirewallRevision(
        version=previous.version + 1,
        actor=actor,
        operation=operation,
        source=source,
        total=len(rules),
        rules=rules,
    )
    db.add(revision)
    db.flush()
    cancelled = 0
    for job in db.query(Job).filter(Job.stage.in_(("WAITING", "READY", "PLANNING"))):
        if any(affects(c["before"], job) or affects(c["after"], job) for c in diff):
            job.stage, job.code, job.updated = "CANCELLED", "POLICY_CHANGED", now()
            if job.review == "PENDING":
                job.review = "CANCELLED"
            audit(db, actor, "CANCELLED", job.id, code=job.code)
            cancelled += 1
    audit(
        db,
        actor,
        "FIREWALL_REVISION",
        str(revision.version),
        operation=operation,
        source=source,
        changed=len(diff),
        cancelled=cancelled,
    )
    return revision, cancelled


@router.get("")
def history(
    before: int | None = Query(None, gt=0), actor=Depends(admin), db=Depends(session)
):
    r = FirewallRevision
    query = db.query(r.version, r.created, r.actor, r.operation, r.total, r.source)
    if before:
        query = query.filter(r.version < before)
    entries = query.order_by(r.version.desc()).limit(21).all()
    return {
        "items": [dict(row._mapping) for row in entries[:20]],
        "next": entries[19].version if len(entries) > 20 else None,
    }


def compare(db, version):
    target = db.get(FirewallRevision, version)
    if not target:
        raise HTTPException(404, "Kural sürümü bulunamadı.")
    current = latest(db)
    return target, current, changes(current.rules, target.rules)


@router.get("/{version}")
def preview(version: int, actor=Depends(admin), db=Depends(session)):
    target, current, diff = compare(db, version)
    return {
        "current": current.version,
        "target": target.version,
        "total": target.total,
        "changes": diff,
    }


class RestoreInput(Body):
    current: int = Field(gt=0)


@router.post("/{version}/restore")
def restore(
    version: int, data: RestoreInput, actor=Depends(admin), db=Depends(session)
):
    lock(db)
    target, current, diff = compare(db, version)
    if current.version != data.current or changes(snapshot(db), current.rules):
        raise HTTPException(
            409, "Kurallar değişti. Güncel sürümü yeniden karşılaştırın."
        )
    if not diff:
        raise HTTPException(409, "Kurallar zaten aynı.")
    db.query(FirewallRule).delete()
    db.add_all(FirewallRule(**item) for item in target.rules)
    revision, cancelled = save_revision(db, actor.user, "RESTORE", target.version)
    db.commit()
    return {
        "version": revision.version,
        "source": target.version,
        "cancelled": cancelled,
        "total": revision.total,
    }
