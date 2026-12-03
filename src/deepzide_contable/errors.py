"""Errors of the Connector SDK. Every API refusal is a ``ConnectorError`` with the contract's ``codigo``.

The service answers ``application/problem+json`` (RFC 9457): ``{type, title, status, codigo, detail}``,
plus ``errores: [{campo, mensaje}]`` on a validation error (422). The token endpoint answers the
OAuth2 errors of RFC 6749 (``invalid_client``…), which also come here as ``codigo``.
"""

from __future__ import annotations

from typing import Any


class ConnectorError(Exception):
    """The service refused the request (or could not be reached: ``TransportError``)."""

    def __init__(
        self,
        message: str,
        *,
        status: int = 0,
        codigo: str = "",
        errores: list[dict[str, str]] | None = None,
        body: Any = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.codigo = codigo
        self.errores = errores or []
        self.body = body
        self.retry_after = retry_after

    def __str__(self) -> str:
        head = f"{self.status} {self.codigo}".strip() if self.status else self.codigo
        return f"{head}: {self.args[0]}" if head else str(self.args[0])


class TransportError(ConnectorError):
    """The service could not be reached (network, DNS, timeout) after every retry."""


class AuthenticationError(ConnectorError):
    """401: wrong client id or secret, a revoked credential, or a token the service no longer accepts."""


class PermissionDeniedError(ConnectorError):
    """403: the credential lacks the scope, or may not act on that legal entity (``SIN_PERMISO``…)."""


class NotFoundError(ConnectorError):
    """404 (``NO_ENCONTRADO``): unknown, or of another organization or legal entity."""


class ConflictError(ConnectorError):
    """409: ``IDEMPOTENCIA_CONFLICTO``, ``DOCUMENTO_REGISTRADO``, a tax id held by another counterparty…"""


class ValidationError(ConnectorError):
    """422: the body breaks the contract; ``errores`` lists ``{campo, mensaje}``."""


class LockedError(ConnectorError):
    """423 (``PERIODO_CERRADO``): the accounting period of the document is closed."""


class RateLimitedError(ConnectorError):
    """429 after every retry: wait ``retry_after`` seconds."""


class ServerError(ConnectorError):
    """5xx after every retry."""


class WebhookVerificationError(Exception):
    """A webhook whose signature, timestamp or headers do not verify: answer 400 and ignore it."""


_BY_STATUS: dict[int, type[ConnectorError]] = {
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    409: ConflictError,
    422: ValidationError,
    423: LockedError,
    429: RateLimitedError,
}


def error_for(status: int, body: Any, retry_after: float | None = None) -> ConnectorError:
    """Build the error of a refused response from its status and (problem or OAuth2) body."""
    problem = body if isinstance(body, dict) else {}
    codigo = str(problem.get("codigo") or problem.get("error") or "")
    message = str(problem.get("detail") or problem.get("error_description") or problem.get("title") or f"HTTP {status}")
    errores = problem.get("errores") if isinstance(problem.get("errores"), list) else None
    if status >= 500:  # noqa: PLR2004
        kind: type[ConnectorError] = ServerError
    else:
        kind = _BY_STATUS.get(status, ConnectorError)
    return kind(message, status=status, codigo=codigo, errores=errores, body=body, retry_after=retry_after)
