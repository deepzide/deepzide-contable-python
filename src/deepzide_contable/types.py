"""The contract's shapes (``contable-conector-v1``) as ``TypedDict``: plain dicts, typed for editors and mypy.

Keys keep the contract's Spanish names. Amounts may be sent as ``Decimal`` (or text such as
``"1234.50"``) and dates as ``date``: the client turns them into the contract's text. Responses
come back as the service sends them (amounts and dates as text). A response may carry fields
added later within v1: code must ignore the ones it does not know.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any, Literal, NotRequired, TypedDict

#: An amount: ``Decimal`` or decimal text (never a float).
Monto = Decimal | str
Fecha = dt.date | str

TipoDocumento = Literal[
    "factura",
    "nota_credito",
    "nota_debito",
    "ticket",
    "remito",
    "recibo",
    "resguardo",
    "liquidacion",
    "movimiento_bancario",
    "otro",
]
Direccion = Literal["venta", "compra"]
#: Cash or credit sale; each country's tax package translates it (PUE and PPD in Mexico).
CondicionPago = Literal["contado", "credito"]
#: Where an issued voucher stands with the tax authority.
EstadoFiscal = Literal["borrador", "enviado", "aceptado", "rechazado", "anulado"]
EstadoContable = Literal["capturado", "validado", "en_aprobacion", "registrado", "observado", "duplicado", "rechazado"]


class Referencia(TypedDict):
    """An entity of a connected system: its ``sistema`` and the id it gave the entity."""

    sistema: str
    id_externo: str


class TerceroPorIdFiscal(TypedDict):
    """A document's counterparty by tax id (it is created when it does not exist yet)."""

    id_fiscal: str
    nombre: NotRequired[str]
    pais: NotRequired[str]
    tipo_id_fiscal: NotRequired[str]


class DatosFiscales(TypedDict):
    pais: str
    fecha_emision: Fecha
    tipo_comprobante: NotRequired[str]
    serie: NotRequired[str]
    numero: NotRequired[str]
    emisor_id_fiscal: NotRequired[str]
    receptor_id_fiscal: NotRequired[str]
    cae: NotRequired[str]
    #: The voucher's own id where the country assigns one (a CFDI's UUID): with the issuer, its uniqueness key.
    identificador_unico: NotRequired[str]


class Totales(TypedDict):
    neto: Monto
    impuestos: Monto
    total: Monto
    no_gravado: NotRequired[Monto]


class LineaDocumento(TypedDict):
    descripcion: str
    cantidad: Monto
    precio_unitario: Monto
    importe_neto: Monto
    numero: NotRequired[int]
    articulo: NotRequired[Referencia]
    unidad: NotRequired[str]
    descuento: NotRequired[Monto]
    impuesto_codigo: NotRequired[str]
    centro_costo_id: NotRequired[str | None]
    #: An active cost center by its code, instead of ``centro_costo_id`` (an ERP that keeps its centers).
    centro_costo_codigo: NotRequired[str]
    unidad_externa: NotRequired[str]
    cuenta_sugerida: NotRequired[str]


class ImpuestoDocumento(TypedDict):
    codigo: str
    base: Monto
    importe: Monto
    tasa: NotRequired[Monto]


class Vencimiento(TypedDict):
    fecha: Fecha
    importe: Monto


class Origen(TypedDict):
    """Where the document came from: the credential's ``sistema`` and the id it has there."""

    sistema: str
    id_externo: str
    canal: NotRequired[Literal["erp", "ecommerce", "pos", "api"]]


class DocumentoEntrada(TypedDict):
    """``POST /v1/documentos``: a voucher of any source."""

    tipo: TipoDocumento
    direccion: Direccion
    fiscal: DatosFiscales
    moneda: str
    totales: Totales
    origen: Origen
    version_externa: int
    tercero: NotRequired[Referencia | TerceroPorIdFiscal]
    tipo_cambio: NotRequired[Monto | None]
    lineas: NotRequired[list[LineaDocumento]]
    impuestos: NotRequired[list[ImpuestoDocumento]]
    vencimientos: NotRequired[list[Vencimiento]]
    referencias: NotRequired[dict[str, Any]]
    unidad_externa: NotRequired[str]
    #: The cost center of the lines that bring none; it wins over ``unidad_externa``.
    centro_costo_codigo: NotRequired[str]
    lote: NotRequired[dict[str, Any]]
    liquidacion: NotRequired[dict[str, Any]]
    condicion_pago: NotRequired[CondicionPago]
    estado_fiscal: NotRequired[EstadoFiscal]


class Documento(TypedDict, total=False):
    """A document as the service returns it: the input plus its accounting state."""

    id: str
    razon_social_id: str
    clave_unicidad: str
    tipo: TipoDocumento
    direccion: Direccion
    fiscal: dict[str, Any]
    tercero: dict[str, Any] | None
    moneda: str
    tipo_cambio: str | None
    totales: dict[str, str]
    lineas: list[dict[str, Any]]
    impuestos: list[dict[str, Any]]
    vencimientos: list[dict[str, Any]]
    origen: dict[str, Any]
    version_externa: int
    condicion_pago: CondicionPago
    estado_fiscal: EstadoFiscal
    origenes: list[dict[str, Any]]
    adjuntos: list[dict[str, Any]]
    asientos: list[dict[str, Any]]
    distribucion: list[dict[str, Any]]
    estado_contable: EstadoContable
    estado_conciliacion: str
    ajustado: bool
    creado: str
    modificado: str
    #: A stable link to the document in the accountant's web app (contract 1.1.0-rc.10); ``None`` without one.
    enlace: str | None


class LineaCorreccion(TypedDict):
    """A reclassification of one line, identified by its ``numero``."""

    numero: int
    centro_costo_id: NotRequired[str | None]
    unidad_externa: NotRequired[str]
    cuenta_sugerida: NotRequired[str]


class Correccion(TypedDict):
    """``POST /v1/documentos/{id}/correcciones``: only reclassifies; amounts go in a credit or debit note."""

    version_externa: int
    motivo: str
    lineas: list[LineaCorreccion]


class Acuse(TypedDict):
    destino: str
    referencia_externa: NotRequired[str]
    aplicado_en: NotRequired[dt.datetime | str]


class Tercero(TypedDict):
    """``PUT /v1/terceros/{sistema}/{id_externo}``: a client or supplier of the connected system."""

    id_fiscal: str
    nombre: str
    roles: list[Literal["cliente", "proveedor"]]
    version_externa: int
    tipo_id_fiscal: NotRequired[str]
    pais: NotRequired[str]
    condicion_fiscal: NotRequired[str]
    moneda_habitual: NotRequired[str]
    email: NotRequired[str]


class Cuenta(TypedDict):
    codigo: str
    nombre: str
    tipo: Literal["activo", "pasivo", "patrimonio", "ingreso", "gasto", "orden"]
    imputable: bool
    exige_centro_costo: bool
    moneda: str | None


class CentroCosto(TypedDict):
    id: str
    codigo: str
    nombre: str
    padre_id: NotRequired[str | None]
    tipo: NotRequired[Literal["operativo", "apoyo"]]
    activo: NotRequired[bool]


class CentroCostoReplica(TypedDict):
    """``PUT /v1/centros-costo/{codigo}``: a cost center the connected system keeps (when the organization chose
    the ERP as keeper of its cost centers)."""

    nombre: str
    padre_codigo: NotRequired[str | None]
    activo: NotRequired[bool]
    tipo: NotRequired[Literal["operativo", "apoyo"] | None]
    vigente_desde: NotRequired[str | None]


class MapeoUnidad(TypedDict):
    """A location of the connected system assigned to a legal entity (and optionally a cost center)."""

    sistema: str
    unidad_externa: str
    razon_social_id: str
    centro_costo_id: NotRequired[str | None]


class Suscripcion(TypedDict, total=False):
    id: str
    url: str
    eventos: list[str]
    razones_sociales: list[str]
    activa: bool
    #: Only in the answer that creates it: shown once.
    secreto: str


class Sobre(TypedDict):
    """The envelope of every event, by webhook or ``GET /v1/eventos``."""

    id: str
    tipo: str
    version: int
    ocurrido: str
    tenant_id: str
    razon_social_id: str
    secuencia: int
    datos: dict[str, Any]
    origen: dict[str, str]
    entidad: NotRequired[dict[str, Any]]
    correlacion: NotRequired[str]


TipoEventoEntrada = Literal[
    "inventario.cerrado",
    "transferencia.recibida",
    "unidad.creada",
    "unidad.modificada",
    "caja.arqueada",
    "gasto_efectivo.registrado",
    "retiro_socio.registrado",
    "sueldos.recibos_importados",
    "comprobante.estado_fiscal",
    "importacion.anticipo",
    "importacion.embarque",
    "importacion.despacho",
    "importacion.gasto",
    "importacion.cierre",
]


class EventoEntrada(TypedDict):
    """A fact of the ERP for ``POST /v1/eventos-erp``. ``id`` is also the idempotency key."""

    id: str
    tipo: TipoEventoEntrada
    ocurrido: dt.datetime | str
    origen: Referencia
    datos: dict[str, Any]
    version: NotRequired[int]
    correlacion: NotRequired[str]


class EventoRecibido(TypedDict):
    id: str
    tipo: TipoEventoEntrada
    recibido: str


class ComprobanteEstadoFiscal(TypedDict):
    """``datos`` of ``comprobante.estado_fiscal``: the document is the one the event's ``origen`` names."""

    estado_fiscal: EstadoFiscal


class UnidadErp(TypedDict, total=False):
    """``datos`` of ``unidad.creada`` and ``unidad.modificada``: the location is the event's ``origen.id_externo``.

    With ``centro_costo_codigo`` the location is mapped to that active center; without it, a mapped location only
    takes the name and a new one waits for the accountant in the service's pending units.
    """

    nombre: str
    centro_costo_codigo: str | None


class Merma(TypedDict):
    #: How the system names it: ``vencimiento``, ``rotura``…
    tipo: str
    importe: Monto


class InventarioCerrado(TypedDict):
    """``datos`` of ``inventario.cerrado`` (processed since contract 1.1.0-rc.12): the period's periodic inventory.

    The close is the event's ``origen.id_externo``: another with the same origin replaces it. With
    ``unidad_externa`` the location must be mapped; without it the books compare ``stock_valorizado`` with the
    inventory account.
    """

    periodo_desde: Fecha
    periodo_hasta: Fecha
    costo_vendido: Monto
    stock_valorizado: Monto
    unidad_externa: NotRequired[str]
    mermas: NotRequired[list[Merma]]
    #: Positive when the count found more than the books.
    varianza: NotRequired[Monto]


ConceptoImportacion = Literal[
    "anticipo", "mercaderia", "flete", "seguro", "despachante", "impuesto_credito", "impuesto_costo", "otro"
]


class CostoFinal(TypedDict, total=False):
    articulo: Referencia
    cantidad: Monto
    costo_total: Monto
    costo_unitario: Monto


class EventoImportacion(TypedDict):
    """``datos`` of ``importacion.*`` (processed since contract 1.1.0-rc.12): one step of an import folder.

    Outside ``importacion.anticipo`` and ``importacion.cierre``, an ``importe`` needs its ``concepto``.
    ``costo_final`` goes only in ``importacion.cierre``.
    """

    carpeta: Referencia
    fecha: Fecha
    moneda: str
    incoterm: NotRequired[str]
    tipo_cambio: NotRequired[Monto | None]
    importe: NotRequired[Monto]
    concepto: NotRequired[ConceptoImportacion]
    documento: NotRequired[Referencia]
    costo_final: NotRequired[list[CostoFinal]]


class LineaOrdenCompra(TypedDict):
    numero: int
    descripcion: str
    cantidad: Monto
    precio_unitario: Monto
    articulo: NotRequired[Referencia]
    #: The delivery location.
    unidad_externa: NotRequired[str]


class OrdenCompra(TypedDict):
    """A purchase order for ``PUT /v1/ordenes-compra`` (contract 1.1.0-rc.11). The supplier must be replicated first."""

    numero: str
    fecha: Fecha
    proveedor: Referencia
    moneda: str
    lineas: list[LineaOrdenCompra]
    estado: Literal["abierta", "parcial", "cerrada", "anulada"]
    version_externa: int


class LineaRemito(TypedDict, total=False):
    #: The order line it receives; without it, ``costo_unitario`` values it.
    linea_oc: int
    articulo: Referencia
    cantidad_recibida: Monto
    costo_unitario: Monto


class Remito(TypedDict):
    """A goods receipt for ``PUT /v1/remitos`` (contract 1.1.0-rc.11). One that arrives before its order waits."""

    numero: str
    fecha: Fecha
    proveedor: Referencia
    lineas: list[LineaRemito]
    version_externa: int
    orden_compra: NotRequired[Referencia]
    unidad_externa: NotRequired[str]


class DocumentoConciliado(TypedDict, total=False):
    documento_id: str
    tipo_comprobante: str
    serie: str
    numero: str
    neto: str
    rechazado: bool


class ConciliacionOrdenCompra(TypedDict):
    """The three-way match of an order (contract 1.1.0-rc.11), also the ``datos`` of ``orden_compra.conciliada``.

    ``pendiente``: no invoice linked. ``cerrada``: everything ordered was received and invoiced within the
    tolerance. ``diferencia``: invoiced more than received, or an invoice in another currency. ``parcial``: the rest.
    """

    orden_compra: Referencia
    numero: str
    resultado: Literal["pendiente", "parcial", "cerrada", "diferencia"]
    moneda: str
    pedido: str
    recibido: str
    facturado: str
    documentos: list[DocumentoConciliado]
    #: Why there is a difference, for a person.
    motivo: NotRequired[str | None]


class ResultadoRemito(TypedDict, total=False):
    id: str
    #: The match of its order, or ``None`` while the order has not arrived.
    orden_compra: ConciliacionOrdenCompra | None


class Receptor(TypedDict):
    """The receiver of an issued CFE (an e-Factura and its notes need a RUT)."""

    tipo_documento: Literal["RUT", "CI", "PASAPORTE", "DNI", "NIFE", "OTRO"]
    documento: str
    nombre: str
    direccion: NotRequired[str]
    ciudad: NotRequired[str]
    departamento: NotRequired[str]
    pais: NotRequired[str]
    #: The provider sends the voucher's PDF there once issued.
    email: NotRequired[str]


class LineaEmision(TypedDict):
    """``precio_unitario`` and ``impuesto_codigo`` are required except in an e-Remito (``181``)."""

    descripcion: str
    cantidad: Monto
    precio_unitario: NotRequired[Monto]
    impuesto_codigo: NotRequired[Literal["IVA_BASICO", "IVA_MINIMO", "IVA_EXENTO"]]
    codigo: NotRequired[str]
    unidad: NotRequired[str]
    #: The sale's line goes to this active cost center when the tax authority accepts the CFE.
    centro_costo_codigo: NotRequired[str]


class ReferenciaComprobante(TypedDict):
    tipo_comprobante: str
    serie: str
    numero: str
    #: Issue date of the corrected voucher (contract 1.1.0-rc.14). Some providers need it when the service did not
    #: issue that voucher; when it did, the service takes it from the emission.
    fecha: NotRequired[Fecha]


class EmisionEntrada(TypedDict):
    """``POST /v1/emisiones``: a CFE to issue through the legal entity's e-invoicing provider."""

    tipo_comprobante: str
    fecha_emision: Fecha
    lineas: list[LineaEmision]
    origen: Referencia
    moneda: NotRequired[str]
    #: Only in an e-Remito (``181``): ``venta``, or ``interno`` between the company's own places.
    tipo_traslado: NotRequired[Literal["venta", "interno"] | None]
    forma_pago: NotRequired[Literal["contado", "credito"]]
    fecha_vencimiento: NotRequired[Fecha | None]
    tipo_cambio: NotRequired[Monto | None]
    precios_con_iva: NotRequired[bool]
    receptor: NotRequired[Receptor | None]
    referencias: NotRequired[list[ReferenciaComprobante]]
    adenda: NotRequired[str]
    #: Gives the cost center of the lines that bring none (not the e-invoicing account).
    unidad_externa: NotRequired[str]
    #: The cost center of the lines that bring none; it wins over ``unidad_externa``.
    centro_costo_codigo: NotRequired[str]


class Emision(TypedDict, total=False):
    """An emission and its status: ``solicitada``, ``enviada``, ``aceptada``, ``rechazada`` or ``fallida``."""

    id: str
    razon_social_id: str
    estado: Literal["solicitada", "enviada", "aceptada", "rechazada", "fallida"]
    tipo_comprobante: str
    serie: str | None
    numero: str | None
    codigo_seguridad: str | None
    cae: dict[str, Any] | None
    fecha_emision: str
    moneda: str
    totales: dict[str, str]
    estado_proveedor: str | None
    error: str | None
    documento_id: str | None
    origen: dict[str, str]
    creado: str
    modificado: str


# --- Reading (``/v1/lectura``) ------------------------------------------------------------------------

BaseComparacion = Literal["periodo_anterior", "anio_anterior", "presupuesto"]


class ComparacionResultado(TypedDict):
    base: BaseComparacion
    resultado: str
    #: Percent as decimal text; ``None`` when the base is zero.
    variacion_pct: str | None


class LecturaResultado(TypedDict):
    """Sales, cost of sales, expenses (positive) and the result of a range, in the functional currency."""

    moneda: str
    desde: str
    hasta: str
    ventas: str
    costo_ventas: str
    gastos: str
    resultado: str
    #: ``None`` without ``comparar_con``, or with ``presupuesto`` while the service keeps no budgets.
    comparacion: ComparacionResultado | None
    #: ``False`` while some month of the range may still change.
    periodo_cerrado: bool


class LineaGasto(TypedDict):
    rubro: str
    cuenta_codigo: str
    cuenta_nombre: str
    centro_costo_id: str | None
    importe: str


class ComprobantesMes(TypedDict):
    """The month's documents by issue date."""

    #: Captured or waiting for approval.
    por_registrar: int
    observados: int
    registrados: int


class RetencionMes(TypedDict):
    """A tax withheld in the month and its return: ``pendiente`` is not declared yet."""

    impuesto: str
    estado: Literal["pendiente", "declarada", "pagada"]
    importe: str


class IvaMes(TypedDict):
    """The month's VAT return (contract 1.1.0-rc.9). While ``pendiente``, what declaring it today would take."""

    estado: Literal["pendiente", "declarada", "pagada"]
    #: VAT on sales minus VAT on purchases minus the VAT withheld; may be negative.
    neto: str
    a_pagar: str
    #: What carries to the next return.
    saldo_a_favor: str


class LecturaMes(TypedDict):
    """Where the books of a month stand (``GET /v1/lectura/mes``)."""

    anio: int
    mes: int
    moneda: str
    periodo_cerrado: bool
    comprobantes: ComprobantesMes
    retenciones: list[RetencionMes]
    iva: IvaMes


class MesTesoreria(TypedDict):
    anio: int
    mes: int
    cobrado: str
    #: What the payments settled of the invoices, the withholdings included.
    pagado: str


class LecturaTesoreria(TypedDict):
    """Collected and paid each month of a range (``GET /v1/lectura/tesoreria``), the empty months at zero."""

    moneda: str
    meses: list[MesTesoreria]


class LecturaGastos(TypedDict):
    """The expenses of a range per account and cost center, and how many purchases were unusual."""

    moneda: str
    desvios: int
    lineas: list[LineaGasto]


class MapeoTesoreria(TypedDict):
    """A cash desk, bank or card account of the connected system assigned to a treasury account of the books."""

    sistema: str
    cuenta_tesoreria: str
    razon_social_id: str
    cuenta_tesoreria_id: str


class Aplicacion(TypedDict):
    """Part of a collection or refund for one document: by the service's ``documento_id`` or the system's
    ``documento`` (one of the two)."""

    importe: Monto
    documento_id: NotRequired[str]
    documento: NotRequired[Referencia]


class RetencionAplicada(TypedDict):
    """What the customer withheld from a collection (for example ``IVA``)."""

    impuesto: str
    importe: Monto


class Cheque(TypedDict, total=False):
    banco: str
    numero: str
    fecha_pago: Fecha


class MovimientoTesoreriaEntrada(TypedDict):
    """``POST /v1/cobros`` and ``/v1/pagos``: money the connected system collected or gave back.

    ``importe`` is the money that moved; the documents are settled for it plus ``retenciones_aplicadas``.
    ``cuenta_tesoreria`` must be mapped first (``client.masters.map_treasury``).
    """

    fecha: Fecha
    tercero: Referencia
    medio: Literal["efectivo", "transferencia", "cheque", "cheque_diferido", "tarjeta", "pasarela", "otro"]
    moneda: str
    importe: Monto
    origen: Referencia
    cuenta_tesoreria: NotRequired[str]
    tipo_cambio: NotRequired[str]
    cheque: NotRequired[Cheque]
    aplicaciones: NotRequired[list[Aplicacion]]
    unidad_externa: NotRequired[str]
    retenciones_aplicadas: NotRequired[list[RetencionAplicada]]
    devolucion: NotRequired[bool]


class ResultadoTesoreria(TypedDict, total=False):
    """A collection or refund as the books have it: what it applied, what waits for a document, what is left."""

    id: str
    resultado: Literal["creado", "conciliado", "en_aprobacion"]
    importe_bruto: str
    retenciones: list[dict[str, Any]]
    importe_neto: str
    aplicaciones: list[Aplicacion]
    #: Parts waiting for a document the books do not have yet; applied when it is posted.
    pendientes: list[Aplicacion]
    saldo_a_cuenta: str
    origenes: list[Referencia]
    #: The books had similar movements: a person checks it was not registered twice.
    revisar: bool
    anulado: bool
    #: A stable link to it in the accountant's web app (contract 1.1.0-rc.10); ``None`` without one.
    enlace: str | None


class PartidaAbierta(TypedDict, total=False):
    """A charge with a balance (``GET /v1/partidas-abiertas``): an invoice or note not fully collected or paid,
    or an opening balance. ``documento`` and ``tercero`` come only when the calling system knows them."""

    id: str
    #: ``None`` in an opening balance; the id to apply collections and payments to.
    documento_id: str | None
    documento: Referencia
    lado: Literal["cobrar", "pagar"]
    tercero: Referencia
    id_fiscal: str
    moneda: str
    importe_original: str
    saldo: str
    emision: str
    vencimiento: str


#: A color of the ERP's look: ``#rgb`` or ``#rrggbb``.
ColorTema = str


class TemaErp(TypedDict, total=False):
    """Only with ``modo="embebido"``: the ERP's look, so the web interface reads as part of it. Every key is
    optional; a missing one keeps the interface's own value."""

    color_primario: ColorTema
    color_texto_primario: ColorTema
    color_fondo: ColorTema
    color_superficie: ColorTema
    color_texto: ColorTema
    color_texto_secundario: ColorTema
    color_borde: ColorTema
    color_exito: ColorTema
    color_advertencia: ColorTema
    color_error: ColorTema
    #: A CSS font list, like ``Inter, sans-serif``.
    fuente: str
    #: Border radius in pixels, 0 to 24.
    radio: int
    esquema: Literal["claro", "oscuro"]
    densidad: Literal["normal", "compacta"]


class AccesoWebEntrada(TypedDict):
    """``POST /v1/accesos-web`` (contract 1.1.0-rc.13): open the web interface for a person already signed in to
    the ERP."""

    #: The person's email: an active account with access to the token's organization.
    correo: str
    #: A path of the web interface to open after signing in, starting with ``/`` (an ``enlace``, for example).
    destino: NotRequired[str]
    #: ``completo`` (default): its own tab. ``embebido``: inside an iframe of the ERP's page, with ``tema``.
    modo: NotRequired[Literal["completo", "embebido"]]
    tema: NotRequired[TemaErp]


class AccesoWeb(TypedDict):
    """A one-time URL: open it right away in the person's browser."""

    #: ``{interface}/acceso?ticket={ticket}``.
    url: str
    #: Seconds the ticket lasts.
    expira_en: int
