"""Yalnızca bu sunum için geçici SQLite veritabanı ve yerel panel açar."""
import os
from pathlib import Path
import socket
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
from urllib.request import urlopen
import webbrowser

import uvicorn
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent


def start_local_model():
    from app.services.local_agent import MODEL_URL

    if MODEL_URL != "http://127.0.0.1:8080/v1":
        return None
    try:
        with socket.create_connection(("127.0.0.1", 8080), timeout=1):
            return None
    except OSError:
        pass

    folder = Path.home() / "OneDrive/Belgeler/Dersler/Gemma4-abliterated"
    model = folder / "gemma-4-12b-abliterated-IQ4_XS.gguf"
    server = folder / "llama-server.exe"
    if not server.exists() or not model.exists():
        print("Yerel modeli başlatın veya AGENTGATE_MODEL_URL ayarlayın.")
        return None
    print("Gemma yükleniyor...")
    return subprocess.Popen(
        [str(server), "-m", str(model), "--host", "127.0.0.1", "--port", "8080",
         "-ngl", "99", "-c", "4096", "--device", "CUDA0"],
        cwd=folder, creationflags=subprocess.CREATE_NO_WINDOW
    )


def open_panel(base, key):
    link = base + "/demo/#" + key
    for _ in range(60):
        try:
            with urlopen(base + "/health", timeout=1):
                print("Yönetim paneli", link, flush=True)
                if not os.getenv("AGENTGATE_NO_BROWSER"):
                    webbrowser.open(link)
                return
        except OSError:
            time.sleep(0.2)


def serve():
    from app.api.panel import panel_key, prepare_demo, router
    from app.database.database import engine, SessionLocal
    from app.database.setup import prepare_database
    from app.main import app

    prepare_database(engine)
    with SessionLocal() as db:
        prepare_demo(db)
    app.include_router(router)
    app.mount("/demo", StaticFiles(directory=ROOT / "app/web", html=True), name="demo")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        threading.Thread(target=open_panel, args=(base, panel_key), daemon=True).start()
        config = uvicorn.Config(app, access_log=False, log_level="warning")
        try:
            uvicorn.Server(config).run(sockets=[sock])
        finally:
            engine.dispose()


if __name__ == "__main__":
    with TemporaryDirectory(prefix="agentgate-") as temp:
        os.environ["DATABASE_URL"] = "sqlite:///" + (Path(temp) / "demo.db").as_posix()
        process = start_local_model()
        try:
            print("Sunumu kapatmak için Ctrl+C kullanın.")
            serve()
        finally:
            if process:
                process.terminate()
                process.wait()
