import secrets
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from test_workspace import env as env

from app.product.main import create_app
from app.product.shop import Purchase, bind
from app.product.source import Orders
from app.product.store import Installation


@pytest.fixture
def store(env):
    with env.sessions() as db:
        db.get(Installation, 1).store = "kiyi"
        db.commit()
    env.app = create_app(env.sessions, Orders("kiyi"), env.planner)

    def enter(client):
        return TestClient(
            env.app,
            base_url="http://127.0.0.1:8765",
            headers={"X-AgentGate": "1"},
            cookies=client.cookies,
        )

    env.admin = enter(env.admin)
    env.staff = enter(env.staff)
    env.customer = enter(env.browser())
    env.enter = enter
    return env


def basket(store, quantity=1):
    products = store.customer.get("/v1/shop/catalog").json()
    p = products[0]
    return {
        "token": secrets.token_hex(32),
        "lines": [
            dict(
                product=p["id"],
                price=p["price"],
                quantity=quantity,
                version=p["version"],
            )
        ],
    }


def test_order_to_assignment_to_delivery(store):
    c = store.customer
    a = store.admin
    assert c.get("/shop/").status_code == 200
    assert c.get("/v1/shop/manage").status_code == 401
    assert store.staff.get("/v1/shop/manage").status_code == 403
    body = basket(store, 2)
    order = c.post("/v1/shop/order", json=body).json()
    oid = order["id"]
    assert order["total"] == body["lines"][0]["price"] * 2
    assert body["token"] not in str(order)
    assert c.post("/v1/shop/order", json=body).json()["id"] == oid
    assert c.get("/v1/shop/catalog").json()[0]["stock"] == 28
    assert (
        a.post(
            "/v1/assignments", json={"user": store.uid, "order_id": 9999}
        ).status_code
        == 404
    )
    ref = a.post("/v1/assignments", json={"user": store.uid, "order_id": oid}).json()[
        "id"
    ]
    assert (
        store.run(assignment=ref, client=store.staff).json()["result"]["status"]
        == "Sipariş alındı"
    )
    route = f"/v1/shop/orders/{oid}"
    assert (
        store.staff.post(
            route, json={"status": "processing", "expected": "new"}
        ).status_code
        == 403
    )
    for current, nxt in (("new", "processing"), ("processing", "ready")):
        data = {"status": nxt, "expected": current}
        assert a.post(route, json=data).status_code == 200
        assert a.post(route, json=data).status_code == 409
    assert c.post("/v1/shop/cancel", json={"token": body["token"]}).status_code == 409
    res = store.run("Sipariş durumu", assignment=ref, client=store.staff).json()[
        "result"
    ]
    assert (
        set(res) == {"id", "status", "source", "checked"}
        and res["status"] == "Teslime hazır"
    )
    finish = {"status": "completed", "expected": "ready", "pickup": body["token"][-10:]}
    assert a.post(route, json=finish).status_code == 422
    assert (
        a.post(route, json={**finish, "pickup": "wrong", "collected": True}).status_code
        == 422
    )
    assert a.post(route, json={**finish, "collected": True}).status_code == 200
    assert (
        c.post("/v1/shop/track", json={"token": secrets.token_hex(32)}).status_code
        == 404
    )
    tracked = c.post("/v1/shop/track", json={"token": body["token"]}).json()
    assert tracked["status"] == "completed" and len(tracked["history"]) == 4
    assert a.get("/v1/shop/manage").json()["paid"] == order["total"]
    assert bind(store.sessions).fetch(oid) == "Teslim edildi"


def test_atomic_cancel_and_replay(store):
    c = store.customer
    body = basket(store)
    line = body["lines"][0]
    bad = [line, {**line, "product": 54321}]
    assert c.post("/v1/shop/order", json={**body, "lines": bad}).status_code == 409
    assert c.get("/v1/shop/catalog").json()[0]["stock"] == 30
    assert (
        c.post("/v1/shop/order", json={**body, "lines": [line, line]}).status_code
        == 422
    )
    assert (
        c.post(
            "/v1/shop/order", json={**body, "lines": [{**line, "price": 1}]}
        ).status_code
        == 409
    )
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(
                lambda _: c.post("/v1/shop/order", json=body).json()["id"], range(2)
            )
        )
    assert results[0] == results[1]
    assert (
        c.post(
            "/v1/shop/order", json={**body, "lines": [{**line, "quantity": 3}]}
        ).status_code
        == 409
    )
    with ThreadPoolExecutor(2) as pool:
        codes = list(
            pool.map(
                lambda _: (
                    c.post("/v1/shop/cancel", json={"token": body["token"]}).status_code
                ),
                range(2),
            )
        )
    assert sorted(codes) == [200, 409]
    assert c.get("/v1/shop/catalog").json()[0]["stock"] == 30


def test_last_package_and_stale_update(store):
    c = store.customer
    before = basket(store)
    p = c.get("/v1/shop/catalog").json()[0]
    path = "/v1/shop/products/" + str(p.pop("id"))
    p.update(stock=1, price=12000)
    assert store.admin.post(path, json=p).status_code == 200
    assert c.post("/v1/shop/order", json=before).status_code == 409
    requests = [basket(store), basket(store)]
    with ThreadPoolExecutor(2) as pool:
        codes = list(
            pool.map(lambda b: c.post("/v1/shop/order", json=b).status_code, requests)
        )
    assert sorted(codes) == [200, 409]
    assert c.get("/v1/shop/catalog").json()[0]["stock"] == 0
    assert store.admin.post(path, json=p).status_code == 409
    with store.sessions() as db:
        assert db.query(Purchase).count() == 1


def test_shop_is_isolated(env):
    assert env.browser().get("/v1/shop/catalog").status_code == 404
    assert env.admin.get("/shop/").status_code == 404


def test_closed_counter_allows_only_existing_receipts(store):
    c = store.customer
    body = basket(store)
    order = c.post("/v1/shop/order", json=body).json()
    path = "/v1/shop/availability"
    assert c.post(path + "?accepting=false", json={}).status_code == 401
    assert store.admin.post(path + "?accepting=false", json={}).json() == {
        "accepting": False
    }
    assert c.get(path).json() == {"accepting": False}
    assert c.post("/v1/shop/order", json=basket(store)).status_code == 409
    assert c.post("/v1/shop/order", json=body).json()["id"] == order["id"]
    assert c.post("/v1/shop/track", json={"token": body["token"]}).status_code == 200
    assert store.admin.post(path + "?accepting=true", json={}).status_code == 200
    assert c.post("/v1/shop/order", json=basket(store)).status_code == 200


def test_shop_backup_quarantine(store, tmp_path):
    if store.engine.dialect.name != "sqlite":
        pytest.skip("SQLite shop file restore")
    from app.product.backup import copy_verified, restore
    from app.product.store import Worker, connect

    c = store.customer
    order = c.post("/v1/shop/order", json=basket(store)).json()
    source = tmp_path / "fresh.db"
    copy_verified(source, tmp_path / "copy.db")
    restore(tmp_path / "copy.db", tmp_path / "checked.db")
    sessions = connect("sqlite:///" + (tmp_path / "checked.db").as_posix())
    try:
        with sessions() as db:
            config = db.get(Installation, 1)
            assert config.paused and not config.shop_open
            assert db.get(Purchase, order["id"]).total == order["total"]
            assert not db.query(Worker).filter_by(active=True).count()
        assert bind(sessions).fetch(order["id"]) == "Sipariş alındı"
    finally:
        sessions.kw["bind"].dispose()


def test_kiyi_review_follows_current_order_status(store):
    # The second distinct order must await a separate human, even if a model proposes it.
    c = store.customer
    a = store.admin
    from test_workspace import PASS

    invited = a.post("/v1/users", json={"name": "leadkiyi", "role": "reviewer"}).json()
    lead = store.enter(store.browser())
    credentials = {"name": "leadkiyi", "password": PASS}
    assert (
        lead.post(
            "/v1/activate", json={**credentials, "token": invited["token"]}
        ).status_code
        == 200
    )
    assert lead.post("/v1/login", json=credentials).status_code == 200
    limits = dict(version=1, monitor_at=1, review_at=2, max_orders=4, max_calls=12)
    assert a.post("/v1/policies/publish", json=limits).status_code == 200
    jobs = []
    for _ in range(2):
        order = c.post("/v1/shop/order", json=basket(store)).json()
        ref = a.post(
            "/v1/assignments", json={"user": store.uid, "order_id": order["id"]}
        ).json()["id"]
        jobs.append(
            store.run(
                "sipariş hangi aşamada", assignment=ref, client=store.staff
            ).json()
        )
    assert jobs[0]["decision"] == "MONITOR"
    assert jobs[1]["stage"] == "WAITING" and "result" not in jobs[1]
    path = "/v1/reviews/" + jobs[1]["id"]
    assert a.post(path + "/assign", json={"reviewer": invited["id"]}).status_code == 200
    assert (
        lead.post(
            path + "/decision",
            json={"version": 2, "approve": True, "reason": "VERIFIED"},
        ).status_code
        == 200
    )
    assert (
        a.post(
            "/v1/shop/orders/" + str(order["id"]),
            json={"expected": "new", "status": "processing"},
        ).status_code
        == 200
    )
    result = store.staff.post("/v1/requests/" + jobs[1]["id"] + "/execute").json()
    assert result["result"]["status"] == "Hazırlanıyor"
    assert "lines" not in result["result"]
