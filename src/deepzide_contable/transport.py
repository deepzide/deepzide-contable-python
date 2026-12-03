"""HTTP transport: one request in, one response out. Replaceable for tests or another HTTP library.

The default transport uses the standard library (no dependencies) and never follows redirects: a
redirect is returned as it came, so a credential never travels to a host it was not meant for.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

_MAX_BODY = 16 * 1024 * 1024


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: Mapping[str, str] = field(default_factory=dict)
    body: bytes = b""

    def header(self, name: str) -> str | None:
        wanted = name.lower()
        return next((value for key, value in self.headers.items() if key.lower() == wanted), None)


class Transport(Protocol):
    """Send one HTTP request. Raise ``OSError`` (or a subclass) when the server cannot be reached."""

    def __call__(
        self, method: str, url: str, *, headers: Mapping[str, str], body: bytes | None, timeout: float
    ) -> HttpResponse: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class UrllibTransport:
    """The default transport, on ``urllib`` (standard library)."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_NoRedirect)

    def __call__(
        self, method: str, url: str, *, headers: Mapping[str, str], body: bytes | None, timeout: float
    ) -> HttpResponse:
        request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)  # noqa: S310
        try:
            with self._opener.open(request, timeout=timeout) as response:  # nosec B310 - the configured base URL
                return HttpResponse(response.status, dict(response.headers.items()), response.read(_MAX_BODY))
        except urllib.error.HTTPError as error:  # 4xx, 5xx and redirects come back as responses
            content = error.read(_MAX_BODY) if error.fp is not None else b""
            return HttpResponse(error.code, dict(error.headers.items()) if error.headers else {}, content)
