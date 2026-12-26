"""Optional local llama.cpp process. Never download weights or replace an existing server."""

import json
import os
import socket
import subprocess
from pathlib import Path

from .planner import MODEL_URL

LOCAL_PATHS = Path(__file__).resolve().parents[2] / ".local" / "model-paths.json"


def _model_paths():
    """Explicit environment settings override this checkout's optional local paths."""
    try:
        settings = json.loads(LOCAL_PATHS.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        settings = {}
    if not isinstance(settings, dict):
        settings = {}
    server = os.getenv("AGENTGATE_LLAMA_SERVER", settings.get("server"))
    model = os.getenv("AGENTGATE_GGUF", settings.get("model"))
    if not all(
        isinstance(p, str) and "\0" not in p and Path(p).is_absolute()
        for p in (server, model)
    ):
        return None
    return Path(server), Path(model)


def start_local():
    if (
        MODEL_URL != "http://127.0.0.1:8080/v1"
        or os.getenv("AGENTGATE_AUTOSTART_MODEL", "1") != "1"
    ):
        return None
    paths = _model_paths()
    if not paths:
        return None
    server, model = paths
    if not server.is_file() or not model.is_file():
        return None
    try:
        with socket.create_connection(("127.0.0.1", 8080), timeout=0.5):
            return None
    except OSError:
        pass
    return subprocess.Popen(
        [
            str(server.resolve()),
            "-m",
            str(model.resolve()),
            "--host",
            "127.0.0.1",
            "--port",
            "8080",
            "-ngl",
            os.getenv("AGENTGATE_GPU_LAYERS", "99"),
            "-c",
            "4096",
        ],
        cwd=server.resolve().parent,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def stop_local(process):
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
