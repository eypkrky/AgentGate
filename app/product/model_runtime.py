"""Optional local llama.cpp process. Never download weights or replace an existing server."""

import os
import socket
import subprocess
from pathlib import Path

from app.services.local_agent import MODEL_URL


def start_local():
    if (
        MODEL_URL != "http://127.0.0.1:8080/v1"
        or os.getenv("AGENTGATE_AUTOSTART_MODEL", "1") != "1"
    ):
        return None
    folder = Path.home() / "OneDrive/Belgeler/Dersler/Gemma4-abliterated"
    server = Path(os.getenv("AGENTGATE_LLAMA_SERVER", folder / "llama-server.exe"))
    model = Path(
        os.getenv("AGENTGATE_GGUF", folder / "gemma-4-12b-abliterated-IQ4_XS.gguf")
    )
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
