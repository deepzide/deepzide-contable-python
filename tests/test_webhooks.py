"""Verifying the service's webhooks (Standard Webhooks)."""

from __future__ import annotations

import base64
import json

import pytest

from deepzide_contable import WebhookVerificationError, verify_webhook
from deepzide_contable.webhooks import sign

SECRET = "whsec_" + base64.b64encode(b"k" * 24).decode()
PREVIOUS = "whsec_" + base64.b64encode(b"p" * 24).decode()
NOW = 1_800_000_000
EVENT = {"id": "evt-1", "tipo": "documento.registrado", "secuencia": 7, "datos": {"id": "d-1"}}
BODY = json.dumps(EVENT).encode()


def _headers(signature: str, message_id: str = "evt-1", timestamp: int = NOW) -> dict[str, str]:
    return {"Webhook-Id": message_id, "Webhook-Timestamp": str(timestamp), "Webhook-Signature": signature}


def test_a_signed_webhook_returns_its_event() -> None:
    event = verify_webhook(SECRET, _headers(sign(SECRET, "evt-1", NOW, BODY)), BODY, now=NOW + 30)

    assert (event["tipo"], event["secuencia"]) == ("documento.registrado", 7)


def test_during_a_rotation_either_secret_verifies() -> None:
    both = f"{sign(SECRET, 'evt-1', NOW, BODY)} {sign(PREVIOUS, 'evt-1', NOW, BODY)}"

    assert verify_webhook(PREVIOUS, _headers(both), BODY, now=NOW)["id"] == "evt-1"
    assert verify_webhook([PREVIOUS, SECRET], _headers(sign(SECRET, "evt-1", NOW, BODY)), BODY, now=NOW)


@pytest.mark.parametrize(
    ("headers", "body", "message"),
    [
        (_headers(sign(SECRET, "evt-1", NOW, BODY)), BODY + b" ", "signature"),
        (_headers(sign(PREVIOUS, "evt-1", NOW, BODY)), BODY, "signature"),
        (_headers("v2,abc"), BODY, "signature"),
        (_headers(sign(SECRET, "evt-1", NOW - 600, BODY), timestamp=NOW - 600), BODY, "too old"),
        (_headers(sign(SECRET, "evt-1", NOW, BODY), timestamp=0) | {"Webhook-Timestamp": "ayer"}, BODY, "timestamp"),
        ({"webhook-id": "evt-1"}, BODY, "Missing header webhook-timestamp"),
        (_headers(sign(SECRET, "evt-2", NOW, BODY), message_id="evt-2"), BODY, "not the event"),
        (_headers(sign(SECRET, "evt-1", NOW, b"nope")), b"nope", "not JSON"),
    ],
)
def test_anything_else_is_refused(headers: dict[str, str], body: bytes, message: str) -> None:
    with pytest.raises(WebhookVerificationError, match=message):
        verify_webhook(SECRET, headers, body, now=NOW)


def test_a_malformed_secret_is_a_configuration_error() -> None:
    with pytest.raises(ValueError, match="whsec_"):
        sign("whsec_not base64!", "evt-1", NOW, BODY)
