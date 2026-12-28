import json

from checks.trace_report import write_report


def fixture():
    row = {
        "method": "extra_trees",
        "budget": 10,
        "n": 50,
        "k": 5,
        "positive": 10,
        "hits": 3,
        "min_hits": 2,
        "max_hits": 4,
        "unexpected": "sensitive field",
    }
    report = {
        "source_checks": {"events": 300, "tool_calls": 75, "early_marked": 3},
        "source": {"revision": "1" * 40},
        "agentgate": [row],
        "oat": [row],
        "raw_events": "sensitive field",
    }
    return report, [dict(row, fold="some-domain")]


def read_data(html):
    start = '<script type="application/json" id="dataset">'
    return json.loads(html.split(start)[1].split("</script>")[0])


def test_aggregate_export_is_self_contained_and_reproducible(tmp_path):
    report, metrics = fixture()
    dest = tmp_path / "out"
    write_report(dest, report, metrics)
    path = dest / "rapor.html"
    text = path.read_text(encoding="utf-8")
    assert "İnceleme bütçesi" in text
    assert "sensitive field" not in text
    assert "http:" not in text and "https:" not in text
    assert "default-src 'none'" in text
    assert "<!--BENCHMARK_DATA-->" not in text
    data = read_data(text)
    assert data["agentgate"][0]["hits"] == 3
    assert data["oat"][0]["k"] == 5
    assert data["domains"][0]["fold"] == "some-domain"
    assert data["events"] == 300
    assert data["early"] == 3
    write_report(dest, report, metrics)
    assert path.read_text(encoding="utf-8") == text


def test_script_context_escaping(tmp_path):
    report, metrics = fixture()
    malicious = "</script><script>alert('test')</script>"
    metrics[0]["fold"] = malicious
    report["source"]["revision"] = malicious
    write_report(tmp_path, report, metrics)
    text = (tmp_path / "rapor.html").read_text(encoding="utf-8")
    assert malicious not in text
    assert "innerHTML" not in text
    assert read_data(text)["domains"][0]["fold"] == malicious
