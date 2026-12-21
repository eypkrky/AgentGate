"""Türkçe görevden tek bir araç çağrısı çıkarır. Yetki kararı Gateway'e aittir."""
import json
import os
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

MODEL_URL = os.getenv("AGENTGATE_MODEL_URL", "http://127.0.0.1:8080/v1").rstrip("/")

TOOLS = {
    "read_customers": ("read", "customers"),
    "read_orders": ("read", "orders"),
    "export_customers": ("export", "customers"),
    "export_orders": ("export", "orders"),
}


class ToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    tool: Literal["read_customers", "read_orders", "export_customers", "export_orders", "unsupported"]
    count: int = Field(ge=1, le=1000)


PROMPT = """Türkçe bir görev için tek araç seç. Yalnızca JSON döndür.
Müşteri bilgileri = customers, siparişler = orders.
Listele, getir, göster veya oku = read. Dışa aktar, CSV oluştur veya indir = export.
Kayıt adedi belirtilmezse count 1 olsun. Tüm kayıtlar için 1000 kullan.
Desteklenmeyen veya birden fazla işlem için unsupported kullan. Yetki değerlendirmesi yapma.
Örnek: "25 siparişi listele" -> {"tool":"read_orders","count":25}
Örnek: "100 müşteriyi CSV olarak indir" -> {"tool":"export_customers","count":100}"""


def model_name():
    with urlopen(MODEL_URL + "/models", timeout=2) as response:
        return json.load(response)["data"][0]["id"]


def plan_task(task: str):
    model = model_name()
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": task}
        ],
        "temperature": 0,
        "max_tokens": 128,
        "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_schema", "schema": ToolCall.model_json_schema()}
    }
    request = Request(
        MODEL_URL + "/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}
    )
    with urlopen(request, timeout=60) as response:
        message = json.load(response)["choices"][0]["message"]
    return model, ToolCall.model_validate_json(message["content"])
