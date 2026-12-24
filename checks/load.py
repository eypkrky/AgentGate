"""Bounded performance regression test on a fresh, disposable PostgreSQL schema."""

import json
import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import median

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, text
from sqlalchemy.orm import sessionmaker

from app.product.security import hash_api_key
from app.product.auth import bootstrap
from app.product.main import create_app
from app.product.store import Assignment, Job, Login, User, Worker, migrate, now


class LocalSource:
    store = "load-test"
    mode = "in-process"

    @staticmethod
    def fetch(order_id):
        return "İşleniyor"


def run(sessions):
    actors = []
    with sessions() as db:
        bootstrap(db, "load-test", "loadtest", secrets.token_urlsafe(24))
        for i in range(10):
            user = User(name=f"test{i}", role="support")
            db.add(user)
            db.flush()
            worker = Worker(name=f"worker{i}", owner=user.id, expiry=now() + 3600)
            task = Assignment(
                user=user.id, store="load-test", order_id=i + 1, expiry=now() + 3600
            )
            token = secrets.token_urlsafe(32)
            session = Login(
                digest=hash_api_key(token), user=user.id, expiry=now() + 3600
            )
            db.add_all([worker, task, session])
            db.flush()
            actors.append((user.id, worker.id, task.id, session.session, token))
        db.commit()
        past = now() - 1200
        for offset in range(0, 100000, 2000):
            data = []
            for i in range(offset, offset + 2000):
                user, agent, task, sid, _ = actors[i % 10]
                data.append(
                    dict(
                        user=user,
                        agent=agent,
                        assignment=task,
                        session=sid,
                        target=str(i),
                        generation=1,
                        created=past - i,
                        updated=past - i,
                        policy=1,
                        request_key=str(i),
                        signature="load",
                        decision="ALLOW",
                        stage="SUCCESS",
                        code="PERMITTED",
                    )
                )
            db.execute(insert(Job), data)
        db.commit()
        # Newly populated disposable schemas have no statistics until autovacuum.
        db.execute(text("ANALYZE jobs"))
        db.commit()
    app = create_app(sessions, LocalSource())

    def worker(actor):
        _, agent, task, _, token = actor
        samples = []
        for _ in range(12):
            start = time.perf_counter()
            res = client.post(
                "/v1/requests",
                json={"agent": agent, "assignment": task},
                headers={
                    "X-AgentGate": "1",
                    "Cookie": "ag_session=" + token,
                    "Idempotency-Key": secrets.token_hex(16),
                },
            )
            samples.append(
                (
                    res.status_code,
                    (time.perf_counter() - start) * 1000,
                    float(res.headers["Server-Timing"].split("=")[1]),
                )
            )
        return samples

    # One server lifecycle, ten independent credentials. Don't start ten concurrent
    # recovery workers against one database while the sample is running.
    with (
        TestClient(app, base_url="http://127.0.0.1:8765") as client,
        ThreadPoolExecutor(max_workers=10) as pool,
    ):
        samples = [item for batch in pool.map(worker, actors) for item in batch]
    if any(s[0] != 200 for s in samples):
        raise RuntimeError("Some requests were not served.")
    latencies = sorted(item[1] for item in samples)
    print(
        json.dumps(
            {
                "calls": len(samples),
                "errors": sum(s[0] != 200 for s in samples),
                "p50_ms": round(median(latencies), 1),
                "p95_ms": round(latencies[113], 1),
                "decision_p95_ms": sorted(item[2] for item in samples)[113],
            }
        )
    )


if __name__ == "__main__":
    url = os.environ["AGENTGATE_TEST_POSTGRES"]
    root = create_engine(url)
    schema = "load_" + secrets.token_hex(10)
    with root.begin() as c:
        c.execute(text("CREATE SCHEMA " + schema))
    engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    try:
        migrate(engine)
        run(sessionmaker(engine, expire_on_commit=False))
    finally:
        engine.dispose()
        with root.begin() as c:
            c.execute(text("DROP SCHEMA " + schema + " CASCADE"))
        root.dispose()
