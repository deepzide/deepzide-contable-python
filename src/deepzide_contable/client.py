"""The Connector SDK client: one per connected system (one OAuth2 credential).

What it does so the connected system does not have to:

* gets the access token (OAuth2 client credentials) and renews it before it expires, or once
  when the service answers 401;
* sends ``DZ-Razon-Social``, ``Idempotency-Key`` (a stable key derived from the document's origin and
  version when none is given, so a retry after a crash is never a second document) and JSON with
  amounts and dates as the contract's text;
* retries what may pass (network errors, 408, 429 with ``Retry-After``, 5xx) with exponential backoff,
  always with the same idempotency key;
* turns every refusal into a ``ConnectorError`` with the contract's ``codigo``;
* walks the cursor pages of the lists.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import random
import threading
import time
import urllib.parse
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, cast

from deepzide_contable import __version__
from deepzide_contable.errors import ConnectorError, TransportError, error_for
from deepzide_contable.transport import HttpResponse, Transport, UrllibTransport
from deepzide_contable.types import (
    AccesoWeb,
    AccesoWebEntrada,
    Acuse,
    BaseComparacion,
    CentroCosto,
    CentroCostoReplica,
    ConciliacionOrdenCompra,
    Correccion,
    Cuenta,
    Documento,
    DocumentoEntrada,
    Emision,
    EmisionEntrada,
    EventoEntrada,
    EventoRecibido,
    LecturaGastos,
    LecturaMes,
    LecturaResultado,
    LecturaTesoreria,
    MapeoTesoreria,
    MapeoUnidad,
    MovimientoTesoreriaEntrada,
    OrdenCompra,
    PartidaAbierta,
    Remito,
    ResultadoRemito,
    ResultadoTesoreria,
    Sobre,
    Suscripcion,
    Tercero,
)

#: Answers that may pass by trying again (the same idempotency key makes a retried POST safe).
RETRYABLE = frozenset({408, 429, 500, 502, 503, 504})
#: Renew the token this long before it expires.
TOKEN_MARGIN_SECONDS = 60
MAX_BACKOFF_SECONDS = 30.0


def _to_json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, dt.datetime | dt.date):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


def encode(payload: Any) -> bytes:
    """JSON with the contract's conventions: ``Decimal`` as decimal text, dates in ISO 8601."""
    return json.dumps(payload, default=_to_json, ensure_ascii=False, separators=(",", ":")).encode()


def _query_value(value: Any) -> str:
    if isinstance(value, dt.datetime | dt.date):
        return value.isoformat()
    return str(value)


def _segment(value: str) -> str:
    """One path segment: an external id may hold any character."""
    return urllib.parse.quote(value, safe="")


def stable_key(*parts: object) -> str:
    """An idempotency key from stable parts (at most 128 characters, as the contract allows)."""
    key = ":".join(str(part) for part in parts)
    return key if len(key) <= 128 else f"{key[:63]}:{uuid.uuid5(uuid.NAMESPACE_URL, key).hex}"  # noqa: PLR2004


@dataclass(frozen=True)
class ApiResponse:
    status: int
    data: Any
    headers: Mapping[str, str]


@dataclass(frozen=True)
class DocumentResult:
    """``POST /v1/documentos``: the document and how the service took it."""

    documento: Documento
    #: 202: a new document. 200: the same origin again (unchanged or a newer version), or the same
    #: voucher from another source (kept as an origin pending merge).
    status: int

    @property
    def created(self) -> bool:
        return self.status == 202  # noqa: PLR2004


@dataclass(frozen=True)
class EmissionResult:
    """``POST /v1/emisiones``: the emission and how the service took it."""

    emision: Emision
    #: 202: accepted now, issued in the background. 200: the same origin again (the first emission).
    status: int

    @property
    def created(self) -> bool:
        return self.status == 202  # noqa: PLR2004


@dataclass(frozen=True)
class ReplicaResult:
    tercero: dict[str, Any]
    #: 201 when the counterparty was created, 200 when updated (or an older version was ignored).
    status: int

    @property
    def created(self) -> bool:
        return self.status == 201  # noqa: PLR2004


@dataclass(frozen=True)
class PurchaseOrderResult:
    #: The order's three-way match as the books have it after the replica.
    conciliacion: ConciliacionOrdenCompra
    #: 201 when the order was created, 200 when updated (or an older version was ignored).
    status: int

    @property
    def created(self) -> bool:
        return self.status == 201  # noqa: PLR2004


@dataclass(frozen=True)
class GoodsReceiptResult:
    #: ``id`` and the match of its order (``None`` while the order has not arrived).
    remito: ResultadoRemito
    status: int

    @property
    def created(self) -> bool:
        return self.status == 201  # noqa: PLR2004


@dataclass(frozen=True)
class CostCenterResult:
    centro: CentroCosto
    #: 201 when the cost center was created, 200 when updated.
    status: int

    @property
    def created(self) -> bool:
        return self.status == 201  # noqa: PLR2004


@dataclass(frozen=True)
class ErpEventResult:
    """``POST /v1/eventos-erp``: the receipt and whether the event is new."""

    evento: EventoRecibido
    #: 202: received now, processed in the background. 200: the same event had already arrived.
    status: int

    @property
    def created(self) -> bool:
        return self.status == 202  # noqa: PLR2004


@dataclass(frozen=True)
class TreasuryResult:
    """``POST /v1/cobros`` or ``/v1/pagos``: the movement as the books have it, and how the service took it."""

    resultado: ResultadoTesoreria
    #: 201: registered now. 200: the same origin again, or (collections) the books already had it from the bank
    #: (``resultado["resultado"] == "conciliado"``).
    status: int

    @property
    def created(self) -> bool:
        return self.status == 201  # noqa: PLR2004


@dataclass(frozen=True)
class EventPage:
    eventos: list[Sobre]
    #: Pass it as ``desde_secuencia`` next time (it is exclusive).
    ultima_secuencia: int


class _Token:
    """The access token, shared by the clients of one credential (``for_legal_entity``)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.value = ""
        self.expires_at = 0.0


class ConnectorClient:
    """Client of ``/api/connector`` for one connected system.

    ``base_url`` is the connector's root, e.g. ``https://contable.example.com/api/connector``.
    ``legal_entity_id`` is the default ``DZ-Razon-Social``; every call may override it.
    """

    def __init__(
        self,
        base_url: str,
        client_id: str,
        client_secret: str,
        *,
        legal_entity_id: str | uuid.UUID | None = None,
        scope: Sequence[str] | None = None,
        timeout: float = 30.0,
        max_retries: int = 3,
        transport: Transport | None = None,
        user_agent: str = "",
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client_id = client_id
        self._client_secret = client_secret
        self.legal_entity_id = str(legal_entity_id) if legal_entity_id else None
        self._scope = " ".join(scope) if scope else ""
        self.timeout = timeout
        self.max_retries = max_retries
        self._transport: Transport = transport or UrllibTransport()
        self._user_agent = f"{user_agent} deepzide-contable-python/{__version__}".strip()
        self._sleep = sleep
        self._clock = clock
        self._token = _Token()
        self.documents = Documents(self)
        self.counterparties = Counterparties(self)
        self.masters = Masters(self)
        self.purchases = Purchases(self)
        self.events = Events(self)
        self.erp_events = ErpEvents(self)
        self.subscriptions = Subscriptions(self)
        self.emissions = Emissions(self)
        self.reading = Reading(self)
        self.treasury = Treasury(self)
        self.web_access = WebAccess(self)

    def for_legal_entity(self, legal_entity_id: str | uuid.UUID) -> ConnectorClient:
        """The same client (and token) with another default legal entity."""
        other = object.__new__(ConnectorClient)
        other.__dict__.update(self.__dict__)
        other.legal_entity_id = str(legal_entity_id)
        other.documents, other.counterparties = Documents(other), Counterparties(other)
        other.masters, other.events, other.subscriptions = Masters(other), Events(other), Subscriptions(other)
        other.emissions, other.reading, other.treasury = Emissions(other), Reading(other), Treasury(other)
        return other

    # --- Transport, retries and errors --------------------------------------------------------

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, MAX_BACKOFF_SECONDS * 4)
        jitter = random.uniform(0, 0.25)  # noqa: S311  # nosec B311 - spreads retries, not security
        return min(MAX_BACKOFF_SECONDS, 0.5 * 2.0**attempt) + jitter

    @staticmethod
    def _retry_after(response: HttpResponse) -> float | None:
        value = response.header("Retry-After")
        try:
            return max(0.0, float(value)) if value else None
        except ValueError:
            return None

    @staticmethod
    def _decode(response: HttpResponse) -> Any:
        if not response.body:
            return None
        try:
            return json.loads(response.body)
        except ValueError:
            return response.body.decode(errors="replace")

    def _send(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None, *, authorize: bool
    ) -> HttpResponse:
        renewed = False
        attempt = 0
        while True:
            if authorize:
                headers["Authorization"] = f"Bearer {self._access_token()}"
            try:
                response = self._transport(method, url, headers=headers, body=body, timeout=self.timeout)
            except OSError as error:
                if attempt >= self.max_retries:
                    raise TransportError(f"Could not reach {url}: {error}") from error
                self._sleep(self._backoff(attempt, None))
                attempt += 1
                continue
            if response.status == 401 and authorize and not renewed:  # noqa: PLR2004
                self._access_token(force=True)  # revoked or expired early: one fresh token
                renewed = True
                continue
            if response.status in RETRYABLE and attempt < self.max_retries:
                self._sleep(self._backoff(attempt, self._retry_after(response)))
                attempt += 1
                continue
            return response

    def _raise_for(self, response: HttpResponse) -> None:
        if response.status >= 400:  # noqa: PLR2004
            raise error_for(response.status, self._decode(response), self._retry_after(response))

    def _access_token(self, *, force: bool = False) -> str:
        token = self._token
        with token.lock:
            if force or not token.value or self._clock() >= token.expires_at - TOKEN_MARGIN_SECONDS:
                basic = base64.b64encode(f"{self._client_id}:{self._client_secret}".encode()).decode()
                form = {"grant_type": "client_credentials", **({"scope": self._scope} if self._scope else {})}
                headers = {
                    "Authorization": f"Basic {basic}",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "application/json",
                    "User-Agent": self._user_agent,
                }
                body = urllib.parse.urlencode(form).encode()
                response = self._send("POST", f"{self.base_url}/oauth/token", headers, body, authorize=False)
                self._raise_for(response)
                granted = self._decode(response)
                if not isinstance(granted, dict) or "access_token" not in granted:
                    raise ConnectorError("The token endpoint answered without an access token.", status=200)
                token.value = str(granted["access_token"])
                token.expires_at = self._clock() + float(granted.get("expires_in") or 900)
            return token.value

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json_body: Any = None,
        idempotency_key: str | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
        with_legal_entity: bool = True,
        accept: str = "application/json",
    ) -> ApiResponse:
        """One call to ``/api/connector/<path>``; raises ``ConnectorError`` when refused. With another
        ``accept`` than JSON, ``data`` is the body's bytes (a PDF, for example)."""
        query = {key: _query_value(value) for key, value in (params or {}).items() if value is not None}
        url = f"{self.base_url}/{path.lstrip('/')}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        headers = {"Accept": accept, "User-Agent": self._user_agent}
        if with_legal_entity:
            entity = legal_entity_id or self.legal_entity_id
            if not entity:
                raise ValueError("This operation needs a legal entity: pass legal_entity_id.")
            headers["DZ-Razon-Social"] = str(entity)
        body = None
        if json_body is not None:
            body = encode(json_body)
            headers["Content-Type"] = "application/json"
        if method == "POST":
            headers["Idempotency-Key"] = idempotency_key or uuid.uuid4().hex
        response = self._send(method, url, headers, body, authorize=True)
        self._raise_for(response)
        data = self._decode(response) if accept == "application/json" else response.body
        return ApiResponse(response.status, data, response.headers)

    def paginate(self, path: str, params: Mapping[str, Any], **options: Any) -> Iterator[Any]:
        """Every item of a cursor list (``{datos, siguiente}``), page after page."""
        query = dict(params)
        while True:
            page = self.request("GET", path, params=query, **options).data
            yield from page["datos"]
            following = page.get("siguiente")
            if not following:
                return
            query["cursor"] = urllib.parse.unquote(following)


class _Resource:
    def __init__(self, client: ConnectorClient) -> None:
        self._client = client


class Documents(_Resource):
    """``/v1/documentos``: vouchers into the service, and their accounting state back."""

    def create(
        self,
        documento: DocumentoEntrada,
        *,
        idempotency_key: str | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> DocumentResult:
        """Send a voucher. Without a key, the key is ``documento:<sistema>:<id_externo>:v<version>``:
        sending the same version again (after a crash, from a retry job) returns the same answer."""
        origin = documento["origen"]
        key = idempotency_key or stable_key(
            "documento", origin["sistema"], origin["id_externo"], f"v{documento['version_externa']}"
        )
        response = self._client.request(
            "POST", "v1/documentos", json_body=documento, idempotency_key=key, legal_entity_id=legal_entity_id
        )
        return DocumentResult(cast(Documento, response.data), response.status)

    def get(self, documento_id: str | uuid.UUID, *, legal_entity_id: str | uuid.UUID | None = None) -> Documento:
        path = f"v1/documentos/{documento_id}"
        return cast(Documento, self._client.request("GET", path, legal_entity_id=legal_entity_id).data)

    def find_by_external_id(
        self, sistema: str, id_externo: str, *, legal_entity_id: str | uuid.UUID | None = None
    ) -> Documento | None:
        """The document a system sent with that id, or ``None`` when it is not in the legal entity."""
        path = f"v1/documentos/externo/{urllib.parse.quote(sistema, safe='')}/{urllib.parse.quote(id_externo, safe='')}"
        try:
            return cast(Documento, self._client.request("GET", path, legal_entity_id=legal_entity_id).data)
        except ConnectorError as error:
            if error.status == 404:  # noqa: PLR2004
                return None
            raise

    def list(
        self,
        *,
        estado_contable: str | None = None,
        tipo: str | None = None,
        modificado_desde: dt.datetime | str | None = None,
        page_size: int = 100,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> Iterator[Documento]:
        params = {
            "estado_contable": estado_contable,
            "tipo": tipo,
            "modificado_desde": modificado_desde,
            "limite": page_size,
        }
        return self._client.paginate("v1/documentos", params, legal_entity_id=legal_entity_id)

    def correct(
        self,
        documento_id: str | uuid.UUID,
        correccion: Correccion,
        *,
        idempotency_key: str | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> Documento:
        """Reclassify lines (cost center, location, suggested account). Amounts go in a credit or debit note."""
        key = idempotency_key or stable_key("correccion", documento_id, f"v{correccion['version_externa']}")
        response = self._client.request(
            "POST",
            f"v1/documentos/{documento_id}/correcciones",
            json_body=correccion,
            idempotency_key=key,
            legal_entity_id=legal_entity_id,
        )
        return cast(Documento, response.data)

    def acknowledge(
        self,
        documento_id: str | uuid.UUID,
        acuse: Acuse,
        *,
        idempotency_key: str | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> dict[str, Any]:
        """Confirm the system applied a posted document (its distribution becomes ``distribuido``)."""
        key = idempotency_key or stable_key("acuse", documento_id, acuse["destino"])
        response = self._client.request(
            "POST",
            f"v1/documentos/{documento_id}/acuse",
            json_body=acuse,
            idempotency_key=key,
            legal_entity_id=legal_entity_id,
        )
        return cast(dict[str, Any], response.data)


class Emissions(_Resource):
    """``/v1/emisiones``: issue CFE through the legal entity's e-invoicing provider (never named)."""

    def create(
        self,
        emision: EmisionEntrada,
        *,
        idempotency_key: str | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> EmissionResult:
        """Ask for a CFE. Without a key, the key is ``emision:<sistema>:<id_externo>``; the service also
        answers the first emission for the same origin, so a voucher is never issued twice."""
        origin = emision["origen"]
        key = idempotency_key or stable_key("emision", origin["sistema"], origin["id_externo"])
        response = self._client.request(
            "POST", "v1/emisiones", json_body=emision, idempotency_key=key, legal_entity_id=legal_entity_id
        )
        return EmissionResult(cast(Emision, response.data), response.status)

    def get(self, emision_id: str | uuid.UUID, *, legal_entity_id: str | uuid.UUID | None = None) -> Emision:
        """The emission and its status (``enviada`` until the tax authority decides)."""
        path = f"v1/emisiones/{emision_id}"
        return cast(Emision, self._client.request("GET", path, legal_entity_id=legal_entity_id).data)

    def pdf(
        self,
        emision_id: str | uuid.UUID,
        *,
        formato: Literal["a4", "ticket"] = "a4",
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> bytes:
        """The printed form of an issued CFE (asked to the provider each time). ``ConnectorError`` with
        ``EMISION_NO_EMITIDA`` while it is not issued yet, ``PROVEEDOR_NO_DISPONIBLE`` (503) to retry later."""
        response = self._client.request(
            "GET",
            f"v1/emisiones/{emision_id}/pdf",
            params={"formato": formato},
            legal_entity_id=legal_entity_id,
            accept="application/pdf",
        )
        return bytes(response.data)


class Counterparties(_Resource):
    """``/v1/terceros``: clients and suppliers replicated from the connected system."""

    def replicate(
        self,
        sistema: str,
        id_externo: str,
        tercero: Tercero,
        *,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> ReplicaResult:
        """Create or update the replica (an older ``version_externa`` is ignored by the service)."""
        path = f"v1/terceros/{urllib.parse.quote(sistema, safe='')}/{urllib.parse.quote(id_externo, safe='')}"
        response = self._client.request("PUT", path, json_body=tercero, legal_entity_id=legal_entity_id)
        return ReplicaResult(cast(dict[str, Any], response.data), response.status)

    def list(
        self,
        *,
        id_fiscal: str | None = None,
        page_size: int = 100,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> Iterator[dict[str, Any]]:
        params = {"id_fiscal": id_fiscal, "limite": page_size}
        return self._client.paginate("v1/terceros", params, legal_entity_id=legal_entity_id)


class Purchases(_Resource):
    """``/v1/ordenes-compra`` and ``/v1/remitos``: purchase orders and goods receipts for the three-way match.

    The supplier must be replicated first (``client.counterparties.replicate``). The result of the match also
    arrives as ``orden_compra.conciliada`` each time it changes.
    """

    def replicate_order(
        self,
        sistema: str,
        id_externo: str,
        orden: OrdenCompra,
        *,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> PurchaseOrderResult:
        """Create or update the order (an older ``version_externa`` is ignored by the service)."""
        path = f"v1/ordenes-compra/{urllib.parse.quote(sistema, safe='')}/{urllib.parse.quote(id_externo, safe='')}"
        response = self._client.request("PUT", path, json_body=orden, legal_entity_id=legal_entity_id)
        return PurchaseOrderResult(cast(ConciliacionOrdenCompra, response.data), response.status)

    def replicate_receipt(
        self,
        sistema: str,
        id_externo: str,
        remito: Remito,
        *,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> GoodsReceiptResult:
        """Create or update the receipt; one that names an order that has not arrived waits for it."""
        path = f"v1/remitos/{urllib.parse.quote(sistema, safe='')}/{urllib.parse.quote(id_externo, safe='')}"
        response = self._client.request("PUT", path, json_body=remito, legal_entity_id=legal_entity_id)
        return GoodsReceiptResult(cast(ResultadoRemito, response.data), response.status)


class Masters(_Resource):
    """Chart of accounts, cost centers and the mapping of the system's locations."""

    def chart_of_accounts(self, *, legal_entity_id: str | uuid.UUID | None = None) -> list[Cuenta]:
        return cast(list[Cuenta], self._client.request("GET", "v1/plan-cuentas", legal_entity_id=legal_entity_id).data)

    def cost_centers(self, *, legal_entity_id: str | uuid.UUID | None = None) -> list[CentroCosto]:
        response = self._client.request("GET", "v1/centros-costo", legal_entity_id=legal_entity_id)
        return cast(list[CentroCosto], response.data)

    def replicate_cost_center(
        self, codigo: str, centro: CentroCostoReplica, *, legal_entity_id: str | uuid.UUID | None = None
    ) -> CostCenterResult:
        """Create or update a cost center by its code: rename, move (from ``vigente_desde``) or (in)activate it.

        Only when the organization chose the ERP as keeper of its cost centers; otherwise ``ConflictError`` with
        ``codigo`` ``ESTRUCTURA_DEL_SERVICIO``.
        """
        path = f"v1/centros-costo/{urllib.parse.quote(codigo, safe='')}"
        response = self._client.request("PUT", path, json_body=centro, legal_entity_id=legal_entity_id)
        return CostCenterResult(cast(CentroCosto, response.data), response.status)

    def map_treasury(self, mapeos: Sequence[MapeoTesoreria]) -> list[dict[str, Any]]:
        """Assign each cash desk or bank account (``cuenta_tesoreria``) to a treasury account of the books;
        repeating it replaces the mapping. Collections and refunds need it."""
        response = self._client.request("PUT", "v1/mapeos/tesoreria", json_body=list(mapeos), with_legal_entity=False)
        return cast(list[dict[str, Any]], response.data)

    def map_units(self, mapeos: Sequence[MapeoUnidad]) -> list[dict[str, Any]]:
        """Assign each location (``unidad_externa``) to a legal entity; repeating it replaces the mapping."""
        response = self._client.request("PUT", "v1/mapeos/unidades", json_body=list(mapeos), with_legal_entity=False)
        return cast(list[dict[str, Any]], response.data)


class WebAccess(_Resource):
    """``/v1/accesos-web`` (scope ``contable.acceso_web``): single sign-on into the accountant's web interface for a
    person already signed in to the ERP."""

    def create(self, acceso: AccesoWebEntrada) -> AccesoWeb:
        """A one-time URL that opens the web interface with the person's session (``url``, valid ``expira_en``
        seconds). Every call gives a new ticket, so open it right away and never cache it.

        ``NotFoundError`` with ``CUENTA_NO_ENCONTRADA`` when no account of the organization has that email;
        ``ConflictError`` with ``SIN_INTERFAZ_WEB`` (the organization has no web address configured) or
        ``EMBEBIDO_NO_HABILITADO`` (``modo="embebido"`` and the credential has no origins to embed).
        """
        response = self._client.request("POST", "v1/accesos-web", json_body=acceso, with_legal_entity=False)
        return cast(AccesoWeb, response.data)


class Reading(_Resource):
    """``/v1/lectura``: what the system's dashboards show of the books (posted entries, functional currency).

    Needs the ``contable.lectura.leer`` scope.
    """

    def result(
        self,
        desde: dt.date | str,
        hasta: dt.date | str,
        *,
        centro_costo_id: str | uuid.UUID | None = None,
        comparar_con: BaseComparacion | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> LecturaResultado:
        """Sales, cost of sales, expenses and result of the range, compared with ``comparar_con``."""
        params = {"desde": desde, "hasta": hasta, "centro_costo_id": centro_costo_id, "comparar_con": comparar_con}
        response = self._client.request("GET", "v1/lectura/resultado", params=params, legal_entity_id=legal_entity_id)
        return cast(LecturaResultado, response.data)

    def expenses(
        self,
        desde: dt.date | str,
        hasta: dt.date | str,
        *,
        centro_costo_id: str | uuid.UUID | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> LecturaGastos:
        """The expenses of the range per account and cost center, and the count of unusual purchases."""
        params = {"desde": desde, "hasta": hasta, "centro_costo_id": centro_costo_id}
        response = self._client.request("GET", "v1/lectura/gastos", params=params, legal_entity_id=legal_entity_id)
        return cast(LecturaGastos, response.data)

    def month(self, anio: int, mes: int, *, legal_entity_id: str | uuid.UUID | None = None) -> LecturaMes:
        """Where the books of a month stand: its period, its documents and its withholding returns."""
        params = {"anio": anio, "mes": mes}
        response = self._client.request("GET", "v1/lectura/mes", params=params, legal_entity_id=legal_entity_id)
        return cast(LecturaMes, response.data)

    def cash(
        self, desde: dt.date | str, hasta: dt.date | str, *, legal_entity_id: str | uuid.UUID | None = None
    ) -> LecturaTesoreria:
        """Collected and paid each month of the range (at most 24 months), in the functional currency."""
        params = {"desde": desde, "hasta": hasta}
        response = self._client.request("GET", "v1/lectura/tesoreria", params=params, legal_entity_id=legal_entity_id)
        return cast(LecturaTesoreria, response.data)


class Treasury(_Resource):
    """Open items (``contable.tesoreria.leer``), and the collections and refunds the system made
    (``contable.tesoreria.escribir``)."""

    def collect(
        self,
        movimiento: MovimientoTesoreriaEntrada,
        *,
        idempotency_key: str | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> TreasuryResult:
        """Register a collection (``POST /v1/cobros``). If the books already have it from the bank, it is linked
        (``conciliado``, 200) instead of posted twice. Without a key, the key is ``cobro:<sistema>:<id_externo>``.

        ``ValidationError`` with ``CUENTA_TESORERIA_NO_MAPEADA`` or ``TERCERO_NO_REPLICADO`` when a mapping or a
        replica is missing.
        """
        return self._send("cobros", movimiento, idempotency_key, legal_entity_id)

    def refund(
        self,
        movimiento: MovimientoTesoreriaEntrada,
        *,
        idempotency_key: str | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> TreasuryResult:
        """Register money given back to a customer (``POST /v1/pagos`` with ``devolucion``): applied to the credit
        notes it names, then to the customer's money on account."""
        return self._send("pagos", {**movimiento, "devolucion": True}, idempotency_key, legal_entity_id)

    def _send(
        self,
        kind: Literal["cobros", "pagos"],
        movimiento: MovimientoTesoreriaEntrada,
        idempotency_key: str | None,
        legal_entity_id: str | uuid.UUID | None,
    ) -> TreasuryResult:
        origin = movimiento["origen"]
        key = idempotency_key or stable_key(kind[:-1], origin["sistema"], origin["id_externo"])
        path = "v1/cobros" if kind == "cobros" else "v1/pagos"
        response = self._client.request(
            "POST", path, json_body=movimiento, idempotency_key=key, legal_entity_id=legal_entity_id
        )
        return TreasuryResult(cast(ResultadoTesoreria, response.data), response.status)

    def collection(
        self, sistema: str, id_externo: str, *, legal_entity_id: str | uuid.UUID | None = None
    ) -> ResultadoTesoreria:
        """A collection the system sent, as the books have it now (``pendientes`` applied or not yet)."""
        return self._get("cobros", sistema, id_externo, legal_entity_id)

    def refund_status(
        self, sistema: str, id_externo: str, *, legal_entity_id: str | uuid.UUID | None = None
    ) -> ResultadoTesoreria:
        return self._get("pagos", sistema, id_externo, legal_entity_id)

    def _get(
        self, kind: str, sistema: str, id_externo: str, legal_entity_id: str | uuid.UUID | None
    ) -> ResultadoTesoreria:
        who, what = _segment(sistema), _segment(id_externo)
        path = f"v1/cobros/{who}/{what}" if kind == "cobros" else f"v1/pagos/{who}/{what}"
        return cast(ResultadoTesoreria, self._client.request("GET", path, legal_entity_id=legal_entity_id).data)

    def cancel_collection(
        self,
        sistema: str,
        id_externo: str,
        *,
        fecha: dt.date | str | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> ResultadoTesoreria:
        """Cancel a collection with its reversing entry (on ``fecha``, default today): the customer owes it again.
        ``ConflictError`` with ``COBRO_CONCILIADO`` when the bank already reconciled it."""
        return self._cancel("cobros", sistema, id_externo, fecha, legal_entity_id)

    def cancel_refund(
        self,
        sistema: str,
        id_externo: str,
        *,
        fecha: dt.date | str | None = None,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> ResultadoTesoreria:
        return self._cancel("pagos", sistema, id_externo, fecha, legal_entity_id)

    def _cancel(
        self,
        kind: str,
        sistema: str,
        id_externo: str,
        fecha: dt.date | str | None,
        legal_entity_id: str | uuid.UUID | None,
    ) -> ResultadoTesoreria:
        who, what = _segment(sistema), _segment(id_externo)
        path = f"v1/cobros/{who}/{what}/anular" if kind == "cobros" else f"v1/pagos/{who}/{what}/anular"
        body = {} if fecha is None else {"fecha": fecha}
        key = stable_key("anular", kind, sistema, id_externo)
        response = self._client.request(
            "POST", path, json_body=body, idempotency_key=key, legal_entity_id=legal_entity_id
        )
        return cast(ResultadoTesoreria, response.data)

    def open_items(
        self,
        *,
        lado: Literal["cobrar", "pagar"] | None = None,
        tercero_id_externo: str | None = None,
        id_fiscal: str | None = None,
        page_size: int = 100,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> Iterator[PartidaAbierta]:
        """Every charge with a balance, page after page. ``tercero_id_externo``: the counterparty's id in the
        calling system (replicated with ``counterparties.replicate``); an unknown one lists nothing."""
        params = {"lado": lado, "tercero_id_externo": tercero_id_externo, "id_fiscal": id_fiscal, "limite": page_size}
        return self._client.paginate("v1/partidas-abiertas", params, legal_entity_id=legal_entity_id)


class Events(_Resource):
    """``GET /v1/eventos``: read the events instead of (or besides) receiving webhooks."""

    def page(
        self,
        desde_secuencia: int = 0,
        *,
        tipo: str | None = None,
        limite: int = 100,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> EventPage:
        """The events after ``desde_secuencia`` (exclusive), in order."""
        params = {"desde_secuencia": desde_secuencia, "tipo": tipo, "limite": limite}
        data = self._client.request("GET", "v1/eventos", params=params, legal_entity_id=legal_entity_id).data
        return EventPage(cast(list[Sobre], data["datos"]), int(data["ultima_secuencia"]))

    def iterate(
        self,
        desde_secuencia: int = 0,
        *,
        tipo: str | None = None,
        page_size: int = 100,
        legal_entity_id: str | uuid.UUID | None = None,
    ) -> Iterator[Sobre]:
        """Every event after ``desde_secuencia``, until there are no more. Store each ``secuencia``
        you processed and start from it next time."""
        sequence = desde_secuencia
        while True:
            page = self.page(sequence, tipo=tipo, limite=page_size, legal_entity_id=legal_entity_id)
            yield from page.eventos
            if not page.eventos or page.ultima_secuencia <= sequence:
                return
            sequence = page.ultima_secuencia


class ErpEvents(_Resource):
    """``/v1/eventos-erp``: facts of the ERP that have no endpoint of their own."""

    def send(self, evento: EventoEntrada, *, legal_entity_id: str | uuid.UUID | None = None) -> ErpEventResult:
        """Report an event; its ``id`` is the idempotency key, so sending it again is safe.

        Each type needs the scope of its family. A type the service does not process yet raises
        ``ValidationError`` with ``codigo`` ``TIPO_NO_SOPORTADO``; the same ``id`` with another body,
        ``ConflictError``. ``origen.sistema`` must be the credential's system.
        """
        response = self._client.request(
            "POST",
            "v1/eventos-erp",
            json_body=evento,
            idempotency_key=str(evento["id"]),
            legal_entity_id=legal_entity_id,
        )
        return ErpEventResult(cast(EventoRecibido, response.data), response.status)


class Subscriptions(_Resource):
    """``/v1/suscripciones``: webhooks from the service to the connected system."""

    def create(
        self,
        url: str,
        eventos: Sequence[str],
        *,
        razones_sociales: Sequence[str | uuid.UUID] | None = None,
        idempotency_key: str | None = None,
    ) -> Suscripcion:
        """Subscribe ``url``. The answer's ``secreto`` (``whsec_…``) is shown only once: store it."""
        body: dict[str, Any] = {"url": url, "eventos": list(eventos)}
        if razones_sociales:
            body["razones_sociales"] = [str(entity) for entity in razones_sociales]
        response = self._client.request(
            "POST", "v1/suscripciones", json_body=body, idempotency_key=idempotency_key, with_legal_entity=False
        )
        return cast(Suscripcion, response.data)

    def list(self) -> list[Suscripcion]:
        return cast(list[Suscripcion], self._client.request("GET", "v1/suscripciones", with_legal_entity=False).data)

    def test(self, suscripcion_id: str | uuid.UUID) -> dict[str, Any]:
        """Send a signed ``conector.prueba``: ``{entregado, estado_http, error}``."""
        path = f"v1/suscripciones/{suscripcion_id}/prueba"
        return cast(dict[str, Any], self._client.request("POST", path, with_legal_entity=False).data)

    def rotate_secret(self, suscripcion_id: str | uuid.UUID) -> dict[str, Any]:
        """A new secret (``{secreto, anterior_valido_hasta}``); the old one still signs for 24 hours."""
        path = f"v1/suscripciones/{suscripcion_id}/rotar-secreto"
        return cast(dict[str, Any], self._client.request("POST", path, with_legal_entity=False).data)
