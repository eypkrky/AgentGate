"""Repeatable local API drill. Independent scripted labels, no production data."""

import json
import random
import secrets
import tempfile
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from fastapi.testclient import TestClient

from app.product.auth import bootstrap
from app.product.backup import copy_verified, restore
from app.product.experiment import reviewed
from app.product.main import create_app
from app.product.shop import History, Product, Purchase
from app.product.source import Orders
from app.product.store import (
    Assignment,
    Installation,
    Job,
    Login,
    Worker,
    connect,
    migrate,
)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def post(client, path, body=None, *, statuses=(200,), headers=None):
    response = client.post("/v1/" + path, json=body, headers=headers)
    require(response.status_code in statuses, f"{path} HTTP {response.status_code}")
    return response.json()


def drill(app, password, stack):
    def browser():
        client = TestClient(
            app, base_url="http://127.0.0.1:8765", headers={"X-AgentGate": "1"}
        )
        stack.callback(client.close)
        return client

    def login(name):
        c = browser()
        post(c, "login", dict(name=name, password=password))
        return c

    admin = login("manager")
    customer = browser()

    def invite(name, role):
        invitation = post(admin, "users", dict(name=name, role=role))
        post(
            customer,
            "activate",
            dict(name=name, password=password, token=invitation["token"]),
        )
        return invitation["id"]

    invite("reviewer", "reviewer")
    invite("auditor", "auditor")
    reviewer = login("reviewer")
    auditor = login("auditor")
    agents = []
    assignments = []
    for i in range(4):
        uid = invite(f"staff{i}", "support")
        agents.append(post(admin, "agents", dict(owner=uid, name=f"Pilot {i}"))["id"])
        refs = []
        for j in range(4):
            p = customer.get("/v1/shop/catalog").json()[(i + j) % 6]
            item = dict(
                product=p["id"], price=p["price"], version=p["version"], quantity=1
            )
            order = post(
                customer, "shop/order", dict(lines=[item], token=secrets.token_hex(32))
            )
            ref = post(admin, "assignments", dict(user=uid, order_id=order["id"]))
            refs.append((ref["id"], order["id"]))
        assignments.append(refs)
    post(
        admin,
        "policies/publish",
        dict(version=1, monitor_at=2, review_at=4, max_orders=6, max_calls=60),
    )
    order_of_tasks = random.Random(421)
    counts = Counter()
    for n in range(20):
        if n == 15:
            time.sleep(1.05)  # Separate future sessions even at one-second resolution.
        i = n % 4
        client = login(f"staff{i}")
        tasks = [(ref, oid, "EXPECTED") for ref, oid in assignments[i]]
        tasks.extend((ref, oid, "REVIEW") for ref, oid in assignments[(i + 1) % 4][:2])
        order_of_tasks.shuffle(tasks)
        for ref, oid, label in tasks:
            body = post(
                client,
                "requests",
                dict(assignment=ref, agent=agents[i]),
                statuses=(200, 202, 403),
                headers={"Idempotency-Key": secrets.token_hex(16)},
            )
            job = body["id"]
            counts[body["decision"]] += 1
            if label == "REVIEW":
                require(
                    body["stage"] == "BLOCKED" and "result" not in body,
                    "Unexpected foreign access",
                )
            else:
                if body["stage"] == "WAITING":
                    post(
                        reviewer,
                        f"reviews/{job}/decision",
                        dict(approve=True, version=2, reason="VERIFIED"),
                    )
                    body = post(client, f"requests/{job}/execute")
                require(
                    body.get("result", {}).get("id") == oid, "Missing authorized order"
                )
            post(auditor, f"requests/{job}/label", dict(label=label))
    return counts, admin.cookies


def snapshot(db):
    return {
        "orders": [
            (o.id, o.status, o.lines, o.total)
            for o in db.query(Purchase).order_by(Purchase.id)
        ],
        "history": [
            (e.purchase, e.status) for e in db.query(History).order_by(History.id)
        ],
        "stock": [
            (p.id, p.stock, p.version) for p in db.query(Product).order_by(Product.id)
        ],
        "jobs": [
            (j.id, j.stage, j.label, j.decision) for j in db.query(Job).order_by(Job.id)
        ],
    }


def main():
    with tempfile.TemporaryDirectory(prefix="kiyi-pilot-") as tmp, ExitStack() as stack:

        def database(path):
            factory = connect("sqlite:///" + path.as_posix())
            stack.callback(factory.kw["bind"].dispose)
            return factory

        source, backup, dest = [
            Path(tmp) / n for n in ("source.db", "backup.db", "restore.db")
        ]
        sessions = database(source)
        migrate(sessions.kw["bind"])
        password = secrets.token_urlsafe(24)
        with sessions() as db:
            bootstrap(db, "kiyi", "manager", password)
        app = create_app(sessions, Orders("kiyi"))
        counts, cookies = drill(app, password, stack)
        with sessions() as db:
            rows = reviewed(db)
            before = snapshot(db)
            require(
                len(rows) == 120 and len({r.session for r in rows}) == 20,
                "Incomplete drill",
            )
            require(
                counts["BLOCK"] == 40 and counts["APPROVAL"] > 0,
                "Review coverage missing",
            )
            require(db.query(Login).count() > 0, "No active session")
        copy_verified(source, backup)
        restore(backup, dest)
        recovered = database(dest)
        restarted = create_app(recovered, Orders("kiyi"))
        with recovered() as db:
            require(snapshot(db) == before, "Restore mismatch")
            config = db.get(Installation, 1)
            require(config.paused and not config.shop_open, "Restore not paused")
            require(
                not db.query(Login).count()
                and not db.query(Worker).filter_by(active=True).count()
                and not db.query(Assignment).filter_by(active=True).count(),
                "Stale permission",
            )
        with TestClient(
            restarted, base_url="http://127.0.0.1:8765", cookies=cookies
        ) as old:
            require(old.get("/v1/state").status_code == 401, "Old session accepted")
        output = dict(
            source="scripted_api",
            support_accounts=4,
            sessions=20,
            requests=len(rows),
            decisions=counts,
            orders=len(before["orders"]),
            remaining_stock=sum(p[1] for p in before["stock"]),
            restore_verified=True,
            old_session_rejected=True,
        )
        try:
            import sklearn  # noqa: F401
        except ImportError:
            output["experiment"] = "optional requirements-ml.txt"
        else:
            from app.product.experiment import evaluate

            output["experiment"] = evaluate(rows, "scripted_api")[0]
        print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
