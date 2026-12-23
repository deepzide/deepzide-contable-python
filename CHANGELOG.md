# Cambios

Formato: [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). Versiones: [PEP 440](https://peps.python.org/pep-0440/).

## 1.1.0rc14 (sin publicar)

Contrato `contable-conector-v1` (`1.1.0-rc.14`). Equivale a `@deepzide/contable` 1.1.0-rc.14 de Node. Compatible con 1.1.0rc12. Incluye lo del contrato `1.1.0-rc.13`, que no se publicó por separado.

- `client.web_access.create(acceso)` (`POST /v1/accesos-web`, scope `contable.acceso_web`): una URL de un solo uso que abre la interfaz web del contable con la sesión de la persona, en su pestaña o embebida en la página del ERP (`"modo": "embebido"`, con `tema`). Tipos `AccesoWebEntrada`, `AccesoWeb`, `TemaErp` y `ColorTema`.
- `fecha` (opcional) en `ReferenciaComprobante`: la fecha de emisión del comprobante que corrige una nota. Algunos proveedores de facturación la exigen cuando el servicio no emitió ese comprobante.

## 1.1.0rc12 (sin publicar)

Contrato `contable-conector-v1` (`1.1.0-rc.12`). Compatible con 1.1.0rc8. Incluye lo de los contratos `1.1.0-rc.9` a `1.1.0-rc.11`, que no se publicaron por separado.

- `client.purchases.replicate_order(sistema, id_externo, orden)` (`PUT /v1/ordenes-compra`, scope `contable.maestros.escribir`) y `client.purchases.replicate_receipt(sistema, id_externo, remito)` (`PUT /v1/remitos`): el cruce de tres vías con las facturas del proveedor. Devuelven `PurchaseOrderResult` (`conciliacion`, `status`, `created`) y `GoodsReceiptResult` (`remito`, con el cruce de su orden). Tipos `OrdenCompra`, `LineaOrdenCompra`, `Remito`, `LineaRemito`, `ConciliacionOrdenCompra` (también los `datos` de `orden_compra.conciliada`), `DocumentoConciliado` y `ResultadoRemito`.
- `iva` en `LecturaMes` (tipo `IvaMes`): la liquidación de IVA del mes, con `estado`, `neto`, `a_pagar` y `saldo_a_favor`.
- `enlace` en `Documento` y `ResultadoTesoreria`: el enlace estable a la interfaz web del contable, o `None` si la organización no la configuró.
- El servicio procesa `inventario.cerrado` e `importacion.*`. Tipos nuevos para sus `datos`: `InventarioCerrado` (con `Merma`) y `EventoImportacion` (con `ConceptoImportacion` y `CostoFinal`).

## 1.1.0rc8 (sin publicar)

Contrato `contable-conector-v1` (`1.1.0-rc.8`). Compatible con 1.1.0rc7.

- `client.treasury.collect(movimiento)` (`POST /v1/cobros`, scope `contable.tesoreria.escribir`): registra un cobro del ERP, o lo vincula al que el contable ya tenía desde el banco (`conciliado`). Devuelve `TreasuryResult` (`resultado`, `status`, `created`). Tipos `MovimientoTesoreriaEntrada`, `Aplicacion`, `RetencionAplicada`, `Cheque` y `ResultadoTesoreria` (con `pendientes`, `revisar` y `anulado`).
- `client.treasury.refund(movimiento)` (`POST /v1/pagos` con `devolucion`): una devolución a un cliente.
- `client.treasury.collection(...)`, `refund_status(...)`, `cancel_collection(...)` y `cancel_refund(...)`: leer y anular por origen.
- `client.masters.map_treasury(mapeos)` (`PUT /v1/mapeos/tesoreria`, tipo `MapeoTesoreria`): cada caja o banco del ERP a una cuenta de tesorería del contable.

## 1.1.0rc7 (sin publicar)

Contrato `contable-conector-v1` (`1.1.0-rc.7`). Compatible con 1.1.0rc5. Incluye lo del contrato `1.1.0-rc.6`, que no se publicó por separado.

- `client.reading.month(anio, mes)` (`GET /v1/lectura/mes`, tipo `LecturaMes`): cómo está la contabilidad de un mes. Trae si el período está cerrado, los comprobantes del mes (por registrar, observados y registrados) y cada retención con su liquidación (`pendiente`, `declarada` o `pagada`).
- `client.reading.cash(desde, hasta)` (`GET /v1/lectura/tesoreria`, tipo `LecturaTesoreria`): lo cobrado y lo pagado en cada mes del rango, de hasta 24 meses, en la moneda funcional.

- `client.treasury.open_items(...)` (`GET /v1/partidas-abiertas`, scope `contable.tesoreria.leer`, tipo `PartidaAbierta`): lo que los terceros todavía deben o se les debe según el contable, página tras página. Filtra por `lado` (`cobrar`, `pagar`), `tercero_id_externo` (el id del tercero en el sistema que consulta) e `id_fiscal`. El dinero a cuenta no aparece.
- `centro_costo_codigo` (opcional) en `EmisionEntrada` y `LineaEmision`: cuando la DGI acepta el CFE, cada línea de la venta queda en ese centro de costo (el de la línea, si no el de la emisión, si no el del mapeo de `unidad_externa`). Un código desconocido o inactivo responde `ValidationError`.
- `centro_costo_codigo` (opcional) también en `DocumentoEntrada` y `LineaDocumento`, en lugar de `centro_costo_id`.
- El servicio envía `pago.aplicado` con cualquier pago a un proveedor, no solo con los lotes de pagos.

## 1.1.0rc5 (9/12/2026)

Contrato `contable-conector-v1` (`1.1.0-rc.5`). Compatible con 1.1.0rc4.

- El servicio procesa `unidad.creada` y `unidad.modificada` por `client.erp_events.send(...)`. Tipo nuevo `UnidadErp` (`nombre`, `centro_costo_codigo`) para sus `datos`: con `centro_costo_codigo` el local queda mapeado a ese centro; sin él, uno nuevo espera en los locales pendientes del contador.

## 1.1.0rc4 (8/12/2026)

Contrato `contable-conector-v1` (`1.1.0-rc.4`). Compatible con 1.1.0rc3.

- `client.erp_events.send(evento)` (`POST /v1/eventos-erp`, tipos `EventoEntrada`, `EventoRecibido`): informa un hecho del ERP que no tiene endpoint propio, con el `id` del evento como clave de idempotencia. Devuelve `ErpEventResult` (`evento`, `status`, `created`). Hoy el servicio procesa `comprobante.estado_fiscal` (`datos`: `ComprobanteEstadoFiscal`); los demás tipos responden `ValidationError` con `codigo` `TIPO_NO_SOPORTADO` hasta su fase.

## 1.1.0rc3 (8/12/2026)

Contrato `contable-conector-v1` (`1.1.0-rc.3`). Compatible con 1.1.0rc2.

- `client.masters.replicate_cost_center(codigo, centro)` (`PUT /v1/centros-costo/{codigo}`, tipo `CentroCostoReplica`): cuando la organización eligió que el ERP mantiene sus centros de costo, el ERP los crea, renombra, mueve desde una fecha (`vigente_desde`) y activa o inactiva. Devuelve `CostCenterResult` (`centro`, `status`, `created`). Si el servicio contable mantiene los centros, `ConflictError` con `codigo` `ESTRUCTURA_DEL_SERVICIO`.
- `CentroCosto.tipo` (`operativo`, `apoyo`) y `CentroCosto.activo`.

## 1.1.0rc2 (8/12/2026)

Contrato `contable-conector-v1` (`1.1.0-rc.2`). Compatible con 1.1.0rc1.

- `Receptor.email` (opcional) en `client.emissions.create(...)`: el proveedor de facturación le envía el PDF del comprobante al receptor una vez emitido.

## 1.1.0rc1 (8/12/2026)

Contrato `contable-conector-v1` (`1.1.0-rc.1`). Todo es compatible con 1.0.0rc1.

- `DatosFiscales.identificador_unico`: el identificador único del comprobante donde el país lo usa (el UUID del CFDI en México). Con el emisor, es la clave de unicidad del documento.
- `DocumentoEntrada` y `Documento`: `condicion_pago` (`CondicionPago`: `contado`, `credito`) y `estado_fiscal` (`EstadoFiscal`).
- `client.reading.result(...)` y `client.reading.expenses(...)`: la API de lectura (`GET /v1/lectura/resultado` y `/gastos`, scope `contable.lectura.leer`), con los tipos `LecturaResultado`, `ComparacionResultado`, `LecturaGastos` y `LineaGasto`.
- El contrato incluido trae además `GET /v1/lectura/retirable` y `POST /v1/eventos-erp`. El cliente los sumará cuando el servicio los ofrezca.

## 1.0.0rc1 (4/12/2026)

Primera versión pública. Contrato `contable-conector-v1` (`1.0.0-rc.1`).

- Cliente `ConnectorClient`: token OAuth2 renovado solo, `DZ-Razon-Social`, `Idempotency-Key` estable, reintentos de lo pasajero con `Retry-After`, errores tipados con el `codigo` del contrato y recorrido por cursor.
- Documentos: alta idempotente por versión, consulta, búsqueda por id externo, reclasificación y acuse.
- Terceros, plan de cuentas, centros de costo y mapeo de locales.
- Eventos (`GET /v1/eventos`) y suscripciones de webhooks; `verify_webhook` verifica la firma (Standard Webhooks).
- Emisión de CFE (`/v1/emisiones`), incluido el e-Remito (181), y su PDF.
