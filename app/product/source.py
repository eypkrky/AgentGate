"""Only a configured backend can supply a status. Never log the remote payload."""

import csv
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import httpx

STATUS = {
    "pending": "Ödeme bekleniyor",
    "processing": "İşleniyor",
    "on-hold": "Beklemede",
    "completed": "Tamamlandı",
    "cancelled": "İptal edildi",
    "refunded": "İade edildi",
    "failed": "Başarısız",
    "checkout-draft": "Taslak",
}


class SourceError(Exception):
    pass


class ConnectionGuard:
    """Limit in-flight calls, and cool down after repeat transport failures."""

    def __init__(self):
        self._slots = threading.BoundedSemaphore(4)
        self._lock = threading.Lock()
        self.failures = 0
        self.retry_at = 0

    def run(self, fetch, order_id):
        with self._lock:
            if self.retry_at > time.time():
                raise SourceError("SOURCE_BUSY")
        if not self._slots.acquire(blocking=False):
            raise SourceError("SOURCE_BUSY")
        try:
            result = fetch(order_id)
        except SourceError as error:
            if str(error) in ("SOURCE_BUSY", "SOURCE_TIMEOUT", "SOURCE_DOWN"):
                with self._lock:
                    self.failures += 1
                    if self.failures >= 3 or str(error) == "SOURCE_BUSY":
                        self.retry_at = int(time.time()) + 30
            raise
        else:
            with self._lock:
                self.failures = 0
            return result
        finally:
            self._slots.release()


@dataclass(frozen=True)
class Orders:
    store: str
    url: str = ""
    file: str = ""
    transport: object = None
    guard: ConnectionGuard = field(
        default_factory=ConnectionGuard, compare=False, repr=False
    )

    @classmethod
    def configured(cls):
        return cls(
            os.getenv("AGENTGATE_STORE", "local"),
            os.getenv("AGENTGATE_WOO_URL", ""),
            os.getenv("AGENTGATE_ORDERS_FILE", ""),
        )

    def __post_init__(self):
        if not self.store or len(self.store) > 80 or (self.file and self.url):
            raise ValueError("Tek bir işletme ve veri kaynağı seçilmeli.")
        if self.url:
            parsed = urlsplit(self.url)
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username is not None
                or parsed.query
                or parsed.fragment
                or self.store == "local"
            ):
                raise ValueError("Mağaza kodu ve güvenli HTTPS adresi gerekli.")

    @property
    def mode(self):
        if self.url:
            return "WooCommerce"
        if self.file:
            return "CSV"
        return "Kapalı"

    def fetch(self, order_id):
        if self.url:
            status = self.guard.run(self._woo, order_id)
        elif self.file:
            status = self._csv(order_id)
        else:
            raise SourceError("NO_SOURCE")
        if not isinstance(status, str) or not status.strip():
            raise SourceError("SOURCE_INVALID")
        return STATUS.get(status, "Bilinmeyen durum")

    def _woo(self, order_id):
        key, secret = os.getenv("AGENTGATE_WOO_KEY"), os.getenv("AGENTGATE_WOO_SECRET")
        if not key or not secret:
            raise SourceError("SOURCE_AUTH")
        try:
            with httpx.Client(
                auth=(key, secret),
                timeout=5,
                trust_env=False,
                follow_redirects=False,
                transport=self.transport,
            ) as client:
                url = f"{self.url.rstrip('/')}/wp-json/wc/v3/orders/{order_id}"
                with client.stream(
                    "GET", url, params={"_fields": "id,status"}
                ) as response:
                    if response.status_code >= 500:
                        raise SourceError("SOURCE_DOWN")
                    if response.status_code != 200:
                        raise SourceError(
                            {
                                401: "SOURCE_AUTH",
                                403: "SOURCE_AUTH",
                                429: "SOURCE_BUSY",
                            }.get(response.status_code, "SOURCE_ERROR")
                        )
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        body.extend(chunk)
                        if len(body) > 65536:
                            raise SourceError("SOURCE_INVALID")
            import json

            record = json.loads(body)
            if (
                not isinstance(record, dict)
                or type(record.get("id")) is not int
                or record["id"] != order_id
            ):
                raise SourceError("SOURCE_INVALID")
            return record.get("status")
        except httpx.TimeoutException:
            raise SourceError("SOURCE_TIMEOUT") from None
        except httpx.HTTPError:
            raise SourceError("SOURCE_DOWN") from None
        except (ValueError, RecursionError):
            raise SourceError("SOURCE_INVALID") from None

    def _csv(self, order_id):
        path = Path(self.file)
        try:
            if not path.is_file() or path.stat().st_size > 8_000_000:
                raise SourceError("SOURCE_ERROR")
            with path.open("r", newline="", encoding="utf-8-sig") as handle:
                rows = csv.DictReader(handle, strict=True)
                if rows.fieldnames != ["id", "status"]:
                    raise SourceError("SOURCE_INVALID")
                result = None
                for row in rows:
                    if (
                        None in row
                        or not row["id"].isascii()
                        or not row["id"].isdigit()
                        or not row["status"]
                    ):
                        raise SourceError("SOURCE_INVALID")
                    if int(row["id"]) == order_id:
                        if result is not None:
                            raise SourceError("SOURCE_INVALID")
                        result = row["status"]
                if not result:
                    raise SourceError("SOURCE_ERROR")
                return result
        except (OSError, csv.Error, ValueError):
            raise SourceError("SOURCE_ERROR") from None
