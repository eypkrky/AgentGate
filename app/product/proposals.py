"""Short-lived, immutable input for a single reviewed operation in the local process."""

import json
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


@dataclass(frozen=True)
class JsonProposal(Proposal):
    """Immutable validated arguments for a reviewed proxy/external tool call."""

    arguments: dict = field(repr=False)

    @property
    def payload(self):
        return json.dumps(
            self.arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")

    def preview(self):
        return {
            "id": self.id,
            "kind": "arguments",
            "text": json.dumps(self.arguments, ensure_ascii=False, indent=2),
            "bytes": len(self.payload),
        }


class Proposals:
    """Read only through the job's authorization checks. No disk or database copies."""

    MAX_TOTAL = 128
    MAX_PER_USER = 16
    MAX_PER_AGENT = 8

    def __init__(self):
        self._lock = Lock()
        self._pending = {}
        self._owner = None

    def is_remote(self, job):
        """The payload belongs to another live worker or a previous process."""
        return bool(job.proposal_owner and job.proposal_owner != self._owner)

    def _evict_expired(self, current: int):
        expired = [k for k, (expiry, _, _, _) in self._pending.items() if expiry <= current]
        for key in expired:
            del self._pending[key]

    def add(self, job, proposal):
        with self._lock:
            current = now()
            self._evict_expired(current)
            if len(self._pending) >= self.MAX_TOTAL or job.id in self._pending:
                return False
            user_count = sum(1 for _, u, _, _ in self._pending.values() if u == job.user)
            if user_count >= self.MAX_PER_USER:
                return False
            agent_count = sum(1 for _, _, a, _ in self._pending.values() if a == job.agent)
            if agent_count >= self.MAX_PER_AGENT:
                return False
            # Create the identifier after any pre-fork server startup.
            if self._owner is None:
                self._owner = secrets.token_hex(16)
            job.proposal_owner = self._owner
            self._pending[job.id] = (job.created + APPROVAL_TTL, job.user, job.agent, proposal)
            return True

    def get(self, job, *, consume=False):
        with self._lock:
            item = self._pending.get(job.id)
            if not item:
                return None
            expiry, _, _, proposal = item
            current = now()
            if consume or expiry <= current:
                del self._pending[job.id]
            return proposal if expiry > current else None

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
