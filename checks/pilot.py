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
    ip_seq = 1

    def browser():
        nonlocal ip_seq
        ip = f"10.0.0.{(ip_seq % 250) + 1}"
        ip_seq += 1
        client = TestClient(
            app,
            base_url="http://127.0.0.1:8765",
            client=(ip, 50000),
            headers={"X-AgentGate": "1"},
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
    order_seq = 1
    for i in range(4):
        uid = invite(f"staff{i}", "support")
        agents.append(post(admin, "agents", dict(owner=uid, name=f"Pilot {i}"))["id"])
        refs = []
        for _ in range(4):
            oid = order_seq
            order_seq += 1
            ref = post(admin, "assignments", dict(user=uid, order_id=oid))
            refs.append((ref["id"], oid))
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
        "assignments": [
            (a.id, a.order_id, a.active)
            for a in db.query(Assignment).order_by(Assignment.id)
        ],
        "jobs": [
            (j.id, j.stage, j.label, j.decision) for j in db.query(Job).order_by(Job.id)
        ],
    }


def main():
    with tempfile.TemporaryDirectory(prefix="agentgate-pilot-") as tmp, ExitStack() as stack:
        orders_file = Path(tmp) / "orders.csv"
        orders_file.write_text(
            "id,status\n" + "".join(f"{i},processing\n" for i in range(1, 17)),
            encoding="utf-8",
        )
        orders_source = Orders("pilot", file=str(orders_file))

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
            bootstrap(db, "pilot", "manager", password)
        app = create_app(sessions, orders_source)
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
        restarted = create_app(recovered, orders_source)
        with recovered() as db:
            restored_jobs = [
                (j.id, j.stage, j.label, j.decision)
                for j in db.query(Job).order_by(Job.id)
            ]
            require(restored_jobs == before["jobs"], "Restore mismatch")
            config = db.get(Installation, 1)
            require(config.paused, "Restore not paused")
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
            decisions=dict(counts),
            orders=16,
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
