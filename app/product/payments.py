"""Order reservation and reconciliation for the separate test shop."""

import secrets
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import Column, ForeignKey, Integer, String
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_api_key

from .auth import session
from .iyzico import CALLBACK, TOKEN, Unverified
from .shop import Purchase, Receipt, cancel, event, lookup, receipt
from .store import Base, audit, lock, now

router = APIRouter()


class Payment(Base):
    __tablename__ = "sandbox_payments"
    purchase = Column(ForeignKey("purchases.id"), primary_key=True)
    conversation = Column(String(32), unique=True, nullable=False)
    token_digest = Column(String(64), unique=True)
    provider_id = Column(String(64), unique=True)
    token = Column(String(256))
    page = Column(String(2048))
    expires = Column(Integer, nullable=False)
    checked = Column(Integer, nullable=False)
    state = Column(String(16), nullable=False)


def finish(db, p, state, payment_id=None):
    order = db.get(Purchase, p.purchase)
    if order.status != "awaiting" or p.state not in ("starting", "pending"):
        return
    p.page = p.token = None
    p.state = state
    if state == "paid":
        p.provider_id = payment_id
        order.status = "new"
        order.updated = now()
    else:
        cancel(db, order)
    audit(db, "system", "SANDBOX_RESULT", str(order.id), result=state)
    event(db, order, "system")


def expire_payments(db, t, *, restore=False):
    pending = db.query(Payment).filter(Payment.state.in_(("starting", "pending")))
    if not restore:
        pending = pending.filter(Payment.expires <= t)
    for p in pending:
        finish(db, p, "expired")


def start(db, order, provider):
    event(db, order, "customer")
    oid = order.id
    conversation = secrets.token_hex(16)
    p = Payment(
        purchase=oid,
        conversation=conversation,
        expires=now() + 1800,
        checked=0,
        state="starting",
    )
    db.add(p)
    total, lines = order.total, order.lines
    db.commit()  # Do not hold a stock lock across a network call.
    try:
        token, page = provider.initialize(conversation, total, lines)
    except Unverified:
        token = page = None
    lock(db)
    p = db.get(Payment, oid)
    if p.state == "starting":
        if token and p.expires > now():
            p.state = "pending"
            p.token_digest = hash_api_key(token)
            p.token, p.page = token, page
        else:
            finish(db, p, "failed")
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            lock(db)
            finish(db, db.get(Payment, oid), "failed")
            db.commit()
    return receipt(db.get(Purchase, oid), db)


def reconcile(db, oid, provider, *, manual=False):
    lock(db)
    p = db.get(Payment, oid)
    if not p or p.state != "pending":
        return
    if p.expires <= now():
        finish(db, p, "expired")
        db.commit()
        return
    if manual and p.checked > now() - 5:
        return
    if manual:
        p.checked = now()
    conversation, token, total = p.conversation, p.token, db.get(Purchase, oid).total
    db.commit()
    try:
        payment_id = provider.retrieve(conversation, token, total)
    except Unverified:
        # Temporary errors, missing approvals and mismatched data do not release goods.
        return
    lock(db)
    p = db.get(Payment, oid)
    if p.state != "pending" or p.conversation != conversation or p.token != token:
        return
    if p.expires <= now():
        finish(db, p, "expired")
    elif payment_id:
        if db.query(Payment.purchase).filter_by(provider_id=payment_id).first():
            return
        finish(db, p, "paid", payment_id)
    else:
        finish(db, p, "failed")
    db.commit()


async def callback_token(request: Request):
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "application/x-www-form-urlencoded"
    ):
        raise HTTPException(415, "Form bekleniyor.")
    try:
        data = parse_qs(
            (await request.body()).decode("ascii"),
            max_num_fields=8,
            strict_parsing=True,
            keep_blank_values=True,
        )
    except ValueError:
        raise HTTPException(400, "Geçersiz form.") from None
    tokens = data.get("token", [])
    if len(tokens) != 1 or not TOKEN.fullmatch(tokens[0]):
        raise HTTPException(400, "Geçersiz form.")
    return tokens[0]


@router.post(CALLBACK, response_class=PlainTextResponse)
def callback(request: Request, token=Depends(callback_token), db=Depends(session)):
    oid = (
        db.query(Payment.purchase).filter_by(token_digest=hash_api_key(token)).scalar()
    )
    if oid is None:
        raise HTTPException(404, "İşlem bulunamadı.")
    db.commit()
    reconcile(db, oid, request.app.state.sandbox)
    message = {
        "paid": "Test ödemesi doğrulandı.",
        "expired": "Test süresi doldu.",
        "failed": "Test ödemesi başarısız.",
    }.get(db.get(Payment, oid).state, "Test ödemesi henüz doğrulanmadı.")
    return message + " Kıyı Kahve sekmesine dönüp Durumu yenile düğmesini kullanın."


@router.post("/v1/shop/iyzico/check")
def check(request: Request, data: Receipt, db=Depends(session)):
    oid = lookup(db, data.token).id
    db.commit()
    reconcile(db, oid, request.app.state.sandbox, manual=True)
    db.expire_all()
    return receipt(db.get(Purchase, oid), db)
