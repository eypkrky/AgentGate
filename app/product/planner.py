"""Gemma can propose one action on the assigned order. No arguments from the model."""

import json
import os
import re
import unicodedata
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict

MODEL_URL = os.getenv("AGENTGATE_MODEL_URL", "http://127.0.0.1:8080/v1").rstrip("/")


def model_name(url: str | None = None) -> str:
    target = (url or MODEL_URL).rstrip("/") + "/"
    with httpx.Client(
        base_url=target, timeout=3, trust_env=False, follow_redirects=False
    ) as client:
        return client.get("models").raise_for_status().json()["data"][0]["id"]


class Proposal(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    tool: Literal["orders.get_status", "clarify", "unsupported"]


def models():
    # Only the operator can declare endpoints. Never expose addresses to the browser.
    entries = json.loads(os.getenv("AGENTGATE_MODELS", "{}"))
    if not isinstance(entries, dict) or len(entries) > 12:
        raise ValueError("En fazla 12 model profili tanımlayın.")
    for key, conf in entries.items():
        if (
            not re.fullmatch("[a-z][a-z0-9_-]{0,31}", key)
            or key == "default"
            or not isinstance(conf, dict)
            or not isinstance(conf.get("url"), str)
            or not isinstance(conf.get("name", ""), str)
            or len(conf.get("name", "")) > 200
        ):
            raise ValueError("Geçersiz model tanımı.")
    return {
        "default": {"url": MODEL_URL, "name": os.getenv("AGENTGATE_MODEL_NAME")},
        **entries,
    }


def choices():
    return [
        {
            "id": key,
            "local": urlsplit(conf["url"]).hostname
            in ("127.0.0.1", "localhost", "::1"),
        }
        for key, conf in models().items()
    ]


def plan(task, profile="default"):
    cfg = models()[profile]
    url = cfg["url"].rstrip("/")
    address = urlsplit(url)
    if (
        address.username is not None
        or address.query
        or address.fragment
        or not address.hostname
        or (
            address.scheme != "https"
            and not (
                address.scheme == "http"
                and address.hostname in ("127.0.0.1", "localhost", "::1")
            )
        )
    ):
        raise ValueError("Yerel veya HTTPS model hizmeti gerekli.")
    if (
        address.hostname not in ("127.0.0.1", "localhost", "::1")
        and os.getenv("AGENTGATE_REMOTE_MODEL") != "allowed"
    ):
        raise ValueError("Uzak modele veri gönderimi ayrıca etkinleştirilmeli.")
    # Record IDs always come from an assignment. Avoid carrying identifiers in the prompt.
    if any(char.isdigit() for char in task) or "@" in task:
        return "clarify"
    folded = unicodedata.normalize("NFD", task.casefold()).replace("ı", "i")
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    if re.search(
        r"\b(tum|butun|hepsi|toplu|listele|aktar|csv|yolla|gonder|kargo|teslim|adres|takip|"
        r"telefon|guncelle|degistir|tutar|urun|siparisler|siparisin ve|eposta|fatura|indir|"
        r"iptal et|iptal edilmesini|beklemeye al|iade et|baslat|musteri adi|musterinin|ve |veya )",
        folded,
    ):
        return "unsupported"
    instruction = (
        "Türkçe görev için tek araç seç. Seçili siparişin durumunu soruyorsa orders.get_status. "
        "Tek bir sipariş sorgusu veya iadenin gerçekleşip gerçekleşmediği de durum sorusudur. "
        "İade talebi ve iade başlatma ise unsupported. Belirsizse clarify. "
        "Birden çok istek, veri aktarma, yazma, iptal etme, kargo takip kodu, "
        "kişisel bilgi veya diğer işlemler için unsupported. Sadece şemaya uygun JSON üret."
    )
    with httpx.Client(
        base_url=url + "/", timeout=25, trust_env=False, follow_redirects=False
    ) as client:
        name = cfg.get("name")
        if not name:
            name = (
                client.get("models", timeout=3)
                .raise_for_status()
                .json()["data"][0]["id"]
            )
        body = {
            "model": name,
            "messages": [
                {"role": "system", "content": instruction},
                {"role": "user", "content": task},
            ],
            "temperature": 0,
            "max_tokens": 64,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {
                "type": "json_schema",
                "schema": Proposal.model_json_schema(),
            },
        }
        result = client.post("chat/completions", json=body).raise_for_status().json()
        return Proposal.model_validate_json(
            result["choices"][0]["message"]["content"]
        ).tool
