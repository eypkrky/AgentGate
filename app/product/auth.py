"""Private accounts, one-time invitations and revocable, scope-bound sessions."""

import secrets
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .security import hash_api_key
from .store import (
    Grant,
    Installation,
    Login,
    LoginAttempt,
    Policy,
    SessionTaint,
    User,
    Worker,
    audit,
    lock,
    now,
)

router = APIRouter(prefix="/v1")
hasher = PasswordHasher()
COOKIE = "ag_session"


class LoginLimiter:
    """Bounded per-account, per-IP and global sliding-window rate limiter."""

    def __init__(
        self,
        *,
        window: int = 60,
        per_user: int = 10,
        per_ip: int = 25,
        total: int = 200,
        max_keys: int = 2048,
    ):
        self.window = window
        self.per_user = per_user
        self.per_ip = per_ip
        self.total = total
        self.max_keys = max_keys
        self._lock = Lock()
        self._global: deque[float] = deque()
        self._by_user: OrderedDict[str, deque[float]] = OrderedDict()
        self._by_ip: OrderedDict[str, deque[float]] = OrderedDict()

    def clear(self):
        with self._lock:
            self._global.clear()
            self._by_user.clear()
            self._by_ip.clear()

    def _prune(self, bucket: deque[float], cutoff: float):
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

    def _touch(self, store: OrderedDict[str, deque[float]], key: str, cutoff: float):
        bucket = store.get(key)
        if bucket is not None:
            self._prune(bucket, cutoff)
            if not bucket:
                del store[key]
                bucket = None
            else:
                store.move_to_end(key)
        return bucket

    def _record(
        self, store: OrderedDict[str, deque[float]], key: str, t: float
    ):
        bucket = store.get(key)
        if bucket is None:
            if len(store) >= self.max_keys:
                store.popitem(last=False)
            bucket = deque()
            store[key] = bucket
        bucket.append(t)
        store.move_to_end(key)

    def check(self, *, user: str, ip: str, db=None):
        user_key = (user or "").strip().lower()[:64]
        ip_key = (ip or "local")[:64]
        if db is not None:
            t = now()
            cutoff = t - self.window
            db.query(LoginAttempt).filter(LoginAttempt.created < cutoff).delete()
            total_count = (
                db.query(LoginAttempt).filter(LoginAttempt.created >= cutoff).count()
            )
            ip_count = (
                db.query(LoginAttempt)
                .filter(LoginAttempt.created >= cutoff, LoginAttempt.ip_key == ip_key)
                .count()
            )
            user_count = (
                db.query(LoginAttempt)
                .filter(
                    LoginAttempt.created >= cutoff, LoginAttempt.user_key == user_key
                )
                .count()
                if user_key
                else 0
            )
            if (
                user_count >= self.per_user
                or ip_count >= self.per_ip
                or total_count >= self.total
            ):
                db.commit()
                raise HTTPException(429, "Giriş sınırı aşıldı. Bir dakika bekleyin.")
            db.add(LoginAttempt(created=t, user_key=user_key, ip_key=ip_key))
            # Persist attempt immediately so subsequent 401/403 rollbacks do not erase it.
            db.commit()
            return
        with self._lock:
            t = time.monotonic()
            cutoff = t - self.window
            self._prune(self._global, cutoff)
            user_bucket = self._touch(self._by_user, user_key, cutoff) if user_key else None
            ip_bucket = self._touch(self._by_ip, ip_key, cutoff)
            if (
                (user_bucket and len(user_bucket) >= self.per_user)
                or (ip_bucket and len(ip_bucket) >= self.per_ip)
                or len(self._global) >= self.total
            ):
                raise HTTPException(429, "Giriş sınırı aşıldı. Bir dakika bekleyin.")
            self._global.append(t)
            if user_key:
                self._record(self._by_user, user_key, t)
            self._record(self._by_ip, ip_key, t)


attempts = LoginLimiter()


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


def limit_login(request: Request | None = None, name: str = "", db=None):
    # DB-backed across workers when a session is provided; proxy should also enforce edge limits.
    ip = request.client.host if (request and request.client) else "local"
    attempts.check(user=name, ip=ip, db=db)


@router.post("/activate")
def activate(data: Activation, request: Request, db=Depends(session)):
    if request.app.state.oidc:
        raise HTTPException(403, "Kurumsal giriş gerekli.")
    limit_login(request, data.name, db=db)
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
    limit_login(request, data.name, db=db)
    user = db.query(User).filter_by(name=data.name).first()
    sso_user = bool(user and user.active and user.external_id)
    target_hash = (
        user.password
        if (user and user.password and not sso_user)
        else request.app.state.dummy
    )
    try:
        hasher.verify(target_hash, data.password.get_secret_value())
    except VerificationError:
        if sso_user:
            raise HTTPException(403, "Kurumsal giriş gerekli.") from None
        raise HTTPException(401, "Kullanıcı adı veya parola hatalı.") from None
    if sso_user:
        raise HTTPException(403, "Kurumsal giriş gerekli.")
    if not user or not user.active or not user.password:
        raise HTTPException(401, "Kullanıcı adı veya parola hatalı.")
    issue_session(db, user, request, response)
    return {"role": user.role}


def cookie_path(request: Request) -> str:
    root = (request.scope.get("root_path") or "").rstrip("/")
    return root or "/"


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
        path=cookie_path(request),
        httponly=True,
        samesite="strict",
        secure=request.app.state.secure,
        max_age=28800,
    )


@router.post("/logout")
def logout(
    request: Request, response: Response, actor=Depends(human), db=Depends(session)
):
    db.query(Login).filter(
        (Login.digest == actor.digest) | (Login.parent == actor.digest)
    ).delete()
    db.query(SessionTaint).filter_by(session=actor.session).delete()
    audit(db, actor.user, "LOGOUT", actor.user)
    db.commit()
    response.delete_cookie(COOKIE, path=cookie_path(request))
    return {"logged_out": True}


class Delegation(Body):
    assignment: str | None = Field(default=None, pattern="^[a-f0-9]{32}$")
    all_grants: bool = False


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
    if data and data.assignment and data.all_grants:
        raise HTTPException(422, "Tek atama veya tüm yetkiler seçeneğinden birini seçin.")
    grant_id = data.assignment if data else None
    if data and data.all_grants:
        grant_id = "*"
    t = now()
    parent = db.get(Login, actor.digest)
    expiry = min(t + 300, worker.expiry, parent.expiry)
    if grant_id and grant_id != "*":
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
