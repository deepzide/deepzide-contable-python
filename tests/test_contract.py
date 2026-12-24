"""The SDK's types and routes follow the contract (``contract/contable-conector-v1.openapi.yaml``).

If the contract changes, these fail until the SDK follows: a required field is required in both, and
the SDK sends no field the contract does not define.
"""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from deepzide_contable import types

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "contract" / "contable-conector-v1.openapi.yaml"
SDK_CLIENT = ROOT / "src" / "deepzide_contable" / "client.py"


@pytest.fixture(scope="module")
def contract() -> dict[str, Any]:
    return dict(yaml.safe_load(CONTRACT.read_text()))


@pytest.mark.parametrize(
    ("typed", "schema"),
    [
        (types.DocumentoEntrada, "DocumentoEntrada"),
        (types.DatosFiscales, "DatosFiscales"),
        (types.LineaDocumento, "LineaDocumento"),
        (types.ImpuestoDocumento, "ImpuestoDocumento"),
        (types.Vencimiento, "Vencimiento"),
        (types.Acuse, "Acuse"),
        (types.Tercero, "Tercero"),
        (types.Cuenta, "Cuenta"),
        (types.CentroCosto, "CentroCosto"),
        (types.CentroCostoReplica, "CentroCostoReplica"),
        (types.Sobre, "Sobre"),
        (types.EventoEntrada, "EventoEntrada"),
        (types.EventoRecibido, "EventoRecibido"),
        (types.ComprobanteEstadoFiscal, "ComprobanteEstadoFiscal"),
        (types.UnidadErp, "UnidadErp"),
        (types.Referencia, "Referencia"),
        (types.EmisionEntrada, "EmisionEntrada"),
        (types.Emision, "Emision"),
        (types.Receptor, "Receptor"),
        (types.LineaEmision, "LineaEmision"),
        (types.LecturaResultado, "LecturaResultado"),
        (types.LecturaGastos, "LecturaGastos"),
        (types.PartidaAbierta, "PartidaAbierta"),
        (types.LecturaMes, "LecturaMes"),
        (types.LecturaTesoreria, "LecturaTesoreria"),
        (types.MovimientoTesoreriaEntrada, "MovimientoTesoreriaEntrada"),
        (types.ResultadoTesoreria, "ResultadoTesoreria"),
        (types.Aplicacion, "Aplicacion"),
        (types.OrdenCompra, "OrdenCompra"),
        (types.Remito, "Remito"),
        (types.ConciliacionOrdenCompra, "ConciliacionOrdenCompra"),
        (types.ResultadoRemito, "ResultadoRemito"),
        (types.InventarioCerrado, "InventarioCerrado"),
        (types.EventoImportacion, "EventoImportacion"),
        (types.AccesoWebEntrada, "AccesoWebEntrada"),
        (types.AccesoWeb, "AccesoWeb"),
        (types.TemaErp, "TemaErp"),
    ],
)
def test_each_type_matches_its_schema(contract: dict[str, Any], typed: Any, schema: str) -> None:
    definition = contract["components"]["schemas"][schema]
    properties = set(definition.get("properties", {}))
    required = set(definition.get("required", []))

    assert set(typed.__annotations__) <= properties, f"{schema}: fields the contract does not define"
    assert required <= set(typed.__required_keys__), f"{schema}: required in the contract, optional in the SDK"


@pytest.mark.parametrize(
    ("typed", "schema", "field"),
    [
        (types.IvaMes, "LecturaMes", "iva"),
        (types.LineaOrdenCompra, "OrdenCompra", "lineas"),
        (types.LineaRemito, "Remito", "lineas"),
        (types.DocumentoConciliado, "ConciliacionOrdenCompra", "documentos"),
        (types.Merma, "InventarioCerrado", "mermas"),
        (types.CostoFinal, "EventoImportacion", "costo_final"),
        (types.ReferenciaComprobante, "EmisionEntrada", "referencias"),
    ],
)
def test_each_nested_type_matches_its_field(contract: dict[str, Any], typed: Any, schema: str, field: str) -> None:
    definition = contract["components"]["schemas"][schema]["properties"][field]
    definition = definition.get("items", definition)

    assert set(typed.__annotations__) <= set(definition.get("properties", {})), f"{schema}.{field}"
    assert set(definition.get("required", [])) <= set(typed.__required_keys__), f"{schema}.{field}"


def test_the_document_totals_follow_the_contract(contract: dict[str, Any]) -> None:
    totals = contract["components"]["schemas"]["DocumentoEntrada"]["properties"]["totales"]

    assert set(types.Totales.__annotations__) == set(totals["properties"])
    assert set(totals.get("required", [])) <= set(types.Totales.__required_keys__)


def test_every_route_the_sdk_calls_is_in_the_contract(contract: dict[str, Any]) -> None:
    routes = {re.sub(r"\{[^}]+\}", "{}", path) for path in contract["paths"]}
    called = set(re.findall(r'"(v1/[^"?]*)"|f"(v1/[^"?]*)"', SDK_CLIENT.read_text()))
    paths = {"/" + re.sub(r"\{[^}]+\}", "{}", first or second) for first, second in called}

    assert paths, "the SDK calls no route?"
    assert paths <= routes, paths - routes
