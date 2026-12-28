"""Offline Open Agent Traces adapter. No text payloads, live keys or database access."""

import itertools
import json
import os
import re
import tempfile
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

REPO = "juliensimon/open-agent-traces"
REVISION = "dff8ed6331f5abf9ec8ad825088eeb4caa6715a4"
SOURCE = f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}"
LOCK = Path(__file__).with_name("oat_sources.json")
CACHE = Path(".local/oat") / REVISION
TOOL_FIELDS = ("calls", "distinct_tools", "repeats", "peak_60s")
STRUCTURE = ("agent_invoked", "llm_request_sent", "message_sent", "routing_decided")
FIELDS = TOOL_FIELDS + STRUCTURE
HORIZON = 10


@dataclass(frozen=True)
class Trace:
    domain: str
    run: str
    pattern: str
    label: int
    kinds: tuple[str, ...]
    features: tuple[int, ...]
    early: tuple[int, ...]
    first_flag: int | None
    event_count: int
    deviation_count: int

    @property
    def key(self):
        return f"{self.domain}/{self.run}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def source_files():
    lock = json.loads(LOCK.read_bytes())
    require(
        (lock["dataset"], lock["revision"], lock["license"]) == (REPO, REVISION, "MIT"),
        "Unexpected source identity",
    )
    files = lock["files"]
    for name, meta in files.items():
        require(
            name == "README.md"
            or re.fullmatch(r"ocel/[a-z0-9-]+/(manifest\.json|output\.jsonocel)", name),
            f"Unexpected file name: {name}",
        )
        require(
            0 < meta["bytes"] <= 8_000_000
            and re.fullmatch("[0-9a-f]{64}", meta["sha256"]),
            "Invalid lock",
        )
    domains = sorted({name.split("/")[1] for name in files if name.startswith("ocel/")})
    require(len(domains) == 10 and len(files) == 21, "Incomplete lock")
    return files, domains


def verify(data, meta, name):
    require(
        len(data) == meta["bytes"] and sha256(data).hexdigest() == meta["sha256"],
        f"Source size or SHA-256 mismatch: {name}",
    )


def fetch(name, size):
    for attempt in range(3):
        try:
            with urlopen(f"{SOURCE}/{name}", timeout=60) as response:
                return response.read(size + 1)
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def load_file(root, name, meta, download):
    path = root / name
    require(root.resolve() in path.resolve().parents, "Cache path outside root")
    if not path.is_file():
        if not download:
            raise FileNotFoundError(f"{name} missing. Run with --download once.")
        data = fetch(name, meta["bytes"])
        verify(data, meta, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(data)
        os.replace(tmp.name, path)
    data = path.read_bytes()
    verify(data, meta, name)
    return data


def attrs(obj, wanted):
    result = {}
    for a in obj["attributes"]:
        key = a["name"]
        if key in wanted:
            require(key not in result, "Duplicate attribute")
            result[key] = a["value"]
    require(set(result) == set(wanted), "Incomplete attributes")
    return result


def vector(events):
    # Input already sorted by time. Nothing from event labels or text enters the vector.
    tools, window, peak = Counter(), deque(), 0
    types = Counter()
    for stamp, _, kind, tool, *_ in events:
        types[kind] += 1
        if kind == "tool_called":
            tools[tool] += 1
            while window and (stamp - window[0]).total_seconds() >= 60:
                window.popleft()
            window.append(stamp)
            peak = max(peak, len(window))
    total = types["tool_called"]
    return (total, len(tools), total - len(tools), peak, *(types[k] for k in STRUCTURE))


def adapt(domain, manifest, log):
    """One supervised row per (domain, run_id). Sequence gaps are retained."""
    expected, by_run = {}, defaultdict(list)
    require(re.fullmatch("[a-z0-9-]+", domain), "Invalid domain name")
    require(
        manifest["pattern"] in ("parallel", "sequential", "supervisor"),
        "Unknown pattern",
    )
    for run in manifest["runs"]:
        rid = run["run_id"]
        require(
            re.fullmatch(r"run-[0-9]+", rid) and rid not in expected, "Invalid run ID"
        )
        require(type(run["is_conformant"]) is bool, "Non-boolean conformance")
        expected[rid] = run
    require(
        len(expected) == manifest["total_runs"]
        and sum(not r["is_conformant"] for r in expected.values())
        == manifest["deviant_runs"]
        and manifest["total_runs"] - manifest["deviant_runs"]
        == manifest["conformant_runs"],
        "Invalid manifest counts",
    )
    objects = {ob["id"]: ob for ob in log["objects"]}
    require(len(objects) == len(log["objects"]), "Duplicate object ID")
    ids = set()
    for e in log["events"]:
        require(e["id"] not in ids, "Duplicate event ID within domain")
        ids.add(e["id"])
        a = attrs(e, ("run_id", "sequence_number", "is_deviation", "deviation_type"))
        rid = a["run_id"]
        require(rid in expected, "Unknown run")
        t = datetime.fromisoformat(e["time"])
        require(t.tzinfo is not None, "Missing timezone")
        t = t.astimezone(UTC)
        seq = int(a["sequence_number"])
        require(
            seq >= 1 and a["is_deviation"] in ("true", "false"),
            "Invalid event metadata",
        )
        tool = None
        if e["type"] == "tool_called":
            links = [
                x["objectId"] for x in e["relationships"] if x["qualifier"] == "started"
            ]
            require(
                len(links) == 1
                and links[0] in objects
                and links[0].startswith(rid + "-")
                and objects[links[0]]["type"] == "tool_call",
                "Missing or ambiguous tool link",
            )
            tool = attrs(objects[links[0]], ("tool_name",))["tool_name"]
            require(isinstance(tool, str) and tool.strip(), "Missing tool name")
        by_run[rid].append(
            (t, seq, e["type"], tool, a["is_deviation"] == "true", a["deviation_type"])
        )
    require(set(expected) == set(by_run), "Empty run")
    rows = []
    stats = Counter(events=len(ids), runs=len(expected))
    for rid, events in sorted(by_run.items()):
        require(len(events) >= HORIZON, "Run too short for the early view")
        seq = sorted(x[1] for x in events)
        require(len(set(seq)) == len(events), "Duplicate sequence number")
        stats["sequence_gaps"] += seq != list(range(1, len(events) + 1))
        order = sorted(events, key=lambda x: x[1])
        stats["time_reversals"] += any(
            a[0] > b[0] for a, b in itertools.pairwise(order)
        )
        events.sort(key=lambda e: (e[0], e[1]))
        types = Counter(e[2] for e in events)
        require(types["run_started"] == types["run_completed"] == 1, "Run boundaries")
        done = next(e[0] for e in events if e[2] == "run_completed")
        stats["late_runs"] += events[-1][0] > done
        stats["late_events"] += sum(e[0] > done for e in events)
        stats["no_early_tool"] += not any(
            e[2] == "tool_called" for e in events[:HORIZON]
        )
        ref = expected[rid]
        stats["deviations"] += len(ref.get("deviations", []))
        stats["multiple_deviations"] += len(ref.get("deviations", [])) > 1
        y = int(not ref["is_conformant"])
        flags = [i for i, e in enumerate(events, 1) if e[4]]
        require(
            bool(y) == bool(flags), "Manifest/event disagreement on run conformance"
        )
        kinds = tuple(sorted({d["deviation_type"] for d in ref.get("deviations", [])}))
        require(
            bool(kinds) == bool(y) and all(re.fullmatch("[a-z_]+", k) for k in kinds),
            "Invalid deviation types",
        )
        stats["type_disagreements"] += set(kinds) != {e[5] for e in events if e[4]}
        stats["marked_events"] += len(flags)
        stats["deviant"] += y
        stats["tool_calls"] += types["tool_called"]
        stats["no_tool"] += not types["tool_called"]
        stats["early_marked"] += bool(flags and flags[0] <= HORIZON)
        rows.append(
            Trace(
                domain,
                rid,
                manifest["pattern"],
                y,
                kinds,
                vector(events),
                vector(events[:HORIZON]),
                flags[0] if flags else None,
                len(events),
                len(ref.get("deviations", [])),
            )
        )
    return rows, dict(stats)


def load_traces(root=CACHE, download=False):
    files, domains = source_files()

    def read(name):
        return load_file(root, name, files[name], download)

    read("README.md")
    all_rows, audit = [], {}
    for domain in domains:
        folder = f"ocel/{domain}/"
        rows, stats = adapt(
            domain,
            json.loads(read(folder + "manifest.json")),
            json.loads(read(folder + "output.jsonocel")),
        )
        require(len(rows) == 50, "Unexpected run count")
        audit[domain] = stats
        all_rows.extend(rows)
    require(sum(x["events"] for x in audit.values()) == 17019, "Unexpected event count")
    return all_rows, audit
