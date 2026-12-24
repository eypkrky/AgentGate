"""Mark stale jobs without repeating a remote request or deleting audit evidence."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from sqlalchemy.exc import SQLAlchemyError

from .store import Job, audit, lock, now


def expire(db, t):
    for job in db.query(Job).filter(
        Job.stage.in_(("PLANNING", "RUNNING", "READY", "WAITING")),
        Job.created <= t - 300,
    ):
        job.stage = "UNKNOWN" if job.stage == "RUNNING" else "EXPIRED"
        job.updated = t
        if job.review == "PENDING":
            job.review = "EXPIRED"
        audit(db, "system", job.stage, job.id)


def sweep(sessions):
    with sessions() as db:
        lock(db)
        from .insights import generate_daily
        from .payments import expire_payments

        t = now()
        expire(db, t)
        expire_payments(db, t)
        generate_daily(db, t)
        db.commit()


@asynccontextmanager
async def lifespan(app):
    await asyncio.to_thread(sweep, app.state.sessions)

    async def reconcile():
        while True:
            await asyncio.sleep(60)
            try:
                await asyncio.to_thread(sweep, app.state.sessions)
            except SQLAlchemyError:
                logging.error(
                    "İş kontrolü ertelendi. Veritabanı bağlantısını inceleyin."
                )

    task = asyncio.create_task(reconcile())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
