"""Hosted checkout for the iyzico sandbox only. Never handle card data."""

import base64
import hashlib
import hmac
import json
import re
import secrets
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import httpx

BASE = "https://sandbox-api.iyzipay.com"
INIT = "/payment/iyzipos/checkoutform/initialize/auth/ecom"
DETAIL = "/payment/iyzipos/checkoutform/auth/ecom/detail"
CALLBACK = "/v1/shop/iyzico/callback"
TOKEN = re.compile(r"[a-zA-Z0-9._~-]{12,256}")


class Unverified(Exception):
    """No response data or credentials in errors."""


def amount(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def callback_url(origin):
    try:
        parsed = urlsplit(origin)
        if (
            parsed.scheme == "https"
            and parsed.hostname
            and parsed.netloc == parsed.hostname
            and re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", parsed.hostname)
            and origin.rstrip("/") == f"https://{parsed.hostname}"
        ):
            return origin.rstrip("/") + CALLBACK
    except ValueError:
        pass
    raise ValueError("Geçerli HTTPS alan adını yol eklemeden girin.")


class Sandbox:
    def __init__(self, key, secret, origin, *, transport=None):
        self.callback = callback_url(origin)
        if not all(re.fullmatch(r"sandbox-[a-zA-Z0-9._-]+", s) for s in (key, secret)):
            raise ValueError("Yalnızca iyzico sandbox anahtarları kullanılabilir.")
        self._key, self._secret = key, secret.encode()
        self._transport = transport

    def _sign(self, data):
        return hmac.new(self._secret, data, hashlib.sha256).hexdigest()

    def _post(self, path, fields):
        nonce = str(secrets.randbelow(9 * 10**18) + 10**18)
        payload = json.dumps({"locale": "tr", **fields}, separators=(",", ":")).encode()
        sig = self._sign((nonce + path).encode() + payload)
        auth = f"apiKey:{self._key}&randomKey:{nonce}&signature:{sig}"
        headers = {
            "Content-Type": "application/json",
            "Authorization": "IYZWSv2 " + base64.b64encode(auth.encode()).decode(),
            "x-iyzi-rnd": nonce,
        }
        try:
            with httpx.Client(
                timeout=10,
                follow_redirects=False,
                trust_env=False,
                transport=self._transport,
            ) as client:
                response = client.post(BASE + path, content=payload, headers=headers)
                response.raise_for_status()
                result = json.loads(response.content, parse_float=Decimal)
        except (httpx.HTTPError, ValueError, RecursionError, InvalidOperation):
            raise Unverified from None
        if (
            not isinstance(result, dict)
            or result.get("status") != "success"
            or result.get("conversationId") != fields["conversationId"]
        ):
            raise Unverified
        return result

    def _verify(self, data, *fields):
        signature = data.get("signature")
        expected = self._sign(":".join(fields).encode())
        if (
            not isinstance(signature, str)
            or not signature.isascii()
            or not hmac.compare_digest(expected, signature)
        ):
            raise Unverified

    def initialize(self, conversation, total, lines):
        address = {
            "city": "Istanbul",
            "country": "Turkey",
            "contactName": "Test User",
            "address": "Test Mahallesi 1",
        }
        # Never send local customer identifiers, pickup codes or catalogue text.
        data = self._post(
            INIT,
            {
                "conversationId": conversation,
                "basketId": conversation,
                "price": amount(total),
                "paidPrice": amount(total),
                "currency": "TRY",
                "paymentGroup": "PRODUCT",
                "enabledInstallments": [1],
                "callbackUrl": self.callback,
                "buyer": {
                    "id": conversation,
                    "name": "Test",
                    "surname": "User",
                    "email": "buyer@example.com",
                    "gsmNumber": "+905350000000",
                    "identityNumber": "74300864791",
                    "ip": "127.0.0.1",
                    "registrationAddress": address["address"],
                    "city": address["city"],
                    "country": address["country"],
                },
                "billingAddress": address,
                "shippingAddress": address,
                "basketItems": [
                    {
                        "id": str(i),
                        "name": "Test coffee",
                        "category1": "Coffee",
                        "itemType": "PHYSICAL",
                        "price": amount(line["quantity"] * line["price"]),
                    }
                    for i, line in enumerate(lines, 1)
                ],
            },
        )
        token = data.get("token")
        url = data.get("paymentPageUrl")
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise Unverified
        self._verify(data, conversation, token)
        if (
            not isinstance(url, str)
            or len(url) > 2048
            or not url.isascii()
            or not url.startswith(BASE + "/checkoutform/")
            or token not in url
            or "\\" in url
            or any(ord(ch) <= 32 for ch in url)
        ):
            raise Unverified
        return token, url

    def retrieve(self, conversation, token, total):
        data = self._post(DETAIL, {"conversationId": conversation, "token": token})
        status = data.get("paymentStatus")
        payment_id = str(data.get("paymentId", ""))
        if (
            data.get("token") != token
            or data.get("basketId") != conversation
            or data.get("currency") != "TRY"
            or not re.fullmatch(r"[0-9]{1,64}", payment_id)
            or status not in ("SUCCESS", "FAILURE")
        ):
            raise Unverified
        for field in ("paidPrice", "price"):
            try:
                if Decimal(str(data.get(field))) != Decimal(amount(total)):
                    raise Unverified
            except InvalidOperation:
                raise Unverified from None
        canonical = amount(total).rstrip("0").rstrip(".")
        self._verify(
            data,
            status,
            payment_id,
            "TRY",
            conversation,
            conversation,
            canonical,
            canonical,
            token,
        )
        if status == "FAILURE":
            return None
        if type(data.get("fraudStatus")) is not int or data["fraudStatus"] != 1:
            raise Unverified
        return payment_id
