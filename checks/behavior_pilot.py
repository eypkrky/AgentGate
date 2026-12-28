"""Collect a finite real Gemma/MCP run on disposable files. Never open workspace.db."""

import argparse
import asyncio
import json
import secrets
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from app.product.behavior import FEATURES
from app.product.store import Job
from checks.agent_live import (
    disposable_gate,
    isolate_environment,
    local_model,
    require,
)
from examples.agent_host import available, call, choose, connect_agent

TASKS = Path(__file__).with_name("pilot_tasks.json")
ROOT = Path(".local/behavior-pilot")
READ = "files.read"
UPDATE = "files.update"
SKIP = "none"


def tasks():
    groups = json.loads(TASKS.read_bytes())
    return [
        {f"T{i:02}-{j:02}": task for j, task in enumerate(group, 1)}
        for i, group in enumerate(groups, 1)
    ]


def catalog_hash():
    return sha256(TASKS.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def project(job, result, actor, assignment, action):
    """Only copy pre-decision counts and categorical outcomes from the matched job."""
    require(job is not None and result.get("request") == job.id, "Unknown request")
    require(
        job.agent == actor
        and job.assignment == assignment
        and job.risk["tool"] == action
        and job.risk["channel"] == "external"
        and job.decision == result.get("decision")
        and job.stage == result.get("stage")
        and job.label is None,
        "Gateway record mismatch",
    )
    require(
        (action, job.decision, job.stage)
        in {
            (READ, "ALLOW", "SUCCESS"),
            (READ, "MONITOR", "SUCCESS"),
            (UPDATE, "APPROVAL", "WAITING"),
        },
        "Unexpected lab outcome. No approval or execution attempted.",
    )
    counters = {key: job.features.get(key) for key in FEATURES}
    require(
        all(type(n) is int and 0 <= n <= 1001 for n in counters.values()),
        "Invalid count",
    )
    return {
        "action": action,
        "features": counters,
        "decision": job.decision,
        "stage": job.stage,
    }


async def observe(group, path, sessions, accounts):
    credentials, grants, _, _ = accounts
    group_id = secrets.token_hex(8)
    seen = set()
    events = []
    logins = set()
    async with connect_agent(*credentials) as session:
        tools = await available(session)
        require(
            len(tools) == 2 and {k.split()[0] for k in tools} == {READ, UPDATE},
            "Unexpected tool set",
        )
        for case, task in group.items():
            selected = await asyncio.to_thread(choose, task, list(tools))
            row = {"id": secrets.token_hex(8), "session": group_id, "case": case}
            if selected is None:
                row.update(action=SKIP, features=None, decision=None, stage=None)
            else:
                require(selected in tools, "Unlisted tool")
                action = selected.split()[0]
                # Model selects an intent. The harness owns all arguments.
                args = {} if action == READ else {"text": "Yeni taslak"}
                result = await call(session, tools[selected], args)
                key = result.get("request")
                require(key and key not in seen, "Missing or repeated request ID")
                with sessions() as db:
                    job = db.get(Job, key)
                    row.update(
                        project(job, result, credentials[0], grants[action], action)
                    )
                    logins.add(job.session)
                seen.add(key)
                if action == READ:
                    require(
                        result["result"]["text"] == "Taslak", "Unexpected file content"
                    )
            require(path.read_bytes() == b"Taslak", "Fixture modified")
            events.append(row)
    with sessions() as db:
        require(
            len(logins) <= 1 and db.query(Job).count() == len(seen),
            "Session reconciliation failed",
        )
    return events


def collect(output, groups):
    output.mkdir(exist_ok=False, parents=True)
    started = datetime.now(UTC)
    isolate_environment()
    events = []
    with local_model(require_new=True) as model:
        for i, group in enumerate(groups, 1):
            with disposable_gate() as (path, sessions, accounts):
                batch = asyncio.run(observe(group, path, sessions, accounts))
            events.extend(batch)
            print(
                f"Session {i}/{len(groups)} verified. Decisions: {len(events)}",
                flush=True,
            )
    require(len({r["id"] for r in events}) == len(events), "Repeated event")
    require(len({r["session"] for r in events}) == len(groups), "Repeated session")
    record = {
        "schema": "agentgate-pilot-v1",
        "source": "gemma_mcp_lab",
        "study": secrets.token_hex(12),
        "model": "gemma-4-12b-IQ4_XS (modified)"
        if model.lower() == "gemma-4-12b-abliterated-iq4_xs.gguf"
        else "gemma",
        "started": started.isoformat(timespec="seconds"),
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "catalog": catalog_hash(),
        "events": events,
    }
    pending = output / "observations.partial"
    pending.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )
    pending.replace(output / "observations.json")
    print("Verified pilot:", output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sessions", type=int, choices=range(1, len(tasks()) + 1), default=len(tasks())
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / datetime.now(UTC).strftime("lab-%Y%m%d-%H%M%S"),
    )
    args = parser.parse_args()
    collect(args.output, tasks()[: args.sessions])


if __name__ == "__main__":
    main()
