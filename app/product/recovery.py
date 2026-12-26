"""Mark stale jobs without repeating a remote request or deleting audit evidence."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from sqlalchemy.exc import SQLAlchemyError

from .proposals import APPROVAL_TTL
from .store import Job, audit, lock, now


def expire(db, t):
    for job in db.query(Job).filter(
        Job.stage.in_(("PLANNING", "RUNNING", "READY", "WAITING")),
        Job.created <= t - APPROVAL_TTL,
    ):
        job.stage = "UNKNOWN" if job.stage == "RUNNING" else "EXPIRED"
        job.updated = t
        if job.review == "PENDING":
            job.review = "EXPIRED"
        audit(db, "system", job.stage, job.id)


def sweep(sessions, proposals=None, startup_registry=None, app_state=None, *, periodic=False):
    with sessions() as db:
        config = lock(db)
        if startup_registry is not None:
            from .admin import reconcile_restores
            from .version_api import reconcile_versions

            if not periodic:
                reconcile_restores(db, config, startup_registry)
            reconcile_versions(db, config, startup_registry, proposals, stale_only=periodic)
        if app_state is not None:
            from .ml_ops import restore_model

            restore_model(app_state, db)
        from .insights import generate_daily

        t = now()
        expire(db, t)
        if proposals is not None:
            for job in db.query(Job).filter(Job.stage.in_(("WAITING", "READY"))):
                if proposals.is_remote(job):
                    continue
                if (job.risk or {}).get("write") and not proposals.get(job):
                    job.stage, job.code, job.updated = "CANCELLED", "PROPOSAL_LOST", t
                    job.review = "CANCELLED"
                    audit(db, "system", job.stage, job.id, code=job.code)
            proposals.sweep(db)
        generate_daily(db, t)
        db.commit()


@asynccontextmanager
async def lifespan(app):
    await asyncio.to_thread(
        sweep,
        app.state.sessions,
        app.state.proposals,
        app.state.registry,
        app.state,
    )

    async def reconcile():
        while True:
            await asyncio.sleep(60)
            try:
                await asyncio.to_thread(
                    sweep, app.state.sessions, app.state.proposals,
                    app.state.registry, periodic=True,
                )
            except SQLAlchemyError:
                logging.error(
                    "İş kontrolü ertelendi. Veritabanı bağlantısını inceleyin."
                )

    watch = getattr(app.state, "agent_watch", None)
    tasks = []
    if watch is not None:
        await asyncio.to_thread(watch.sample)
        tasks.append(asyncio.create_task(watch.run()))
    tasks.append(asyncio.create_task(reconcile()))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task
