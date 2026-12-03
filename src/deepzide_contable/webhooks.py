"""Receiving the service's webhooks: verify them before trusting a single byte (Standard Webhooks).

The service signs ``<webhook-id>.<webhook-timestamp>.<body>`` with HMAC-SHA256 and the subscription's
secret (``whsec_<base64>``) and sends ``webhook-signature: v1,<base64>``; during the 24 hours after a
rotation there are two signatures, separated by a space. The receiver must:

1. verify the signature over the **raw** body (before parsing it) and the timestamp (5 minutes);
2. be idempotent by ``webhook-id``: the same event may arrive more than once;
3. answer 2xx once applied, 409 when it lacks a dependency (the service retries), quickly (10 s).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import time
from collections.abc import Mapping, Sequence
from typing import cast

from deepzide_contable.errors import WebhookVerificationError
from deepzide_contable.types import Sobre

PREFIX = "whsec_"
#: How old (or how far in the future) a webhook may be: older ones are replays.
TOLERANCE_SECONDS = 5 * 60


def _key(secret: str) -> bytes:
    try:
        return base64.b64decode(secret.removeprefix(PREFIX), validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError("A webhook secret is 'whsec_' followed by base64.") from error


def sign(secret: str, message_id: str, timestamp: int, body: bytes) -> str:
    """The ``v1`` signature of a message (what the service sends; useful in the receiver's tests)."""
    content = f"{message_id}.{timestamp}.".encode() + body
    return "v1," + base64.b64encode(hmac.new(_key(secret), content, hashlib.sha256).digest()).decode()


def _header(headers: Mapping[str, str], name: str) -> str:
    wanted = name.lower()
    for key, value in headers.items():
        if key.lower() == wanted:
            return value
    raise WebhookVerificationError(f"Missing header {name}.")


def verify(
    secrets: str | Sequence[str],
    headers: Mapping[str, str],
    body: bytes,
    *,
    tolerance: int = TOLERANCE_SECONDS,
    now: float | None = None,
) -> Sobre:
    """Check the signature and the timestamp, and return the event (``Sobre``).

    ``secrets``: the subscription's secret, or several (the current and the previous one while you
    rotate it on your side). ``headers``: the request's headers, any case. ``body``: the raw bytes.
    Raises ``WebhookVerificationError``; answer 400 then.
    """
    message_id = _header(headers, "webhook-id")
    raw_timestamp = _header(headers, "webhook-timestamp")
    signatures = _header(headers, "webhook-signature").split()
    try:
        timestamp = int(raw_timestamp)
    except ValueError as error:
        raise WebhookVerificationError("Invalid webhook-timestamp.") from error
    current = time.time() if now is None else now
    if abs(current - timestamp) > tolerance:
        raise WebhookVerificationError("The webhook timestamp is too old or in the future.")
    keys = [secrets] if isinstance(secrets, str) else list(secrets)
    expected = [sign(secret, message_id, timestamp, body).split(",", 1)[1] for secret in keys]
    received = [item.split(",", 1)[1] for item in signatures if item.startswith("v1,")]
    if not any(hmac.compare_digest(mine, theirs) for mine in expected for theirs in received):
        raise WebhookVerificationError("The webhook signature does not match.")
    try:
        event = json.loads(body)
    except ValueError as error:
        raise WebhookVerificationError("The webhook body is not JSON.") from error
    if not isinstance(event, dict) or event.get("id") != message_id:
        raise WebhookVerificationError("The body is not the event the headers announce.")
    return cast(Sobre, event)
