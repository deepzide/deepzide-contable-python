"""The client: token, headers, idempotency, JSON, retries, errors and cursor pages."""

from __future__ import annotations

import base64
import datetime as dt
import urllib.parse
import uuid
from decimal import Decimal
from typing import Any

import pytest

from deepzide_contable import (
    AuthenticationError,
    ConflictError,
    ConnectorClient,
    LockedError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ServerError,
    TransportError,
    ValidationError,
    stable_key,
)
from deepzide_contable.transport import HttpResponse
from deepzide_contable.types import DocumentoEntrada, EventoEntrada, Referencia
from tests.conftest import BASE, ENTITY, TOKEN, Clock, FakeTransport, reply

DOCUMENT: DocumentoEntrada = {
    "tipo": "factura",
    "direccion": "venta",
    "fiscal": {
        "pais": "UY",
        "tipo_comprobante": "111",
        "serie": "A",
        "numero": "1",
        "fecha_emision": dt.date(2026, 11, 30),
    },
    "tercero": {"sistema": "uruframe", "id_externo": "CLI-1"},
    "moneda": "UYU",
    "totales": {"neto": Decimal("1000.00"), "impuestos": Decimal("220.00"), "total": Decimal("1220.00")},
    "lineas": [
        {
            "descripcion": "Ventana",
            "cantidad": Decimal(1),
            "precio_unitario": Decimal("1000.00"),
            "importe_neto": Decimal("1000.00"),
        }
    ],
    "origen": {"sistema": "uruframe", "id_externo": "INV-9"},
    "version_externa": 3,
}


def test_the_token_is_requested_once_with_basic_auth_and_renewed_before_it_expires(
    client: ConnectorClient, transport: FakeTransport, clock: Clock
) -> None:
    transport.responses += [reply(200, []), reply(200, []), TOKEN, reply(200, [])]

    client.masters.chart_of_accounts()
    client.masters.chart_of_accounts()
    clock.now += 900 - 59  # inside the renewal margin
    client.masters.chart_of_accounts()

    tokens = [request for request in transport.sent if request.url.endswith("/oauth/token")]
    assert len(tokens) == 2
    first = tokens[0]
    assert first.headers["Authorization"] == "Basic " + base64.b64encode(b"dzc_org_abc:dzs_secret").decode()
    assert urllib.parse.parse_qs(first.body.decode()) == {"grant_type": ["client_credentials"]}  # type: ignore[union-attr]
    assert transport.api[0].headers["Authorization"] == "Bearer tok-1"


def test_a_401_renews_the_token_once(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses += [reply(401, {"codigo": "NO_AUTENTICADO"}), TOKEN, reply(200, [])]

    assert client.masters.cost_centers() == []

    transport.responses += [reply(401, {"codigo": "NO_AUTENTICADO"}), TOKEN, reply(401, {"codigo": "NO_AUTENTICADO"})]
    with pytest.raises(AuthenticationError):
        client.masters.cost_centers()


def test_a_wrong_secret_is_an_authentication_error(transport: FakeTransport) -> None:
    transport.responses[:] = [reply(401, {"error": "invalid_client", "error_description": "Unknown client."})]
    client = ConnectorClient(BASE, "dzc_x", "wrong", legal_entity_id=ENTITY, transport=transport)

    with pytest.raises(AuthenticationError) as raised:
        client.masters.cost_centers()

    assert (raised.value.codigo, str(raised.value)) == ("invalid_client", "401 invalid_client: Unknown client.")


def test_a_document_is_sent_with_its_stable_key_and_contract_json(
    client: ConnectorClient, transport: FakeTransport
) -> None:
    transport.responses += [reply(202, {"id": "d-1", "estado_contable": "en_aprobacion"})]

    result = client.documents.create(DOCUMENT)

    request = transport.api[0]
    assert (request.method, request.url) == ("POST", f"{BASE}/v1/documentos")
    assert request.headers["Idempotency-Key"] == "documento:uruframe:INV-9:v3"
    assert request.headers["DZ-Razon-Social"] == ENTITY
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["User-Agent"].startswith("uruframe/7.6 deepzide-contable-python/")
    body = request.json()
    assert body["totales"] == {"neto": "1000.00", "impuestos": "220.00", "total": "1220.00"}
    assert body["fiscal"]["fecha_emision"] == "2026-11-30"
    assert body["lineas"][0]["cantidad"] == "1"
    assert (result.created, result.status, result.documento["id"]) == (True, 202, "d-1")


def test_retries_keep_the_idempotency_key_and_honor_retry_after(
    client: ConnectorClient, transport: FakeTransport, sleeps: list[float]
) -> None:
    transport.responses += [
        ConnectionResetError("reset"),
        reply(429, {"codigo": "LIMITE"}, {"Retry-After": "7"}),
        reply(503, {"codigo": "NO_DISPONIBLE"}),
        reply(200, {"id": "d-1"}),
    ]

    result = client.documents.create(DOCUMENT)

    keys = {request.headers["Idempotency-Key"] for request in transport.api}
    assert (len(transport.api), keys, result.created) == (4, {"documento:uruframe:INV-9:v3"}, False)
    assert sleeps[1] == 7
    assert 0.5 <= sleeps[0] <= 0.75
    assert 2 <= sleeps[2] <= 2.25


def test_retries_end_in_the_error_of_the_last_answer(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses += [reply(502)] * 4

    with pytest.raises(ServerError) as raised:
        client.documents.create(DOCUMENT)
    assert raised.value.status == 502

    transport.responses += [reply(429, {"codigo": "LIMITE"}, {"Retry-After": "30"})] * 4
    with pytest.raises(RateLimitedError) as limited:
        client.documents.create(DOCUMENT)
    assert limited.value.retry_after == 30

    transport.responses += [OSError("no route")] * 4
    with pytest.raises(TransportError):
        client.documents.create(DOCUMENT)


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (403, PermissionDeniedError),
        (404, NotFoundError),
        (409, ConflictError),
        (422, ValidationError),
        (423, LockedError),
    ],
)
def test_refusals_carry_the_contract_code(
    client: ConnectorClient, transport: FakeTransport, status: int, kind: type[Exception]
) -> None:
    problem = {
        "type": "about:blank",
        "title": "Rechazado",
        "status": status,
        "codigo": "TERCERO_NO_REPLICADO",
        "detail": "El tercero no fue replicado.",
        "errores": [{"campo": "tercero", "mensaje": "No existe."}],
    }
    transport.responses += [reply(status, problem)]

    with pytest.raises(kind) as raised:
        client.documents.create(DOCUMENT)

    assert len(transport.api) == 1  # never retried
    error = raised.value
    assert (error.status, error.codigo, error.errores) == (  # type: ignore[attr-defined]
        status,
        "TERCERO_NO_REPLICADO",
        [{"campo": "tercero", "mensaje": "No existe."}],
    )


def test_lists_walk_every_cursor_page(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses += [
        reply(200, {"datos": [{"id": "1"}, {"id": "2"}], "siguiente": "cD0yMDI2%3D"}),
        reply(200, {"datos": [{"id": "3"}], "siguiente": None}),
    ]

    found = [item["id"] for item in client.documents.list(estado_contable="registrado", page_size=2)]

    first, second = transport.api
    assert found == ["1", "2", "3"]
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(first.url).query) == {
        "estado_contable": ["registrado"],
        "limite": ["2"],
    }
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(second.url).query)["cursor"] == ["cD0yMDI2="]


def test_the_month_and_cash_readings(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses += [
        reply(200, {"anio": 2026, "mes": 11, "periodo_cerrado": False, "retenciones": []}),
        reply(200, {"moneda": "UYU", "meses": [{"anio": 2026, "mes": 11, "cobrado": "300.00", "pagado": "0.00"}]}),
    ]

    month = client.reading.month(2026, 11)
    cash = client.reading.cash(dt.date(2026, 11, 1), "2026-11-30")

    first, second = transport.api
    assert (month["periodo_cerrado"], cash["meses"][0]["cobrado"]) == (False, "300.00")
    assert first.url == f"{BASE}/v1/lectura/mes?anio=2026&mes=11"
    assert second.url == f"{BASE}/v1/lectura/tesoreria?desde=2026-11-01&hasta=2026-11-30"


def test_open_items_filter_by_side_and_counterparty(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses += [
        reply(200, {"datos": [{"id": "p-1", "saldo": "1220.00", "documento_id": "d-1"}], "siguiente": None})
    ]

    found = list(client.treasury.open_items(lado="cobrar", tercero_id_externo="CLI-5"))

    [request] = transport.api
    assert [item["saldo"] for item in found] == ["1220.00"]
    assert urllib.parse.urlsplit(request.url).path.endswith("/v1/partidas-abiertas")
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(request.url).query) == {
        "lado": ["cobrar"],
        "tercero_id_externo": ["CLI-5"],
        "limite": ["100"],
    }


def test_collections_and_refunds_go_with_their_origin_as_key(client: ConnectorClient, transport: FakeTransport) -> None:
    result = {"id": "r-1", "resultado": "creado", "saldo_a_cuenta": "0.00", "pendientes": []}
    transport.responses += [
        reply(201, result),
        reply(200, {**result, "resultado": "conciliado"}),
        reply(201, {**result, "id": "r-2"}),
        reply(200, result),
        reply(200, {**result, "anulado": True}),
        reply(200, [{"cuenta_tesoreria": "caja-planta"}]),
    ]
    movement = {
        "fecha": dt.date(2026, 11, 20),
        "tercero": {"sistema": "uruframe", "id_externo": "CLI-5"},
        "medio": "efectivo",
        "cuenta_tesoreria": "caja-planta",
        "moneda": "UYU",
        "importe": Decimal("1100.00"),
        "origen": {"sistema": "uruframe", "id_externo": "CP/1"},
        "aplicaciones": [{"documento": {"sistema": "uruframe", "id_externo": "FV-981"}, "importe": Decimal("1220")}],
        "retenciones_aplicadas": [{"impuesto": "IVA", "importe": Decimal("120.00")}],
    }

    created = client.treasury.collect(movement)  # type: ignore[arg-type]
    linked = client.treasury.collect(movement, idempotency_key="other")  # type: ignore[arg-type]
    refunded = client.treasury.refund({**movement, "origen": {"sistema": "uruframe", "id_externo": "DEV-1"}})  # type: ignore[typeddict-item]
    found = client.treasury.collection("uruframe", "CP/1")
    cancelled = client.treasury.cancel_collection("uruframe", "CP/1", fecha=dt.date(2026, 11, 25))
    client.masters.map_treasury(
        [
            {
                "sistema": "uruframe",
                "cuenta_tesoreria": "caja-planta",
                "razon_social_id": ENTITY,
                "cuenta_tesoreria_id": "t-1",
            }
        ]
    )

    collect, link, refund, read, cancel, mapping = transport.api
    assert (collect.method, collect.url) == ("POST", f"{BASE}/v1/cobros")
    assert collect.headers["Idempotency-Key"] == "cobro:uruframe:CP/1"
    assert collect.json()["importe"] == "1100.00"
    assert collect.json()["fecha"] == "2026-11-20"
    assert (created.created, linked.created, linked.resultado["resultado"]) == (True, False, "conciliado")
    assert link.headers["Idempotency-Key"] == "other"
    assert (refund.url, refund.json()["devolucion"]) == (f"{BASE}/v1/pagos", True)
    assert refund.headers["Idempotency-Key"] == "pago:uruframe:DEV-1"
    assert refunded.resultado["id"] == "r-2"
    assert (read.method, read.url) == ("GET", f"{BASE}/v1/cobros/uruframe/CP%2F1")
    assert found["saldo_a_cuenta"] == "0.00"
    assert (cancel.url, cancel.json()) == (f"{BASE}/v1/cobros/uruframe/CP%2F1/anular", {"fecha": "2026-11-25"})
    assert cancel.headers["Idempotency-Key"]
    assert cancelled["anulado"] is True
    assert (mapping.method, mapping.url, "DZ-Razon-Social" in mapping.headers) == (
        "PUT",
        f"{BASE}/v1/mapeos/tesoreria",
        False,
    )


def test_find_by_external_id_answers_none_when_absent(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses += [reply(404, {"codigo": "NO_ENCONTRADO"}), reply(200, {"id": "d-1"}), reply(500)]
    client.max_retries = 0

    assert client.documents.find_by_external_id("uruframe", "INV/9") is None
    assert client.documents.find_by_external_id("uruframe", "INV-9") == {"id": "d-1"}
    with pytest.raises(ServerError):
        client.documents.find_by_external_id("uruframe", "INV-9")
    assert transport.api[0].url == f"{BASE}/v1/documentos/externo/uruframe/INV%2F9"


def test_correction_acknowledgement_and_counterparty_replica(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses += [
        reply(202, {"id": "d-1", "ajustado": True}),
        reply(200, {"destino": "uruframe", "estado": "distribuido"}),
        reply(201, {"id": "t-1", "version_externa": 4}),
    ]
    other = client.for_legal_entity(uuid.UUID(int=2))

    client.documents.correct(
        "d-1", {"version_externa": 4, "motivo": "Otro local", "lineas": [{"numero": 1, "unidad_externa": "salto"}]}
    )
    client.documents.acknowledge("d-1", {"destino": "uruframe", "referencia_externa": "ASI-77"})
    replica = other.counterparties.replicate(
        "uruframe", "CLI 1", {"id_fiscal": "214000000016", "nombre": "UTE", "roles": ["cliente"], "version_externa": 4}
    )

    correction, acknowledgement, put = transport.api
    assert correction.headers["Idempotency-Key"] == "correccion:d-1:v4"
    assert acknowledgement.headers["Idempotency-Key"] == "acuse:d-1:uruframe"
    assert (put.method, put.url, "Idempotency-Key" in put.headers) == (
        "PUT",
        f"{BASE}/v1/terceros/uruframe/CLI%201",
        False,
    )
    assert put.headers["DZ-Razon-Social"] == str(uuid.UUID(int=2))
    assert (replica.created, replica.tercero["id"]) == (True, "t-1")
    assert len([request for request in transport.sent if request.url.endswith("/oauth/token")]) == 1  # token shared


def test_a_cost_center_kept_by_the_erp_is_replicated_by_its_code(
    client: ConnectorClient, transport: FakeTransport
) -> None:
    transport.responses += [reply(201, {"id": "c-1", "codigo": "LOC 1", "nombre": "Local", "tipo": "operativo"})]

    result = client.masters.replicate_cost_center(
        "LOC 1", {"nombre": "Local", "padre_codigo": "MVD", "vigente_desde": "2026-12-01"}
    )

    (put,) = transport.api
    assert (put.method, put.url, "Idempotency-Key" in put.headers) == (
        "PUT",
        f"{BASE}/v1/centros-costo/LOC%201",
        False,
    )
    assert put.json() == {"nombre": "Local", "padre_codigo": "MVD", "vigente_desde": "2026-12-01"}
    assert (result.created, result.centro["id"]) == (True, "c-1")


def test_an_erp_event_goes_with_its_id_as_the_key(client: ConnectorClient, transport: FakeTransport) -> None:
    receipt = {"id": "9b1c", "tipo": "comprobante.estado_fiscal", "recibido": "2026-12-08T12:00:00Z"}
    transport.responses += [reply(202, receipt), reply(200, receipt)]
    event: EventoEntrada = {
        "id": "9b1c",
        "tipo": "comprobante.estado_fiscal",
        "ocurrido": dt.datetime(2026, 12, 8, 12, 0, tzinfo=dt.UTC),
        "origen": {"sistema": "uruframe", "id_externo": "FV-981"},
        "datos": {"estado_fiscal": "aceptado"},
    }

    first = client.erp_events.send(event)
    again = client.erp_events.send(event)

    post = transport.api[0]
    assert (post.method, post.url, post.headers["Idempotency-Key"]) == ("POST", f"{BASE}/v1/eventos-erp", "9b1c")
    assert post.json()["ocurrido"].startswith("2026-12-08T12:00:00")
    assert (first.created, again.created, again.evento["id"]) == (True, False, "9b1c")


def test_masters_events_and_subscriptions(client: ConnectorClient, transport: FakeTransport) -> None:
    event = {"id": "e-1", "tipo": "documento.registrado", "secuencia": 41}
    transport.responses += [
        reply(200, [{"sistema": "uruframe", "unidad_externa": "centro"}]),
        reply(200, {"datos": [event], "ultima_secuencia": 41}),
        reply(200, {"datos": [], "ultima_secuencia": 41}),
        reply(201, {"id": "s-1", "secreto": "whsec_abc"}),
        reply(200, [{"id": "s-1"}]),
        reply(200, {"entregado": True, "estado_http": 200, "error": None}),
        reply(200, {"secreto": "whsec_new", "anterior_valido_hasta": "2026-12-03T00:00:00Z"}),
    ]

    client.masters.map_units([{"sistema": "uruframe", "unidad_externa": "centro", "razon_social_id": ENTITY}])
    events = list(client.events.iterate(40))
    created = client.subscriptions.create("https://erp.test/hooks", ["documento.registrado"], razones_sociales=[ENTITY])
    client.subscriptions.list()
    client.subscriptions.test("s-1")
    client.subscriptions.rotate_secret("s-1")

    mapping, first_page, second_page, subscribe, _list, test, rotate = transport.api
    assert "DZ-Razon-Social" not in mapping.headers
    assert "DZ-Razon-Social" not in subscribe.headers
    assert events == [event]
    assert "desde_secuencia=40" in first_page.url
    assert "desde_secuencia=41" in second_page.url
    assert subscribe.json() == {
        "url": "https://erp.test/hooks",
        "eventos": ["documento.registrado"],
        "razones_sociales": [ENTITY],
    }
    assert created["secreto"] == "whsec_abc"
    assert test.headers["Idempotency-Key"]
    assert rotate.url.endswith("/v1/suscripciones/s-1/rotar-secreto")


def test_an_operation_on_a_legal_entity_needs_one(transport: FakeTransport) -> None:
    client = ConnectorClient(BASE, "dzc_x", "dzs_x", transport=transport)

    with pytest.raises(ValueError, match="legal entity"):
        client.masters.chart_of_accounts()


def test_stable_keys_stay_within_the_contract_limit() -> None:
    long_key = stable_key("documento", "uruframe", "x" * 200, "v1")

    assert stable_key("a", 1, "v2") == "a:1:v2"
    assert len(long_key) <= 128
    assert long_key == stable_key("documento", "uruframe", "x" * 200, "v1")


def test_emissions_are_requested_with_a_stable_key_and_read(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses += [
        reply(202, {"id": "em-1", "estado": "solicitada"}),
        reply(200, {"id": "em-1", "estado": "aceptada", "serie": "MF", "numero": "725224"}),
    ]

    result = client.emissions.create(
        {
            "tipo_comprobante": "111",
            "fecha_emision": dt.date(2026, 12, 2),
            "moneda": "UYU",
            "receptor": {"tipo_documento": "RUT", "documento": "207361370040", "nombre": "Pepito 12"},
            "lineas": [
                {
                    "descripcion": "Servicio",
                    "cantidad": Decimal(1),
                    "precio_unitario": Decimal("1000.00"),
                    "impuesto_codigo": "IVA_BASICO",
                }
            ],
            "origen": {"sistema": "uruframe", "id_externo": "FAC-1"},
        }
    )
    found = client.emissions.get("em-1")

    create, read = transport.api
    assert (create.method, create.url, create.headers["Idempotency-Key"]) == (
        "POST",
        f"{BASE}/v1/emisiones",
        "emision:uruframe:FAC-1",
    )
    assert create.json()["lineas"][0]["precio_unitario"] == "1000.00"
    assert (result.created, result.emision["estado"]) == (True, "solicitada")
    assert (read.url, found["estado"], found["numero"]) == (f"{BASE}/v1/emisiones/em-1", "aceptada", "725224")


def test_an_e_remito_goes_without_prices_and_a_pdf_comes_as_bytes(
    client: ConnectorClient, transport: FakeTransport
) -> None:
    transport.responses += [
        reply(202, {"id": "em-2", "estado": "solicitada"}),
        HttpResponse(200, {"Content-Type": "application/pdf"}, b"%PDF-1.4 remito"),
        reply(409, {"codigo": "EMISION_NO_EMITIDA", "detail": "Todavía no se emitió."}),
    ]

    client.emissions.create(
        {
            "tipo_comprobante": "181",
            "fecha_emision": dt.date(2026, 12, 2),
            "tipo_traslado": "venta",
            "receptor": {"tipo_documento": "RUT", "documento": "207361370040", "nombre": "Pepito 12"},
            "lineas": [{"descripcion": "Perfil PGC 90", "cantidad": Decimal(40), "unidad": "un"}],
            "origen": {"sistema": "uruframe", "id_externo": "REM-1"},
        }
    )
    pdf = client.emissions.pdf("em-2", formato="ticket")
    with pytest.raises(ConflictError) as pending:
        client.emissions.pdf("em-3")

    create, printed, _refused = transport.api
    assert (create.json()["tipo_traslado"], "precio_unitario" in create.json()["lineas"][0]) == ("venta", False)
    assert (printed.url, printed.headers["Accept"], pdf) == (
        f"{BASE}/v1/emisiones/em-2/pdf?formato=ticket",
        "application/pdf",
        b"%PDF-1.4 remito",
    )
    assert pending.value.codigo == "EMISION_NO_EMITIDA"


def test_a_note_names_the_voucher_it_corrects_with_its_date(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses.append(reply(202, {"id": "em-4", "estado": "solicitada"}))

    client.emissions.create(
        {
            "tipo_comprobante": "112",
            "fecha_emision": dt.date(2026, 12, 22),
            "moneda": "UYU",
            "receptor": {"tipo_documento": "RUT", "documento": "207361370040", "nombre": "Pepito 12"},
            "lineas": [
                {
                    "descripcion": "Devolución",
                    "cantidad": Decimal(1),
                    "precio_unitario": "100.00",
                    "impuesto_codigo": "IVA_BASICO",
                }
            ],
            "referencias": [{"tipo_comprobante": "111", "serie": "B", "numero": "77", "fecha": dt.date(2026, 6, 8)}],
            "origen": {"sistema": "uruframe", "id_externo": "NC-1"},
        }
    )

    assert transport.api[0].json()["referencias"] == [
        {"tipo_comprobante": "111", "serie": "B", "numero": "77", "fecha": "2026-06-08"}
    ]


def test_web_access_asks_a_one_time_url_without_a_legal_entity(
    client: ConnectorClient, transport: FakeTransport
) -> None:
    transport.responses.append(reply(201, {"url": "https://contable.test/acceso?ticket=t-1", "expira_en": 60}))

    access = client.web_access.create(
        {
            "correo": "ana@uruframe.uy",
            "destino": "/enlace/documento/d-1",
            "modo": "embebido",
            "tema": {"color_primario": "#0055aa", "radio": 8, "esquema": "oscuro"},
        }
    )

    (sent,) = transport.api
    assert (sent.method, sent.url) == ("POST", f"{BASE}/v1/accesos-web")
    assert "DZ-Razon-Social" not in sent.headers
    assert sent.json()["tema"] == {"color_primario": "#0055aa", "radio": 8, "esquema": "oscuro"}
    assert access == {"url": "https://contable.test/acceso?ticket=t-1", "expira_en": 60}


def test_web_access_for_an_unknown_email_is_not_found(client: ConnectorClient, transport: FakeTransport) -> None:
    transport.responses.append(reply(404, {"codigo": "CUENTA_NO_ENCONTRADA", "detail": "No hay una cuenta."}))

    with pytest.raises(NotFoundError) as missing:
        client.web_access.create({"correo": "nadie@uruframe.uy"})

    assert missing.value.codigo == "CUENTA_NO_ENCONTRADA"


def test_reading_sends_the_range_and_its_filters_as_text(client: ConnectorClient, transport: FakeTransport) -> None:
    result = {"moneda": "UYU", "resultado": "450.00", "comparacion": None, "periodo_cerrado": False}
    transport.responses += [reply(200, result), reply(200, {"moneda": "UYU", "desvios": 0, "lineas": []})]

    found = client.reading.result(dt.date(2026, 11, 1), "2026-11-30", comparar_con="periodo_anterior")
    expenses = client.reading.expenses(dt.date(2026, 11, 1), dt.date(2026, 11, 30), centro_costo_id=uuid.UUID(int=7))

    first, second = transport.api
    assert (first.method, urllib.parse.urlsplit(first.url).path) == ("GET", "/api/connector/v1/lectura/resultado")
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(first.url).query) == {
        "desde": ["2026-11-01"],
        "hasta": ["2026-11-30"],
        "comparar_con": ["periodo_anterior"],
    }
    assert first.headers["DZ-Razon-Social"] == ENTITY
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(second.url).query)["centro_costo_id"] == [str(uuid.UUID(int=7))]
    assert (found["resultado"], expenses["desvios"]) == ("450.00", 0)


def test_purchase_orders_and_receipts_are_replicated_by_their_origin(
    client: ConnectorClient, transport: FakeTransport
) -> None:
    match: dict[str, Any] = {
        "orden_compra": {"sistema": "uruframe", "id_externo": "OC 587"},
        "numero": "OC-0587",
        "resultado": "pendiente",
        "motivo": None,
        "moneda": "UYU",
        "pedido": "8000.00",
        "recibido": "0.00",
        "facturado": "0.00",
        "documentos": [],
    }
    transport.responses += [
        reply(201, match),
        reply(200, {"id": "r-1", "orden_compra": {**match, "resultado": "parcial", "recibido": "4000.00"}}),
    ]
    supplier: Referencia = {"sistema": "uruframe", "id_externo": "PROV-7"}

    order = client.purchases.replicate_order(
        "uruframe",
        "OC 587",
        {
            "numero": "OC-0587",
            "fecha": "2026-11-02",
            "proveedor": supplier,
            "moneda": "UYU",
            "estado": "abierta",
            "lineas": [{"numero": 1, "descripcion": "Harina", "cantidad": "10", "precio_unitario": "800.00"}],
            "version_externa": 1,
        },
    )
    receipt = client.purchases.replicate_receipt(
        "uruframe",
        "R-1",
        {
            "numero": "R-1",
            "fecha": "2026-11-05",
            "proveedor": supplier,
            "orden_compra": {"sistema": "uruframe", "id_externo": "OC 587"},
            "lineas": [{"linea_oc": 1, "cantidad_recibida": "5"}],
            "version_externa": 1,
        },
    )

    first, second = transport.api
    assert (first.method, first.url, second.url) == (
        "PUT",
        f"{BASE}/v1/ordenes-compra/uruframe/OC%20587",
        f"{BASE}/v1/remitos/uruframe/R-1",
    )
    assert second.json()["lineas"] == [{"linea_oc": 1, "cantidad_recibida": "5"}]
    assert (order.created, order.conciliacion["resultado"]) == (True, "pendiente")
    assert receipt.created is False
    assert receipt.remito["orden_compra"] is not None
    assert receipt.remito["orden_compra"]["recibido"] == "4000.00"
