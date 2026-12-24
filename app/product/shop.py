"""Pickup shop. The agent-facing source can only retrieve one status."""

import hashlib
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import JSON, Boolean, Column, ForeignKey, Integer, String, func

from app.core.security import hash_api_key

from .auth import Body, admin, session
from .source import SourceError
from .store import Base, Installation, audit, lock, now

router = APIRouter(prefix="/v1/shop")
SHOP = "kiyi"
STAGES = {
    "awaiting": "Test ödemesi bekleniyor",
    "new": "Sipariş alındı",
    "processing": "Hazırlanıyor",
    "ready": "Teslime hazır",
    "completed": "Teslim edildi",
    "cancelled": "İptal edildi",
}
NEXT = {
    "awaiting": set(),
    "new": {"processing", "cancelled"},
    "processing": {"ready", "cancelled"},
    "ready": {"completed", "cancelled"},
}
catalog = [
    ("Gün Işığı", "Bergamot · Yasemin · Beyaz şeftali", "Açık", "gold", 39500),
    ("Yelken", "Sütlü çikolata · Fındık · Karamel", "Orta", "blue", 36500),
    ("Mercan", "Kırmızı erik · Hibiskus · Vişne", "Açık", "rose", 42500),
    ("Koru", "Kakao · Badem · Esmer şeker", "Koyu", "green", 34500),
    ("Kum Saati", "Portakal · Bal · Kavrulmuş fıstık", "Orta", "sand", 38500),
    ("Gece", "Bitter çikolata · Kuru incir · Baharat", "Koyu", "lilac", 37500),
]


class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True)
    title = Column(String(70), nullable=False, unique=True)
    notes = Column(String(150), nullable=False)
    roast = Column(String(16), nullable=False)
    color = Column(String(12), nullable=False)
    grams = Column(Integer, nullable=False)
    price = Column(Integer, nullable=False)
    stock = Column(Integer, nullable=False)
    active = Column(Boolean, nullable=False)
    version = Column(Integer, nullable=False)


class Purchase(Base):
    __tablename__ = "purchases"
    id = Column(Integer, primary_key=True)
    digest = Column(String(64), nullable=False, unique=True)
    method = Column(String(16), nullable=False, default="cash")
    pickup = Column(String(64), nullable=False)
    signature = Column(String(64), nullable=False)
    status = Column(String(16), nullable=False)
    lines = Column(JSON, nullable=False)
    total = Column(Integer, nullable=False)
    created = Column(Integer, nullable=False)
    updated = Column(Integer, nullable=False)


class History(Base):
    __tablename__ = "purchase_events"
    id = Column(Integer, primary_key=True)
    purchase = Column(ForeignKey("purchases.id"), nullable=False)
    status = Column(String(16), nullable=False)
    actor = Column(String(40), nullable=False)
    created = Column(Integer, nullable=False)


class PickupSource:
    store = SHOP
    mode = "Kıyı Kahve"

    def __init__(self, sessions):
        self.sessions = sessions

    def fetch(self, order_id):
        with self.sessions() as db:
            status = db.query(Purchase.status).filter_by(id=order_id).scalar()
            if status not in STAGES:
                raise SourceError("SOURCE_ERROR")
            return STAGES[status]


def seed_products(db):
    if db.query(Product.id).first() is None:
        for title, notes, roast, color, price in catalog:
            db.add(
                Product(
                    title=title,
                    notes=notes,
                    roast=roast,
                    color=color,
                    grams=250,
                    price=price,
                    stock=30,
                    active=True,
                    version=1,
                )
            )
        audit(db, "system", "SHOP_OPEN", SHOP)


def bind(sessions):
    with sessions() as db:
        config = lock(db)
        if not config or config.store != SHOP:
            raise ValueError("Mağaza kurulumu doğrulanamadı.")
        seed_products(db)
        db.commit()
    return PickupSource(sessions)


class Item(Body):
    product: int = Field(gt=0, le=2147483647)
    quantity: int = Field(ge=1, le=12)
    price: int = Field(ge=1, le=5000000)
    version: int = Field(gt=0, le=2147483647)


class Receipt(Body):
    token: str = Field(pattern="^[a-f0-9]{64}$")


class Checkout(Receipt):
    method: Literal["cash", "iyzico_test"] = "cash"
    lines: list[Item] = Field(min_length=1, max_length=20)


class Change(Body):
    expected: Literal["new", "processing", "ready"]
    status: Literal["processing", "ready", "completed", "cancelled"]
    pickup: str = Field(default="", max_length=10)
    collected: bool = False


class Edit(Body):
    title: str = Field(min_length=2, max_length=70)
    notes: str = Field(min_length=2, max_length=150)
    roast: Literal["Açık", "Orta", "Koyu"]
    color: Literal["gold", "blue", "rose", "green", "sand", "lilac"]
    grams: int = Field(ge=10, le=5000)
    price: int = Field(ge=1, le=5000000)
    stock: int = Field(ge=0, le=1000000)
    active: bool
    version: int = Field(ge=0, le=2147483647)


def item(p):
    return {"id": p.id, **{key: getattr(p, key) for key in Edit.model_fields}}


def receipt(order, db=None):
    result = {
        key: getattr(order, key)
        for key in ("id", "status", "method", "lines", "total", "created", "updated")
    }
    result["label"] = STAGES[order.status]
    if db is not None:
        if order.method == "iyzico_test":
            from .payments import Payment

            p = db.get(Payment, order.id)
            result["payment"] = {
                "state": p.state,
                "url": p.page if p.expires > now() else None,
                "expires": p.expires,
            }
        result["history"] = [
            {"label": STAGES[e.status], "time": e.created}
            for e in db.query(History).filter_by(purchase=order.id).order_by(History.id)
        ]
    return result


def event(db, order, actor):
    db.flush()
    db.add(
        History(
            purchase=order.id, actor=actor, status=order.status, created=order.updated
        )
    )
    audit(db, actor, "SHOP_ORDER", str(order.id), status=order.status)


def record(db, order, actor):
    event(db, order, actor)
    db.commit()
    return receipt(order, db)


@router.get("/catalog")
def products(db=Depends(session)):
    return [
        item(p) for p in db.query(Product).filter_by(active=True).order_by(Product.id)
    ]


@router.post("/order")
def checkout(data: Checkout, request: Request, db=Depends(session)):
    provider = request.app.state.sandbox
    if (data.method == "iyzico_test") != bool(provider):
        raise HTTPException(409, "Ödeme yöntemi değişti. Mağazayı yenileyin.")
    lock(db)
    digest = hash_api_key(data.token)
    signature = hashlib.sha256(
        repr(
            sorted((x.product, x.quantity, x.price, x.version) for x in data.lines)
        ).encode()
    ).hexdigest()
    previous = db.query(Purchase).filter_by(digest=digest).first()
    if previous:
        if previous.signature != signature or previous.method != data.method:
            raise HTTPException(409, "Bu takip kodu farklı bir siparişe ait.")
        return receipt(previous, db)
    if not db.get(Installation, 1).shop_open:
        raise HTTPException(409, "Mağaza şu an yeni sipariş almıyor.")
    if (
        len({x.product for x in data.lines}) != len(data.lines)
        or sum(x.quantity for x in data.lines) > 24
    ):
        raise HTTPException(
            422, "Her ürünü bir kez ekleyin. Sepet en fazla 24 paket alır."
        )
    lines = []
    for x in data.lines:
        p = db.get(Product, x.product)
        if (
            not p
            or not p.active
            or p.price != x.price
            or p.version != x.version
            or p.stock < x.quantity
        ):
            raise HTTPException(
                409,
                "Fiyat, ürün veya stok değişti. Sepeti kontrol edip yeniden onaylayın.",
            )
        p.stock -= x.quantity
        p.version += 1
        lines.append(
            dict(
                product=p.id,
                title=p.title,
                grams=p.grams,
                price=p.price,
                quantity=x.quantity,
            )
        )
    order = Purchase(
        digest=digest,
        signature=signature,
        pickup=hash_api_key(data.token[-10:]),
        method=data.method,
        status="awaiting" if provider else "new",
        lines=lines,
        total=sum(l["quantity"] * l["price"] for l in lines),
        created=now(),
        updated=now(),
    )
    db.add(order)
    if provider:
        from .payments import start

        return start(db, order, provider)
    return record(db, order, "customer")


def lookup(db, token):
    order = db.query(Purchase).filter_by(digest=hash_api_key(token)).first()
    if not order:
        raise HTTPException(404, "Takip kodu doğrulanamadı.")
    return order


@router.post("/track")
def track(data: Receipt, db=Depends(session)):
    return receipt(lookup(db, data.token), db)


def cancel(db, order):
    for line in order.lines:
        p = db.get(Product, line["product"])
        p.stock += line["quantity"]
        p.version += 1
    order.status = "cancelled"
    order.updated = now()


@router.post("/cancel")
def withdraw(data: Receipt, db=Depends(session)):
    lock(db)
    order = lookup(db, data.token)
    if order.status != "new" or order.method != "cash":
        raise HTTPException(
            409, "Yalnızca hazırlanmaya başlamamış siparişi iptal edebilirsiniz."
        )
    cancel(db, order)
    return record(db, order, "customer")


@router.get("/manage")
def manage(
    request: Request,
    stage: Literal[
        "all",
        "open",
        "awaiting",
        "new",
        "processing",
        "ready",
        "completed",
        "cancelled",
    ] = "open",
    offset: int = Query(0, ge=0, le=1000000),
    actor=Depends(admin),
    db=Depends(session),
):
    q = db.query(Purchase)
    if stage == "open":
        q = q.filter(Purchase.status.in_(list(NEXT)))
    elif stage != "all":
        q = q.filter_by(status=stage)
    return {
        "sandbox": bool(request.app.state.sandbox),
        "accepting": db.get(Installation, 1).shop_open,
        "orders": [
            receipt(o) for o in q.order_by(Purchase.id.desc()).offset(offset).limit(30)
        ],
        "count": q.count(),
        "products": [item(p) for p in db.query(Product).order_by(Product.id)],
        "open": db.query(Purchase).filter(Purchase.status.in_(list(NEXT))).count(),
        "paid": db.query(func.sum(Purchase.total))
        .filter(
            Purchase.method == "cash",
            Purchase.status == "completed",
            Purchase.updated >= now() - 86400,
        )
        .scalar()
        or 0,
    }


@router.post("/orders/{order_id}")
def advance(order_id: int, data: Change, actor=Depends(admin), db=Depends(session)):
    order = db.get(Purchase, order_id)
    if (
        not order
        or data.expected != order.status
        or data.status not in NEXT.get(order.status, ())
    ):
        raise HTTPException(409, "Durum değişmiş. Siparişi yenileyin.")
    if data.status == "completed":
        if (
            order.method == "cash" and not data.collected
        ) or not secrets.compare_digest(
            order.pickup, hash_api_key(data.pickup.lower())
        ):
            raise HTTPException(422, "Teslim kodunu ve ödeme durumunu kontrol edin.")
    if data.status == "cancelled":
        if order.method != "cash":
            raise HTTPException(409, "Test ödemesi onaylanmış sipariş iptal edilemez.")
        cancel(db, order)
    else:
        order.status = data.status
        order.updated = now()
    return record(db, order, actor.user)


@router.post("/products/{product_id}")
def update(product_id: int, data: Edit, actor=Depends(admin), db=Depends(session)):
    p = db.get(Product, product_id)
    if product_id == 0 and data.version == 0:
        p = Product()
        db.add(p)
    elif not p or p.version != data.version:
        raise HTTPException(409, "Ürün değişmiş. Listeyi yenileyin.")
    with db.no_autoflush:
        if (
            db.query(Product.id)
            .filter(Product.title == data.title, Product.id != product_id)
            .first()
        ):
            raise HTTPException(409, "Aynı isimde bir ürün var.")
    for key, value in data.model_dump().items():
        setattr(p, key, value)
    p.version += 1
    db.flush()
    audit(db, actor.user, "PRODUCT_SAVED", str(p.id), version=p.version)
    db.commit()
    return item(p)


@router.get("/availability")
def availability(request: Request, db=Depends(session)):
    return {
        "accepting": db.get(Installation, 1).shop_open,
        **({"sandbox": True} if request.app.state.sandbox else {}),
    }


@router.post("/availability")
def set_availability(accepting: bool, actor=Depends(admin), db=Depends(session)):
    config = lock(db)
    config.shop_open = accepting
    audit(db, actor.user, "SHOP_RESUME" if accepting else "SHOP_PAUSE", SHOP)
    db.commit()
    return {"accepting": accepting}
