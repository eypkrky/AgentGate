"""Private accounts, one-time invitations and revocable, scope-bound sessions."""

import secrets
import time
from collections import deque
from dataclasses import dataclass
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.core.security import hash_api_key

from .store import Grant, Installation, Login, Policy, User, Worker, audit, lock, now

router = APIRouter(prefix="/v1")
hasher = PasswordHasher()
COOKIE = "ag_session"
attempts = deque()
guard = Lock()


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Credentials(Body):
    name: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,47}$")
    password: SecretStr = Field(min_length=12, max_length=128)


class Activation(Credentials):
    token: str = Field(min_length=32, max_length=100)


def bootstrap(db, store, name, password):
    data = Credentials(name=name, password=password)
    if db.get(Installation, 1) or db.query(User).count():
        raise ValueError("Kurulum zaten var.")
    db.add(Installation(id=1, store=store))
    db.add(Policy(version=1, max_orders=20, max_calls=60, monitor_at=12))
    user = User(
        name=data.name,
        password=hasher.hash(data.password.get_secret_value()),
        role="admin",
    )
    db.add(user)
    db.flush()
    audit(db, user.id, "INSTALL", user.id)
    db.commit()


def session(request: Request):
    with request.app.state.sessions() as db:
        yield db


@dataclass(frozen=True)
class Identity:
    digest: str
    user: str
    role: str
    session: str
    agent: str | None
    grant_id: str | None


def identify(db, request, *, reserve=False):
    key = request.headers.get("X-Agent-Key")
    bearer = request.headers.get("Authorization", "")
    if key or bearer:
        if not key or not bearer.startswith("Bearer ") or request.cookies.get(COOKIE):
            raise HTTPException(401, "Ajan kimliği geçersiz.")
        token = bearer[7:]
    else:
        token = request.cookies.get(COOKIE, "")
    if not token or len(token) > 100:
        raise HTTPException(401, "Giriş gerekli.")
    query = (
        db.query(Login, User)
        .join(User, User.id == Login.user)
        .filter(Login.digest == hash_api_key(token))
    )
    # Hold a per-owner row lock while reserving a quota slot on PostgreSQL.
    if reserve and db.get_bind().dialect.name == "postgresql":
        query = query.with_for_update(of=User)
    login, user = query.populate_existing().first() or (None, None)
    if not login or login.expiry <= now() or bool(login.agent) != bool(key):
        raise HTTPException(401, "Giriş gerekli.")
    if request.app.state.oidc and login.method != "oidc":
        raise HTTPException(401, "Kurumsal giriş gerekli.")
    if not user or not user.active:
        raise HTTPException(401, "Hesap kapalı.")
    if login.agent:
        worker = db.get(Worker, login.agent)
        parent = db.get(Login, login.parent)
        if (
            not parent
            or parent.expiry <= now()
            or parent.user != user.id
            or not worker
            or not worker.active
            or worker.expiry <= now()
            or worker.owner != user.id
            or not worker.digest
            or not secrets.compare_digest(worker.digest, hash_api_key(key))
        ):
            raise HTTPException(401, "Yetki devri geçersiz.")
    return Identity(
        login.digest, user.id, user.role, login.session, login.agent, login.grant_id
    )


def human(request: Request, db=Depends(session)):
    if request.method != "GET":
        lock(db)
    actor = identify(db, request)
    if actor.agent:
        raise HTTPException(403, "İnsan oturumu gerekli.")
    return actor


def admin(actor=Depends(human)):
    if actor.role != "admin":
        raise HTTPException(403, "Yönetim yetkisi gerekli.")
    return actor


def limit_login():
    # Local single-worker deployment. Reverse proxy must additionally limit per IP.
    with guard:
        t = time.monotonic()
        while attempts and attempts[0] < t - 60:
            attempts.popleft()
        if len(attempts) >= 30:
            raise HTTPException(429, "Giriş sınırı aşıldı. Bir dakika bekleyin.")
        attempts.append(t)


@router.post("/activate")
def activate(data: Activation, request: Request, db=Depends(session)):
    if request.app.state.oidc:
        raise HTTPException(403, "Kurumsal giriş gerekli.")
    limit_login()
    lock(db)
    user = (
        db.query(User)
        .filter_by(name=data.name, invitation=hash_api_key(data.token))
        .first()
    )
    if not user or not user.active or user.password or user.expiry <= now():
        raise HTTPException(403, "Davet geçersiz veya süresi dolmuş.")
    user.password = hasher.hash(data.password.get_secret_value())
    user.invitation = user.expiry = None
    audit(db, user.id, "ACTIVATED", user.id)
    db.commit()
    return {"activated": True}


@router.post("/login")
def login(data: Credentials, request: Request, response: Response, db=Depends(session)):
    if request.app.state.oidc:
        raise HTTPException(403, "Kurumsal giriş gerekli.")
    limit_login()
    user = db.query(User).filter_by(name=data.name).first()
    try:
        hasher.verify(
            user.password if user and user.password else request.app.state.dummy,
            data.password.get_secret_value(),
        )
    except VerificationError:
        raise HTTPException(401, "Kullanıcı adı veya parola hatalı.") from None
    if not user or not user.active or not user.password:
        raise HTTPException(401, "Kullanıcı adı veya parola hatalı.")
    if user.external_id:
        raise HTTPException(403, "Kurumsal giriş gerekli.")
    issue_session(db, user, request, response)
    return {"role": user.role}


def issue_session(db, user, request, response, method="local"):
    token = secrets.token_urlsafe(32)
    db.add(
        Login(
            digest=hash_api_key(token),
            user=user.id,
            expiry=now() + 28800,
            method=method,
        )
    )
    audit(db, user.id, "LOGIN", user.id)
    db.commit()
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=request.app.state.secure,
        max_age=28800,
    )


@router.post("/logout")
def logout(response: Response, actor=Depends(human), db=Depends(session)):
    db.query(Login).filter(
        (Login.digest == actor.digest) | (Login.parent == actor.digest)
    ).delete()
    audit(db, actor.user, "LOGOUT", actor.user)
    db.commit()
    response.delete_cookie(COOKIE)
    return {"logged_out": True}


class Delegation(Body):
    assignment: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")


@router.post("/agents/{worker_id}/delegate")
def delegate(
    worker_id: str,
    data: Delegation | None = None,
    actor=Depends(human),
    db=Depends(session),
):
    config = lock(db)
    worker = db.get(Worker, worker_id)
    if (
        not worker
        or worker.owner != actor.user
        or not worker.active
        or not worker.digest
        or worker.expiry <= now()
        or actor.role != "support"
    ):
        raise HTTPException(403, "Ajan yetkilendirilemedi.")
    grant_id = data.assignment if data else None
    t = now()
    parent = db.get(Login, actor.digest)
    expiry = min(t + 300, worker.expiry, parent.expiry)
    if grant_id:
        grant = db.get(Grant, grant_id)
        if (
            not grant
            or not grant.active
            or grant.agent != worker_id
            or grant.user != actor.user
            or grant.store != config.store
        ):
            raise HTTPException(403, "Araç yetkisi geçersiz.")
        expiry = min(expiry, grant.expiry)
    if expiry <= t:
        raise HTTPException(403, "Yetkinin süresi doldu.")
    token = secrets.token_urlsafe(32)
    db.add(
        Login(
            digest=hash_api_key(token),
            parent=actor.digest,
            user=actor.user,
            method=parent.method,
            agent=worker.id,
            grant_id=grant_id,
            expiry=expiry,
            session=actor.session,
        )
    )
    audit(db, actor.user, "DELEGATED", worker_id, assignment=grant_id)
    db.commit()
    return {"token": token, "expires_in": expiry - t}
