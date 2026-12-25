"""Create ignored local secret files. Never overwrite existing values."""

import secrets
import sys
from pathlib import Path

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if (
            hasattr(stream, "reconfigure")
            and (stream.encoding or "").lower().replace("-", "") != "utf8"
        ):
            stream.reconfigure(encoding="utf-8", errors="replace")
    private = Path(__file__).resolve().parents[1] / ".private"
    (private / "source").mkdir(parents=True, exist_ok=True, mode=0o700)
    for name in ("db_password", "runtime_password", "runtime.env"):
        path = private / name
        if not path.exists():
            with path.open("x", encoding="utf-8") as handle:
                if name != "runtime.env":
                    handle.write(secrets.token_urlsafe(42))
            path.chmod(0o600)
    print("Yerel Compose ayarları hazır. .private klasörünü paylaşmayın.")
