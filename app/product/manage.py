"""Administrator-only local commands. Do not pass passwords on the command line."""

import argparse
import os
import sys
import threading
import webbrowser
from getpass import getpass

import uvicorn
from pydantic import ValidationError

from .auth import bootstrap
from .recovery import expire
from .source import Orders
from .store import (
    Assignment,
    BudgetUsage,
    Event,
    Grant,
    Installation,
    Job,
    Login,
    LoginAttempt,
    SessionTaint,
    User,
    audit,
    connect,
    lock,
    migrate,
    now,
)


def maintain(db):
    lock(db)
    from .insights import DailyReport

    t = now()
    db.query(DailyReport).filter(DailyReport.created < t - 90 * 86400).delete()
    expire(db, t)
    db.query(Login).filter(Login.expiry <= t).delete()
    db.query(LoginAttempt).filter(LoginAttempt.created < t - 3600).delete()
    active_sessions = db.query(Login.session).filter(Login.expiry > t)
    db.query(SessionTaint).filter(
        ~SessionTaint.session.in_(active_sessions)
    ).delete(synchronize_session=False)
    db.query(User).filter(User.expiry <= t).update({"invitation": None})
    db.query(Job).filter(Job.created < t - 30 * 86400).update(
        {"features": None, "target": "", "signature": ""}
    )
    db.query(Grant).filter(Grant.expiry < t - 86400).delete()
    db.query(Assignment).filter(Assignment.expiry < t - 86400).delete()
    db.query(Job).filter(Job.created < t - 90 * 86400).delete()
    db.query(BudgetUsage).filter(BudgetUsage.created < t - 90 * 86400).delete()
    db.query(Event).filter(Event.created < t - 90 * 86400).delete()
    db.commit()


def port_occupied():
    import socket

    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 8765))
            return False
        except OSError:
            return True


def main():
    for stream in (sys.stdout, sys.stderr):
        if (
            hasattr(stream, "reconfigure")
            and (stream.encoding or "").lower().replace("-", "") != "utf8"
        ):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "operation",
        choices=[
            "local",
            "init",
            "migrate",
            "maintain",
            "link-oidc",
            "tenant-create",
            "tenant-list",
            "tenant-migrate",
        ],
    )
    parser.add_argument("--tenant", default="")
    parser.add_argument("--store", default="local")
    parser.add_argument("--admin", dest="admin_name", default="")
    args = parser.parse_args()
    if args.operation in ("tenant-create", "tenant-list", "tenant-migrate"):
        from .tenants import list_tenants, migrate_tenant, provision_tenant

        if args.operation == "tenant-list":
            items = list_tenants()
            if not items:
                print("Henüz izole kiracı yok.")
                return
            for item in items:
                state = "hazır" if item["ready"] else "kurulum eksik veya okunamadı"
                if not item["ready"] and item.get("revision") and item.get("store"):
                    state = "şema kontrolü gerekli"
                print(f"{item['slug']} [{state}] -> {item['display_target']}")
            return
        slug = args.tenant or input("Kiracı kimliği (ör. acme) > ").strip()
        if args.operation == "tenant-migrate":
            try:
                migrate_tenant(slug)
            except ValueError as exc:
                raise SystemExit(str(exc)) from None
            print("Kiracı şeması güncel.", slug)
            return
        admin_name = args.admin_name or input("Yönetici kullanıcı adı > ").strip()
        password = getpass("Yönetici parolası (en az 12 karakter) > ")
        confirm = getpass("Parolayı tekrar girin > ")
        if password != confirm:
            raise SystemExit("Parolalar eşleşmiyor.")
        try:
            info = provision_tenant(
                slug, store=args.store, admin_name=admin_name, password=password
            )
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        message = "Kiracı hazır." if info["created"] else "Kiracı mevcut. Yönetici değişmedi."
        print(message, info["slug"], "->", info["display_target"])
        return
    if args.operation == "local" and port_occupied():
        import httpx

        address = "http://127.0.0.1:8765"
        try:
            response = httpx.get(
                address + "/v1/access",
                timeout=1.5,
                trust_env=False,
                follow_redirects=False,
            )
        except httpx.ConnectError:
            pass
        except httpx.HTTPError:
            raise SystemExit(
                "8765 bağlantısı meşgul. Açık terminali kontrol edin."
            ) from None
        else:
            try:
                config = response.json()
            except ValueError:
                config = {}
            if (
                response.status_code != 200
                or not isinstance(config, dict)
                or "oidc" not in config
            ):
                raise SystemExit(
                    "8765 üzerinde başka bir kurulum açık. Önce onu kapatın."
                )
            url = address + "/"
            print("Açık uygulama", url)
            if not os.getenv("AGENTGATE_NO_BROWSER"):
                webbrowser.open(url)
            return
    sessions = connect()
    engine = sessions.kw["bind"]
    if args.operation != "maintain":
        migrate(engine)
    if args.operation == "migrate":
        print("Şema güncel.")
        return
    source = Orders.configured()
    with sessions() as db:
        if not db.get(Installation, 1):
            if args.operation == "maintain":
                raise SystemExit("Kurulum bulunamadı.")
            print("Yeni kurulum · Yönetici hesabı")
            name = input(
                "Kullanıcı adı (3–48 karakter, küçük İngilizce harfler ve rakamlar) > "
            ).strip()
            password = getpass("En az 12 karakterli parola (yazarken görünmez) > ")
            if password != getpass("Parolayı tekrarla > "):
                raise SystemExit("Parolalar eşleşmiyor.")
            try:
                bootstrap(db, source.store, name, password)
            except ValidationError:
                raise SystemExit(
                    "Kullanıcı adı veya parola kurallara uymuyor."
                ) from None
            print("Yönetici oluşturuldu.")
        if db.get(Installation, 1).store != source.store:
            raise SystemExit("Kurulumun mağaza kimliği farklı.")
        if args.operation == "link-oidc":
            from .oidc import external_id, validate_issuer

            issuer = os.environ["AGENTGATE_ISSUER"]
            validate_issuer(issuer)
            name = input("Bağlanacak kullanıcı adı > ").strip()
            subject = input("Sağlayıcıdaki doğrulanmış sub > ").strip()
            lock(db)
            user = db.query(User).filter_by(name=name, active=True).first()
            if not user or user.external_id:
                raise SystemExit("Hesap bulunamadı veya zaten bağlı.")
            user.external_id = external_id(issuer, subject)
            user.password = None
            user.invitation = user.expiry = None
            db.query(Login).filter_by(user=user.id).delete()
            audit(db, "operator", "SSO_LINKED", user.id)
            db.commit()
            print("Kurumsal hesap bağlandı.")
            return
        if args.operation == "maintain":
            maintain(db)
            print("Süresi dolan kayıtlar işlendi.")
            return
    if args.operation == "local":
        from .main import create_app

        if (
            os.getenv("AGENTGATE_ORIGIN", "http://127.0.0.1:8765")
            != "http://127.0.0.1:8765"
        ):
            raise SystemExit("Yerel mod yalnızca 127.0.0.1 üzerinde çalışır.")
        tools = ()
        directory = None
        workspace_env = os.getenv("AGENTGATE_WORKSPACE_DIR", "").strip()
        if workspace_env:
            from pathlib import Path

            from .desktop import local_tools

            directory = Path(workspace_env).resolve()
            tools = local_tools(directory)
            print("Ajanların dosya alanı", directory)
        elif (
            os.getenv("AGENTGATE_DESKTOP") == "1"
            and engine.dialect.name == "sqlite"
            and engine.url.database not in (None, ":memory:", "")
        ):
            from pathlib import Path

            from .desktop import local_tools

            db_path = Path(engine.url.database).resolve()
            directory = db_path.with_name(db_path.name + ".files")
            tools = local_tools(directory)
            print("Ajanların dosya alanı", directory)
        app = create_app(sessions, source, tools=tools)
        if (
            sys.platform == "win32"
            and os.getenv("AGENTGATE_DESKTOP") == "1"
            and os.getenv("AGENTGATE_AGENT_WATCH", "1") == "1"
        ):
            from .agent_watch import AgentWatch, installation_sources
            from .agent_connections import Connections
            from .guard_hook import KEY_FILE

            try:
                app.state.agent_watch = AgentWatch(
                    os.getenv("AGENTGATE_WATCH_EXE", ""),
                    key_path=KEY_FILE,
                    discover=installation_sources,
                )
                app.state.agent_connections = Connections(KEY_FILE)
            except ValueError as error:
                raise SystemExit(f"AGENTGATE_WATCH_EXE · {error}") from None
            print(
                "Yerel ajan takibi açık · Windows oturumu ve bilinen kurulum konumları"
            )
        if directory:
            app.state.folder_name = directory.name
        address = "http://127.0.0.1:8765"
        print(address, "· Kaynak", app.state.source.mode, "· Durdurmak için Ctrl+C")
        if not os.getenv("AGENTGATE_NO_BROWSER"):
            threading.Timer(1.5, webbrowser.open, args=[address]).start()
        from .model_runtime import start_local, stop_local

        try:
            process = start_local()
        except OSError:
            print("Model başlatılamadı. Doğrudan sorgu kullanılabilir.")
            process = None
        try:
            uvicorn.run(
                app, host="127.0.0.1", port=8765, access_log=False, proxy_headers=False
            )
        finally:
            stop_local(process)


if __name__ == "__main__":
    main()
