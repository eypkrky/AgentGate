"""Offline, signed, deterministic provider replies. Never contact iyzico."""

import base64
import hashlib
import hmac
import json
import secrets
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from test_shop import basket
from test_shop import store as store
from test_workspace import env as env

from app.product.iyzico import BASE, CALLBACK, DETAIL, INIT, Sandbox, callback_url
from app.product.main import create_app
from app.product.payments import Payment
from app.product.recovery import sweep
from app.product.shop import History, Product
from app.product.source import Orders
from app.product.store import Event, now


class Provider:
    def __init__(self):
        self.calls = []
        self.prices = {}
        self.key = "sandbox-" + secrets.token_hex(16)
        self.secret = "sandbox-" + secrets.token_hex(16)
        self.token = secrets.token_hex(24)
        self.mode = ""
        self.client = Sandbox(
            self.key,
            self.secret,
            "https://test.example.org",
            transport=httpx.MockTransport(self.respond),
        )

    def sign(self, message):
        return hmac.new(self.secret.encode(), message, hashlib.sha256).hexdigest()

    def respond(self, req):
        path = req.url.path
        assert str(req.url) == BASE + path
        nonce = req.headers["x-iyzi-rnd"]
        scheme, encoded = req.headers["authorization"].split(" ")
        assert scheme == "IYZWSv2"
        assert base64.b64decode(
            encoded
        ).decode() == f"apiKey:{self.key}&randomKey:{nonce}&signature:" + self.sign(
            (nonce + path).encode() + req.content
        )
        body = json.loads(req.content)
        self.calls.append(path)
        c = body["conversationId"]
        out = dict(status="success", conversationId=c, token=self.token)
        if path == INIT:
            self.prices[c] = body["price"]
            assert body["callbackUrl"] == "https://test.example.org" + CALLBACK
            assert body["basketId"] == c and body["paidPrice"] == self.prices[c]
            assert "paymentCard" not in body and body["currency"] == "TRY"
            assert body["enabledInstallments"] == [1]
            out.update(
                paymentPageUrl=BASE + "/checkoutform/pay?token=" + self.token,
                signature=self.sign(f"{c}:{self.token}".encode()),
            )
            if self.mode == "url":
                out["paymentPageUrl"] = "https://example.org/checkoutform/" + self.token
            if self.mode == "init":
                out.pop("signature")
            if self.mode == "timeout":
                raise httpx.ReadTimeout("no answer")
        else:
            assert path == DETAIL and body["token"] == self.token
            price = self.prices[c].rstrip("0").rstrip(".")
            out.update(
                price=self.prices[c],
                paidPrice=price,
                paymentId="98765",
                currency="TRY",
                basketId=c,
                paymentStatus="FAILURE" if self.mode == "failed" else "SUCCESS",
                fraudStatus=1,
            )
            if self.mode == "network":
                return httpx.Response(503)
            if self.mode == "price":
                out["price"] = "0.01"
            if self.mode == "paidPrice":
                out["paidPrice"] = "0.01"
            if self.mode in ("conversationId", "token", "currency", "basketId"):
                out[self.mode] = "other"
            if self.mode == "approval":
                out["fraudStatus"] = 0
            if self.mode == "malformed":
                out["price"] = "NaN"
            fields = [
                str(out[k])
                for k in (
                    "paymentStatus",
                    "paymentId",
                    "currency",
                    "basketId",
                    "conversationId",
                    "paidPrice",
                    "price",
                    "token",
                )
            ]
            fields[-2] = fields[-2].rstrip("0").rstrip(".")
            out["signature"] = (
                self.sign(":".join(fields).encode())
                if self.mode != "signature"
                else "0" * 64
            )
        return httpx.Response(200, json=out)


@pytest.fixture
def shop(store):
    p = store.provider = Provider()
    store.app = create_app(store.sessions, Orders("kiyi"), sandbox=p.client)
    store.admin = store.enter(store.admin)
    store.customer = store.enter(store.customer)
    store.callback = TestClient(
        store.app,
        base_url="http://127.0.0.1:8765",
        headers={"Origin": "https://sandbox-api.iyzipay.com"},
    )
    store.body = {**basket(store, 2), "method": "iyzico_test"}
    store.start = lambda: store.customer.post("/v1/shop/order", json=store.body).json()
    store.notify = lambda: store.callback.post(CALLBACK, data={"token": p.token})
    store.track = lambda: store.customer.post(
        "/v1/shop/track", json=dict(token=store.body["token"])
    ).json()
    return store


def test_ordinary_shop_isolated(store):
    assert (
        store.customer.post(
            "/v1/shop/order", json={**basket(store), "method": "iyzico_test"}
        ).status_code
        == 409
    )
    assert store.customer.post(CALLBACK, data={"token": "a" * 48}).status_code in (
        404,
        405,
    )
    assert "sandbox" not in store.customer.get("/v1/access").json()
    for origin in (
        "http://example.org",
        "https://user@example.org",
        "https://example.org/q",
        "https://127.0.0.1",
        "https://example.org?query=1",
    ):
        with pytest.raises(ValueError):
            callback_url(origin)
    with pytest.raises(ValueError):
        Sandbox("live", "live", "https://example.org")


def test_payment_and_pickup(shop):
    p = shop.provider
    c, a = shop.customer, shop.admin
    assert c.get("/v1/shop/availability").json()["sandbox"]
    assert c.post("/v1/shop/order", json=basket(shop)).status_code == 409
    with shop.sessions() as db:
        db.get(Product, 1).price = 22525
        db.commit()
    shop.body["lines"][0]["price"] = 22525
    receipt = shop.start()
    oid = receipt["id"]
    url = f"/v1/shop/orders/{oid}"
    assert list(p.prices.values()) == ["450.50"]
    assert receipt["status"] == "awaiting"
    assert shop.start() == receipt == shop.track()
    assert p.calls == [INIT]
    assert p.token not in a.get("/v1/shop/manage").text
    assert (
        a.post(url, json=dict(expected="new", status="processing")).status_code == 409
    )
    assert (
        c.post("/v1/shop/cancel", json=dict(token=shop.body["token"])).status_code
        == 409
    )
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda i: shop.notify().status_code, range(2)))
    assert results == [200, 200]
    count = len(p.calls)
    assert shop.notify().status_code == 200 and len(p.calls) == count
    assert shop.track()["payment"]["state"] == "paid"
    assert shop.track()["status"] == "new"
    assert p.token not in str(shop.track())
    assert (
        c.post("/v1/shop/cancel", json=dict(token=shop.body["token"])).status_code
        == 409
    )
    assert a.post(url, json=dict(expected="new", status="cancelled")).status_code == 409
    assert (
        a.post(url, json=dict(expected="new", status="processing")).status_code == 200
    )
    assert (
        a.post(url, json=dict(expected="processing", status="ready")).status_code == 200
    )
    assert (
        a.post(url, json=dict(expected="ready", status="completed")).status_code == 422
    )
    assert (
        a.post(
            url,
            json=dict(
                expected="ready", status="completed", pickup=shop.body["token"][-10:]
            ),
        ).status_code
        == 200
    )
    assert a.get("/v1/shop/manage").json()["paid"] == 0
    with shop.sessions() as db:
        assert db.query(History).filter_by(status="new").count() == 1
        assert db.get(Product, 1).stock == 28
        assert db.get(Payment, oid).token is None
        assert all(p.token not in str(e.detail) for e in db.query(Event))


@pytest.mark.parametrize(
    "mode",
    [
        "currency",
        "basketId",
        "conversationId",
        "price",
        "paidPrice",
        "token",
        "malformed",
        "approval",
        "signature",
        "network",
    ],
)
def test_unverified_stays_pending_and_manual_recovery(shop, mode):
    shop.start()
    shop.provider.mode = mode
    shop.notify()
    assert shop.track()["status"] == "awaiting"
    shop.provider.mode = ""
    result = shop.customer.post(
        "/v1/shop/iyzico/check", json={"token": shop.body["token"]}
    ).json()
    assert result["status"] == "new"


@pytest.mark.parametrize("mode", ["url", "init", "timeout", "failed", "expired"])
def test_release_once(shop, mode):
    shop.provider.mode = mode
    oid = shop.start()["id"]
    if mode == "expired":
        with shop.sessions() as db:
            db.get(Payment, oid).expires = now() - 1
            db.commit()
        sweep(shop.sessions)
        sweep(shop.sessions)
    if mode in ("failed", "expired"):
        shop.notify()
        shop.notify()
    assert shop.start()["status"] == "cancelled"
    with shop.sessions() as db:
        assert db.get(Product, 1).stock == 30
        assert db.query(History).filter_by(status="cancelled").count() == 1


def test_callback_does_not_relax_other_endpoints(shop):
    c = shop.callback
    assert c.post("/v1/shop/order", json=shop.body).status_code == 403
    assert c.post(CALLBACK, json={"status": "success"}).status_code == 415
    assert c.post(CALLBACK, data={"token": "bad"}).status_code == 400
    assert (
        c.post(
            CALLBACK, data={"token": "a" * 30}, headers={"host": "example.org"}
        ).status_code
        == 403
    )
    assert c.post(CALLBACK, data={"token": "a" * 30}).status_code == 404
    assert c.post(CALLBACK, data={"token": "a" * 9000}).status_code == 413
    assert not shop.provider.calls


def test_no_reuse_of_payment_id(shop):
    shop.start()
    shop.notify()
    shop.provider.token = secrets.token_hex(24)
    shop.body = {**basket(shop), "method": "iyzico_test"}
    shop.start()
    shop.notify()
    assert shop.track()["status"] == "awaiting"


def test_restore_closes_payment_only_in_restored_copy(shop, tmp_path):
    from app.product.backup import copy_verified, restore
    from app.product.store import Installation, connect

    engine = shop.sessions.kw["bind"]
    if engine.dialect.name != "sqlite":
        pytest.skip("SQLite file backup")
    oid = shop.start()["id"]
    backup = tmp_path / "test-backup.db"
    dest = tmp_path / "test-restore.db"
    copy_verified(engine.url.database, backup)
    restore(backup, dest)
    restored = connect("sqlite:///" + dest.as_posix())
    try:
        with restored() as db:
            assert db.get(Payment, oid).state == "expired"
            assert (
                db.get(Payment, oid).page is None and db.get(Payment, oid).token is None
            )
            assert db.get(Product, 1).stock == 30
            assert not db.get(Installation, 1).shop_open
        assert shop.track()["status"] == "awaiting"
        with shop.sessions() as db:
            assert db.get(Product, 1).stock == 28
    finally:
        restored.kw["bind"].dispose()


def test_reopening_does_not_restart_checkout(shop):
    first = shop.start()
    app = create_app(shop.sessions, Orders("kiyi"), sandbox=shop.provider.client)
    client = TestClient(
        app, base_url="http://127.0.0.1:8765", headers={"X-AgentGate": "1"}
    )
    assert client.post("/v1/shop/order", json=shop.body).json() == first
    assert client.post(CALLBACK, data={"token": shop.provider.token}).status_code == 200
    assert shop.track()["payment"]["state"] == "paid"
    assert shop.provider.calls == [INIT, DETAIL]


def test_duplicate_provider_token_does_not_bind_two_orders(shop):
    shop.start()
    shop.body = {**basket(shop), "method": "iyzico_test"}
    assert shop.start()["status"] == "cancelled"
    shop.notify()
    with shop.sessions() as db:
        assert db.get(Product, 1).stock == 28
        assert db.query(Payment).filter_by(state="paid").count() == 1
