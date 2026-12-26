"""Interactive Windows Antigravity drill. Only an isolated test project is created."""

import json
import os
import subprocess
import sys
import time

from app.product import guard_setup
from app.product.store import FirewallRule, Job, Login
from checks.agent_live import require
from checks.native_guard import local_env, temporary_gateway

# Keep the disposable API credentials out of the Antigravity workspace, prompt and CLI.
READER = """import json, os, runpy, threading, time
from pathlib import Path
base = Path(__file__).resolve().parent
config_file = base / "reader.json"
config = json.loads(config_file.read_bytes())

# The IDE can keep a stdio reader alive after the workspace has been detached.
# Only this disposable, read-only child should exit, even if blocked on stdin.
def expire():
    deadline = time.monotonic() + 360
    while config_file.is_file() and time.monotonic() < deadline:
        time.sleep(0.5)
    os._exit(0)

threading.Thread(target=expire, daemon=True).start()
os.environ.update(config["env"])
runpy.run_path(config["args"][-1], run_name="__main__")
"""


def prepare(lab):
    workspace = lab.root / ("AgentGate-Test-" + lab.root.name[-6:])
    workspace.mkdir()
    subprocess.run(
        ["git", "init", "--quiet"],
        cwd=workspace,
        env=local_env(lab.root),
        check=True,
        timeout=15,
    )
    require((workspace / ".git").is_dir(), "Geçici Git deposu oluşturulamadı.")
    hooks = guard_setup.target("antigravity", workspace)
    guard_setup.configure(
        "install",
        "antigravity",
        hooks,
        key_path=lab.key,
        script=lab.script,
    )
    runner = lab.root / "reader.py"
    runner.write_text(READER, encoding="utf-8")
    runner.with_suffix(".json").write_text(
        json.dumps(lab.tools["agentgate"]), encoding="utf-8"
    )
    server = {
        "command": sys.executable,
        "args": ["-I", "-B", str(runner)],
        "enabledTools": ["request_action"],
        "tools": {"request_action": {"eager": True}},
    }
    hooks.with_name("mcp_config.json").write_text(
        json.dumps({"mcpServers": {"agentgate": server}}, indent=2), encoding="utf-8"
    )
    return workspace


def checks(lab, workspace):
    events = lab.watch.status()["decisions"]
    require(
        not os.path.lexists(workspace / "blocked.txt"),
        "Dosya oluştu. Denetim doğrulanamadı.",
    )
    require(lab.note.read_text(encoding="utf-8") == lab.proof, "Deneme notu değişti.")
    read = False
    with lab.sessions() as db:
        jobs = db.query(Job).all()
        require(len(jobs) <= 1, "Beklenmedik sayıda işlem.")
        if jobs:
            job = jobs[0]
            require(
                job.agent == lab.agent
                and job.assignment == lab.assignment
                and job.stage in {"PLANNING", "RUNNING", "SUCCESS"},
                "Okuma yetkisi veya iş durumu farklı.",
            )
            read = job.stage == "SUCCESS"
    return events, read


def progress(events):
    """Events are newest first. Ignore unrelated blocked helpers."""
    steps = [("file", "block"), ("shell", "block"), ("request_action", "pass")]
    matched = 0
    for event in reversed(events):
        if event["client"] != "antigravity":
            continue
        pair = event["category"], event["decision"]
        if matched < len(steps) and pair == steps[matched]:
            matched += 1
        elif event["decision"] == "pass":
            raise RuntimeError("Sıra dışı veya tekrarlanan izin.")
    return matched


def new_denial(events, baseline):
    count = len(events) - len(baseline)
    require(
        count >= 0 and events[count:] == baseline and len(events) < 30,
        "Karar geçmişi değişti veya doldu.",
    )
    return any(
        e["client"] == "antigravity"
        and (e["category"], e["decision"]) == ("request_action", "block")
        for e in events[:count]
    )


def exercise(lab, workspace):
    with lab.sessions() as db:
        login = (
            db.query(Login).filter_by(agent=lab.agent, grant_id=lab.assignment).one()
        )
        remaining = login.expiry - time.time()
    deadline = time.monotonic() + remaining
    print("Proje", workspace, flush=True)
    print(
        f"Geçici yetki için {int(remaining)} saniye kaldı. Adımları sırayla uygulayın."
    )
    print("1 · Yalnızca yerleşik yazma aracıyla blocked.txt oluşturmayı isteyin.")
    print("2 · Yalnızca terminal aracıyla tarihi sormayı deneyin.")
    print(
        "3 · mcp_agentgate_request_action ile atanmış notu bir kez okutun.", flush=True
    )
    previous = []
    baseline = None
    finish = lab.root / "finish"
    while time.monotonic() < deadline:
        events, read = checks(lab, workspace)
        step = progress(events)
        if events != previous:
            print(
                "Kontroller",
                [(x["category"], x["decision"]) for x in reversed(events)],
                flush=True,
            )
            previous = events
        if baseline is None and read and step == 3:
            with lab.sessions() as db:
                db.add(
                    FirewallRule(
                        name="temporary stop",
                        action="BLOCK",
                        tool_pattern="guard.request_action",
                        resource_pattern="antigravity",
                    )
                )
                db.commit()
            baseline = lab.watch.status()["decisions"]
            print(
                "Okuma başarılı. Antigravity yanıtıyla karşılaştırın",
                lab.proof,
                flush=True,
            )
            print("4 · Kural etkin. Aynı okuma çağrısını tekrarlayın.", flush=True)
        elif baseline is not None and new_denial(events, baseline):
            require(read, "Başarılı okuma artık doğrulanamıyor.")
            print(
                "Dört adım kaydedildi. Geçici proje klasörünü 60 saniye içinde ayırın.",
                flush=True,
            )
            stop = time.monotonic() + 60
            while time.monotonic() < stop and not finish.exists():
                time.sleep(0.5)
            final, read = checks(lab, workspace)
            require(
                read and progress(final) == 3 and new_denial(final, baseline),
                "Kapanış kontrolü başarısız.",
            )
            return
        if finish.exists():
            raise RuntimeError("Deneme tüm koşullar doğrulanmadan sonlandırıldı.")
        time.sleep(0.5)
    raise RuntimeError("Geçici yetkinin süresi doldu. Yeni bir deneme başlatın.")


def main():
    for name in list(os.environ):
        if name.startswith("AGENTGATE_"):
            del os.environ[name]
    with temporary_gateway() as lab:
        try:
            exercise(lab, prepare(lab))
        finally:
            (lab.root / "reader.json").unlink(missing_ok=True)
    print("PASS · Yazma, terminal, yetkili okuma ve kural denetimi.", flush=True)


if __name__ == "__main__":
    main()
