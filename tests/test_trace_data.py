from copy import deepcopy
from hashlib import sha256

import pytest

from checks import trace_data as data


def sample():
    meta = {
        "total_runs": 1,
        "pattern": "parallel",
        "runs": [{"run_id": "run-0000", "is_conformant": True}],
        "conformant_runs": 1,
        "deviant_runs": 0,
    }
    objs = []
    evs = []
    for i in range(12):
        kind = {
            0: "run_started",
            1: "tool_called",
            2: "tool_returned",
            3: "tool_called",
            4: "tool_returned",
            11: "run_completed",
        }.get(i, "llm_request_sent")
        rels = []
        if kind == "tool_called":
            oid = f"run-0000-tool-{i}"
            objs.append(
                {
                    "id": oid,
                    "type": "tool_call",
                    "attributes": [
                        {"name": "tool_name", "value": "abc"},
                        {"name": "tool_output", "value": "DO NOT EXPORT"},
                    ],
                }
            )
            rels = [{"qualifier": "started", "objectId": oid}]
        evs.append(
            {
                "id": str(i),
                "time": f"2025-01-01T00:00:{i:02d}Z",
                "type": kind,
                "relationships": rels,
                "attributes": [
                    {"name": k, "value": v}
                    for k, v in {
                        "run_id": "run-0000",
                        "sequence_number": str(i + 1),
                        "is_deviation": "false",
                        "deviation_type": "",
                    }.items()
                ],
            }
        )
    return meta, {"events": evs, "objects": objs}


def test_projection_and_cross_domain_key():
    m, log = sample()
    a, qa = data.adapt("one", m, log)
    b, _ = data.adapt("two", m, log)
    assert a[0].key != b[0].key
    assert a[0].features == (2, 1, 1, 2, 0, 6, 0, 0)
    assert a[0].early == (2, 1, 1, 2, 0, 5, 0, 0)
    assert qa["tool_calls"] == 2
    assert "DO NOT EXPORT" not in repr(a)


def test_reorder_and_time_windows():
    m, log = sample()
    log["events"][1]["time"] = "2025-01-01T00:01:03Z"
    log["events"][-1]["attributes"][1]["value"] = "13"
    rows, audit = data.adapt("one", m, log)
    assert rows[0].features[3] == 1  # exactly 60s apart
    assert rows[0].early[0] == 1
    assert audit["time_reversals"] == audit["sequence_gaps"] == 1
    log["events"].reverse()
    assert data.adapt("one", m, log)[0] == rows


def test_cannot_leak_flags_or_names():
    m, log = sample()
    clean = data.adapt("one", m, log)[0][0]
    m.update(conformant_runs=0, deviant_runs=1)
    m["runs"][0].update(is_conformant=False, deviations=[{"deviation_type": "timeout"}])
    log["events"][-1]["attributes"][2]["value"] = "true"
    log["events"][-1]["attributes"][3]["value"] = "swapped_order"
    for ob in log["objects"]:
        ob["attributes"][0]["value"] = "different"
    marked, qa = data.adapt("one", m, log)
    assert clean.features == marked[0].features and clean.early == marked[0].early
    assert marked[0].label == 1 and marked[0].first_flag == 12
    assert qa["type_disagreements"] == 1
    log["events"][-2]["type"] = "message_sent"
    assert data.adapt("one", m, log)[0][0].early == clean.early


@pytest.mark.parametrize(
    "case", ["run", "event", "link", "time", "conformance", "seq", "attr", "tool"]
)
def test_reject_corrupt_data(case):
    m, log = sample()
    ev = log["events"][1]
    if case == "run":
        m["runs"].append(deepcopy(m["runs"][0]))
    elif case == "event":
        log["events"].append(ev)
    elif case == "link":
        ev["relationships"].clear()
    elif case == "time":
        ev["time"] = "2025-01-01T10:00:00"
    elif case == "conformance":
        ev["attributes"][2]["value"] = "true"
    elif case == "seq":
        ev["attributes"][1]["value"] = "1"
    elif case == "attr":
        ev["attributes"].pop()
    elif case == "tool":
        log["objects"][0]["attributes"][0]["value"] = ""
    with pytest.raises(ValueError):
        data.adapt("one", m, log)


def test_pinned_download_and_fail_closed(tmp_path, monkeypatch):
    files, domains = data.source_files()
    assert len(domains) == 10 and len(files) == 21
    meta = {"bytes": 3, "sha256": sha256(b"abc").hexdigest()}
    with pytest.raises(FileNotFoundError):
        data.load_file(tmp_path, "a", meta, False)
    monkeypatch.setattr(data, "fetch", lambda *args: b"bad")
    with pytest.raises(ValueError):
        data.load_file(tmp_path, "a", meta, True)
    assert not (tmp_path / "a").exists()
    monkeypatch.setattr(data, "fetch", lambda *args: b"abc")
    assert data.load_file(tmp_path, "a", meta, True) == b"abc"
    (tmp_path / "a").write_bytes(b"def")
    with pytest.raises(ValueError):
        data.load_file(tmp_path, "a", meta, False)
    with pytest.raises(ValueError):
        data.load_file(tmp_path, "../outside", meta, True)
