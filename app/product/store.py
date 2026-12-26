"""One isolated database per business. All timestamps are UTC epoch seconds."""

import os
import secrets
import time
from pathlib import Path

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()
ROOT = Path(__file__).resolve().parents[2]


def uid():
    return secrets.token_hex(16)


def now():
    return int(time.time())


class Installation(Base):
    __tablename__ = "installation"
    id = Column(Integer, primary_key=True)
    store = Column(String, nullable=False)
    policy = Column(Integer, nullable=False, default=1)
    paused = Column(Boolean, nullable=False, default=False)


class Policy(Base):
    __tablename__ = "policies"
    version = Column(Integer, primary_key=True)
    max_orders = Column(Integer, nullable=False)
    max_calls = Column(Integer, nullable=False)
    monitor_at = Column(Integer, nullable=False)
    review_at = Column(Integer, nullable=False, default=18)
    created = Column(Integer, default=now, nullable=False)


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=uid)
    name = Column(String(64), nullable=False, unique=True)
    role = Column(String, nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    password = Column(String)
    external_id = Column(String, unique=True, index=True)
    invitation = Column(String, unique=True)
    expiry = Column(Integer)


class Login(Base):
    __tablename__ = "logins"
    digest = Column(String, primary_key=True)
    user = Column(ForeignKey("users.id"), nullable=False, index=True)
    session = Column(String, default=uid, nullable=False)
    expiry = Column(Integer, nullable=False, index=True)
    agent = Column(ForeignKey("workers.id"))
    parent = Column(String, index=True)
    grant_id = Column(String(32))
    method = Column(String, nullable=False, default="local")


class Worker(Base):
    __tablename__ = "workers"
    id = Column(String, primary_key=True, default=uid)
    name = Column(String, nullable=False, unique=True)
    owner = Column(ForeignKey("users.id"), nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    digest = Column(String, unique=True)
    expiry = Column(Integer, nullable=False)
    generation = Column(Integer, nullable=False, default=1)


class Assignment(Base):
    __tablename__ = "assignments"
    id = Column(String, primary_key=True, default=uid)
    user = Column(ForeignKey("users.id"), nullable=False, index=True)
    store = Column(String, nullable=False)
    order_id = Column(Integer, nullable=False)
    expiry = Column(Integer, nullable=False)
    active = Column(Boolean, default=True, nullable=False)


class Grant(Base):
    __tablename__ = "tool_grants"
    __table_args__ = (Index("grant_owner_expiry", "user", "expiry"),)
    id = Column(String, primary_key=True, default=uid)
    user = Column(ForeignKey("users.id"), nullable=False)
    agent = Column(ForeignKey("workers.id"), nullable=False)
    store = Column(String, nullable=False)
    tool = Column(String(80), nullable=False)
    resource = Column(String(120), nullable=False)
    target = Column(String(64), nullable=False)
    review = Column(Boolean, nullable=False)
    expiry = Column(Integer, nullable=False)
    active = Column(Boolean, nullable=False, default=True)


class FileVersion(Base):
    """Immutable content lives under .versions, independently of job retention."""

    __tablename__ = "file_versions"
    __table_args__ = (Index("file_versions_history", "scope", "state", "seq"),)
    seq = Column(Integer, primary_key=True)
    id = Column(String(32), unique=True, nullable=False, default=uid)
    scope = Column(String(64), nullable=False)
    name = Column(String(80), nullable=False)
    lineage = Column(String(32), nullable=False)
    number = Column(Integer, nullable=False)
    kind = Column(String(12), nullable=False)
    state = Column(String(12), nullable=False)
    digest = Column(String(64), nullable=False)
    size = Column(Integer, nullable=False)
    stamp = Column(String(64))
    source = Column(String(32))
    actor = Column(String(32))
    agent = Column(String(32))
    operation = Column(String(32), nullable=False, index=True)
    created = Column(Integer, nullable=False, default=now)


class QuarantineItem(Base):
    """Retain the recovery record independently of ordinary job retention."""

    __tablename__ = "quarantine_items"
    __table_args__ = (Index("quarantine_scope_state", "scope", "state", "created"),)
    id = Column(String(32), primary_key=True)
    job = Column(String(32), nullable=False, unique=True)
    scope = Column(String(64), nullable=False)
    name = Column(String(80), nullable=False)
    size = Column(Integer, nullable=False)
    digest = Column(String(64), nullable=False)
    created = Column(Integer, nullable=False, default=now)
    state = Column(String(16), nullable=False)
    restored = Column(Integer)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("user", "request_key"),
        Index("job_actor_time", "user", "created"),
        Index("job_agent_time", "agent", "created"),
    )
    id = Column(String, primary_key=True, default=uid)
    user = Column(ForeignKey("users.id"), nullable=False)
    agent = Column(ForeignKey("workers.id"), nullable=False)
    generation = Column(Integer, nullable=False)
    session = Column(String, nullable=False)
    request_key = Column(String(64), nullable=False)
    signature = Column(String, nullable=False)
    proposal_owner = Column(String(32))
    assignment = Column(String, nullable=False)
    target = Column(String, nullable=False)
    created = Column(Integer, nullable=False, default=now, index=True)
    updated = Column(Integer, nullable=False, default=now)
    policy = Column(ForeignKey("policies.version"), nullable=False)
    decision = Column(String, nullable=False)
    code = Column(String, nullable=False)
    stage = Column(String, nullable=False)
    features = Column(JSON)
    risk = Column(JSON)
    latency = Column(Float)
    finished = Column(Integer)
    review = Column(String)
    reviewer = Column(ForeignKey("users.id"))
    reviewed_at = Column(Integer)
    label = Column(String)


class FirewallRule(Base):
    """Declarative firewall rules. Rules can only escalate mandatory controls."""

    __tablename__ = "firewall_rules"
    __table_args__ = (Index("ix_firewall_rules_active", "enabled", "priority"),)
    id = Column(String(32), primary_key=True, default=uid)
    name = Column(String(80), nullable=False, unique=True)
    priority = Column(Integer, nullable=False, default=100)
    enabled = Column(Boolean, nullable=False, default=True)
    tool_pattern = Column(String(80), nullable=False, default="*")
    resource_pattern = Column(String(120), nullable=False, default="*")
    agent_id = Column(String(32))
    tainted_only = Column(Boolean, nullable=False, default=False)
    action = Column(String(16), nullable=False)
    dlp_mode = Column(String(16), nullable=False, default="REDACT")
    created = Column(Integer, nullable=False, default=now)
    updated = Column(Integer, nullable=False, default=now)


class FirewallRevision(Base):
    __tablename__ = "firewall_revisions"
    version = Column(Integer, primary_key=True, autoincrement=False)
    created = Column(Integer, nullable=False, default=now)
    actor = Column(String(32), nullable=False)
    operation = Column(String(12), nullable=False)
    source = Column(Integer)
    total = Column(Integer, nullable=False)
    rules = Column(JSON, nullable=False)


class SessionTaint(Base):
    """Tracks untrusted data exposure and injection signals per active session."""

    __tablename__ = "session_taints"
    session = Column(String(64), primary_key=True)
    user = Column(ForeignKey("users.id"), nullable=False, index=True)
    agent = Column(String(32))
    severity = Column(String(24), nullable=False)
    source_tool = Column(String(80), nullable=False)
    source_resource = Column(String(120), nullable=False, default="")
    signals = Column(JSON, nullable=False)
    reads = Column(Integer, nullable=False, default=1)
    created = Column(Integer, nullable=False, default=now)
    updated = Column(Integer, nullable=False, default=now)


class MlSetting(Base):
    __tablename__ = "ml_settings"
    model_revision = Column(Integer, nullable=False, default=0, server_default="0")
    id = Column(Integer, primary_key=True)
    monitor_enabled = Column(Boolean, nullable=False, default=False)
    threshold = Column(Float, nullable=False, default=0.65)
    updated = Column(Integer, nullable=False, default=now)
    last_report = Column(JSON)


class Webhook(Base):
    __tablename__ = "webhooks"
    id = Column(String(32), primary_key=True, default=uid)
    name = Column(String(80), nullable=False, unique=True)
    url = Column(String(500), nullable=False)
    secret = Column(String(128))
    events = Column(JSON, nullable=False)
    enabled = Column(Boolean, nullable=False, default=True)
    created = Column(Integer, nullable=False, default=now)
    last_status = Column(Integer)
    last_error = Column(String(200))
    last_sent = Column(Integer)


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id = Column(Integer, primary_key=True, autoincrement=True)
    created = Column(Integer, nullable=False, default=now, index=True)
    user_key = Column(String(64), nullable=False, index=True)
    ip_key = Column(String(64), nullable=False, index=True)


class AgentBudget(Base):
    __tablename__ = "agent_budgets"
    agent = Column(ForeignKey("workers.id"), primary_key=True)
    max_tokens_day = Column(Integer)
    max_usd_day = Column(Float)
    max_micro_usd_day = Column(BigInteger)
    warn_pct = Column(Integer, nullable=False, default=80)
    updated = Column(Integer, nullable=False, default=now)


class BudgetUsage(Base):
    __tablename__ = "budget_usage"
    id = Column(Integer, primary_key=True, autoincrement=True)
    agent = Column(String(32), nullable=False, index=True)
    job_id = Column(String(32), nullable=False, index=True)
    tokens = Column(Integer, nullable=False, default=0)
    cost_usd = Column(Float, nullable=False, default=0.0)
    cost_micro_usd = Column(BigInteger, nullable=False, default=0)
    usage_source = Column(String(16), nullable=False, default="unknown")
    token_source = Column(String(16), nullable=False, default="none")
    cost_source = Column(String(16), nullable=False, default="none")
    created = Column(Integer, nullable=False, default=now, index=True)


WEBHOOK_KINDS = frozenset(
    {
        "FIREWALL_BLOCK",
        "REVIEW_REQUESTED",
        "DLP_ALERT",
        "INJECTION_ALERT",
        "FIREWALL_REVISION",
        "FAILED",
        "PAUSED",
    }
)


class Event(Base):
    __tablename__ = "audit_events"
    __table_args__ = {"sqlite_autoincrement": True}
    id = Column(Integer, primary_key=True)
    actor = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    ref = Column(String, nullable=False, index=True)
    created = Column(Integer, nullable=False, default=now, index=True)
    detail = Column(JSON, nullable=False)


def audit(db, actor, kind, ref, **detail):
    timestamp = now()
    db.add(Event(actor=actor, kind=kind, ref=ref, created=timestamp, detail=detail))
    if kind in WEBHOOK_KINDS:
        db.info.setdefault("webhook_queue", []).append(
            {
                "actor": actor,
                "kind": kind,
                "ref": ref,
                "detail": detail,
                "created": timestamp,
            }
        )


def connect(url=None):
    url = url or os.getenv("AGENTGATE_DB")
    if not url:
        directory = ROOT / ".local"
        directory.mkdir(exist_ok=True)
        url = "sqlite:///" + (directory / "workspace.db").as_posix()
    args = (
        {"check_same_thread": False, "timeout": 10} if url.startswith("sqlite") else {}
    )
    engine = create_engine(
        url, connect_args=args, hide_parameters=True, pool_pre_ping=True
    )
    return sessionmaker(engine, expire_on_commit=False)


def migrate(engine):
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")


def lock(db, *, shared=False):
    # Different owners may work concurrently. Policy changes take the exclusive path.
    if shared and db.get_bind().dialect.name == "postgresql":
        return (
            db.query(Installation)
            .filter_by(id=1)
            .populate_existing()
            .with_for_update(read=True)
            .one()
        )
    # A no-op UPDATE also obtains a SQLite write lock before reading any counters.
    from sqlalchemy import update

    db.execute(
        update(Installation)
        .where(Installation.id == 1)
        .values(policy=Installation.policy)
    )
    db.expire_all()
    return db.get(Installation, 1)
