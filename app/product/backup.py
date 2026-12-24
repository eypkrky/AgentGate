"""Local backups are private data. Restore only to a new file, never over a live database."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from .store import (
    Assignment,
    Grant,
    Installation,
    Job,
    Login,
    User,
    Worker,
    audit,
    connect,
    migrate,
    now,
)


def copy_verified(source, destination):
    source, destination = Path(source), Path(destination)
    if not source.is_file() or not destination.parent.exists():
        raise ValueError("Kaynak dosya veya hedef klasör bulunamadı.")
    destination.touch(mode=0o600, exist_ok=False)
    try:
        with (
            closing(
                sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
            ) as src,
            closing(sqlite3.connect(destination)) as dst,
        ):
            if src.execute("SELECT COUNT(*) FROM installation").fetchone()[0] != 1:
                raise ValueError("AgentGate kurulumu bulunamadı.")
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Yedeğin bütünlüğü doğrulanamadı.")
    except Exception:
        destination.unlink(missing_ok=True)
        raise


def restore(source, destination):
    copy_verified(source, destination)
    sessions = connect("sqlite:///" + Path(destination).resolve().as_posix())
    engine = sessions.kw["bind"]
    try:
        migrate(engine)
        with sessions() as db:
            from .payments import expire_payments

            expire_payments(db, now(), restore=True)
            db.get(Installation, 1).paused = True
            db.get(Installation, 1).shop_open = False
            db.query(Login).delete()
            db.query(User).update({"invitation": None, "expiry": None})
            db.query(Worker).update({"active": False, "digest": None})
            db.query(Grant).update({"active": False})
            db.query(Assignment).update({"active": False})
            db.query(Job).filter(
                Job.stage.in_(("PLANNING", "WAITING", "READY", "RUNNING"))
            ).update(
                {
                    "stage": "CANCELLED",
                    "code": "RESTORED",
                    "review": "CANCELLED",
                    "updated": now(),
                }
            )
            audit(db, "operator", "RESTORED", "installation")
            db.commit()
    except Exception:
        engine.dispose()
        Path(destination).unlink(missing_ok=True)
        raise
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["backup", "restore", "shop"])
    parser.add_argument("source", type=Path, nargs="?")
    parser.add_argument("destination", type=Path, nargs="?")
    args = parser.parse_args()
    if args.operation == "shop":
        from datetime import datetime

        from .store import ROOT

        folder = ROOT / ".local"
        (folder / "backups").mkdir(parents=True, exist_ok=True)
        args.destination = (
            folder / "backups" / datetime.now().strftime("kiyi-%Y%m%d-%H%M%S-%f.db")
        )
        copy_verified(folder / "kiyi.db", args.destination)
        print("Yerel yedek doğrulandı", args.destination)
        return
    if not args.source or not args.destination:
        parser.error("Kaynak ve yeni hedef gerekli.")
    if args.operation == "backup":
        copy_verified(args.source, args.destination)
    else:
        restore(args.source, args.destination)
    print("Doğrulandı", args.destination)


if __name__ == "__main__":
    main()
