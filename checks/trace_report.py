"""Produce a standalone Turkish explorer using aggregate counts only."""

import json
from pathlib import Path


def _counts(row: dict) -> dict:
    result = {
        k: int(row[k])
        for k in ("budget", "n", "positive", "k", "hits", "min_hits", "max_hits")
    }
    result["method"] = str(row["method"])
    return result


def write_report(output: Path, report: dict, metrics: list[dict]) -> None:
    """Render the benchmark without raw observations, predictions or remote assets."""
    audit = report["source_checks"]
    data = {
        "agentgate": [_counts(r) for r in report["agentgate"]],
        "oat": [_counts(r) for r in report["oat"]],
        "domains": [dict(_counts(r), fold=str(r["fold"])) for r in metrics],
        "events": int(audit["events"]),
        "calls": int(audit["tool_calls"]),
        "early": int(audit.get("early_marked", 0)),
        "revision": str(report["source"]["revision"]),
    }
    # Keep arbitrary text inside a non-executable JSON script element.
    payload = json.dumps(
        data, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    )
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    html = template.replace("<!--BENCHMARK_DATA-->", payload.replace("<", r"\u003c"))
    output.mkdir(parents=True, exist_ok=True)
    (output / "rapor.html").write_text(html, encoding="utf-8", newline="\n")
