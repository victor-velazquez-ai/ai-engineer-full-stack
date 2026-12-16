from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass

import httpx


@dataclass(frozen=True, slots=True)
class SignedWebhook:
    body: bytes
    timestamp: str
    signature: str


def sign_webhook(payload: dict[str, object], secret: str, timestamp: str | None = None) -> SignedWebhook:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    timestamp = timestamp or str(int(time.time()))
    digest = hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    return SignedWebhook(body=body, timestamp=timestamp, signature=f"v1={digest}")


def verify_webhook(webhook: SignedWebhook, secret: str) -> bool:
    digest = hmac.new(
        secret.encode(),
        webhook.timestamp.encode() + b"." + webhook.body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(f"v1={digest}", webhook.signature)


def deliver_webhook(url: str, payload: dict[str, object], secret: str) -> httpx.Response:
    signed = sign_webhook(payload, secret)
    return httpx.post(
        url,
        content=signed.body,
        headers={
            "Content-Type": "application/json",
            "X-Criba-Timestamp": signed.timestamp,
            "X-Criba-Signature": signed.signature,
        },
        timeout=5.0,
    )
