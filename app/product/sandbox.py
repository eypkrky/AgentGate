"""Start an isolated test shop. Never persist or pass keys to a child process."""

import os
from getpass import getpass

from .iyzico import Sandbox
from .manage import main
from .store import ROOT


def launch():
    print(
        "Kıyı Kahve · iyzico TEST · Gerçek kart kullanmayın. Gerçek tahsilat yapılmaz."
    )
    print("Ana mağazadan bağımsız bir yönetici ve test stoğu kullanılacak.")
    print("Kurulum yardımı için docs/IYZICO.md dosyasına bakın.")
    folder = ROOT / ".local"
    folder.mkdir(exist_ok=True)
    os.environ.update(
        AGENTGATE_STORE="kiyi",
        AGENTGATE_DB="sqlite:///" + (folder / "kiyi-sandbox.db").as_posix(),
        AGENTGATE_SHOP_START="1",
        AGENTGATE_AUTOSTART_MODEL="0",
    )
    for name in ("AGENTGATE_ORDERS_FILE", "AGENTGATE_WOO_URL", "AGENTGATE_ISSUER"):
        os.environ.pop(name, None)
    origin = (
        os.environ.pop("IYZICO_TEST_ORIGIN", "")
        or input("HTTPS dönüş alan adı (https://... veya çıkmak için Enter) > ").strip()
    )
    if not origin:
        return
    from .iyzico import callback_url

    try:
        print("Dönüş adresi", callback_url(origin))
        key = (
            os.environ.pop("IYZICO_TEST_KEY", "")
            or getpass("Sandbox API anahtarı > ").strip()
        )
        secret = (
            os.environ.pop("IYZICO_TEST_SECRET", "")
            or getpass("Sandbox gizli anahtarı > ").strip()
        )
        sandbox = Sandbox(key, secret, origin)
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    main(sandbox=sandbox)


if __name__ == "__main__":
    launch()
