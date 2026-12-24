"""Short-lived, immutable input for a single reviewed operation in the local process."""

import secrets
from contextlib import nullcontext
from dataclasses import dataclass, field
from threading import Lock

from .store import now

APPROVAL_TTL = 300


@dataclass(frozen=True)
class Proposal:
    text: str = field(repr=False)
    id: str = field(default_factory=lambda: secrets.token_hex(16), init=False)

    @property
    def payload(self):
        return self.text.encode("utf-8")

    def preview(self):
        return {
            "id": self.id,
            "text": self.text,
            "bytes": len(self.payload),
        }

    def reserve(self, db, job):
        """Optionally record recovery metadata before committing RUNNING."""

    def stage(self, db, job):
        """Prepare durable copies inside the exclusive write section."""
        return nullcontext()

    def finish(self, db, job, success):
        """Finalize any reserved recovery record together with the job."""


class Proposals:
    """Read only through the job's authorization checks. No disk or database copies."""

    def __init__(self):
        self._lock = Lock()
        self._pending = {}

    def add(self, job, proposal):
        with self._lock:
            if len(self._pending) >= 128 or job.id in self._pending:
                return False
            self._pending[job.id] = (job.created + APPROVAL_TTL, proposal)
            return True

    def get(self, job, *, consume=False):
        with self._lock:
            item = self._pending.get(job.id)
            if not item:
                return None
            expiry, proposal = item
            if consume or expiry <= now():
                del self._pending[job.id]
            return proposal if expiry > now() else None

    def discard(self, job_id):
        with self._lock:
            self._pending.pop(job_id, None)

    def sweep(self, db):
        from .store import Job

        with self._lock:
            keys = list(self._pending)
        if keys:
            active = {
                row.id
                for row in db.query(Job.id).filter(
                    Job.id.in_(keys), Job.stage.in_(("WAITING", "READY", "RUNNING"))
                )
            }
            for job_id in set(keys) - active:
                self.discard(job_id)
