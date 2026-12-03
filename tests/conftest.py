"""A scripted transport: records every request and answers from a queue (no network)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest

from deepzide_contable import ConnectorClient, HttpResponse

BASE = "https://contable.test/api/connector"
ENTITY = "9b2f0000-0000-4000-8000-000000000001"
TOKEN = HttpResponse(200, {}, b'{"access_token": "tok-1", "token_type": "Bearer", "expires_in": 900, "scope": ""}')


@dataclass
class Sent:
    method: str
    url: str
    headers: dict[str, str]
    body: bytes | None

    def json(self) -> Any:
        return json.loads(self.body or b"null")


@dataclass
class FakeTransport:
    responses: list[HttpResponse | OSError] = field(default_factory=list)
    sent: list[Sent] = field(default_factory=list)

    def __call__(
        self, method: str, url: str, *, headers: Mapping[str, str], body: bytes | None, timeout: float
    ) -> HttpResponse:
        self.sent.append(Sent(method, url, dict(headers), body))
        answer = self.responses.pop(0)
        if isinstance(answer, OSError):
            raise answer
        return answer

    @property
    def api(self) -> list[Sent]:
        """The requests other than the token's."""
        return [request for request in self.sent if not request.url.endswith("/oauth/token")]


def reply(status: int, body: Any = None, headers: Mapping[str, str] | None = None) -> HttpResponse:
    content = b"" if body is None else json.dumps(body).encode()
    return HttpResponse(status, dict(headers or {}), content)


@dataclass
class Clock:
    now: float = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def transport() -> FakeTransport:
    return FakeTransport([TOKEN])


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def client(transport: FakeTransport, clock: Clock, sleeps: list[float]) -> ConnectorClient:
    return ConnectorClient(
        BASE,
        "dzc_org_abc",
        "dzs_secret",
        legal_entity_id=ENTITY,
        transport=transport,
        sleep=sleeps.append,
        clock=clock,
        user_agent="uruframe/7.6",
    )
