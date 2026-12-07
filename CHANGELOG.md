# Cambios

Formato: [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/). Versiones: [PEP 440](https://peps.python.org/pep-0440/).

## 1.1.0rc1 (sin publicar)

Contrato `contable-conector-v1` (`1.1.0-rc.1`). Todo es compatible con 1.0.0rc1.

- `DatosFiscales.identificador_unico`: el identificador único del comprobante donde el país lo usa (el UUID del CFDI en México). Con el emisor, es la clave de unicidad del documento.
- `DocumentoEntrada` y `Documento`: `condicion_pago` (`CondicionPago`: `contado`, `credito`) y `estado_fiscal` (`EstadoFiscal`).
- El contrato incluido trae la API de lectura (`/v1/lectura/*`) y `POST /v1/eventos-erp`. El cliente las sumará cuando el servicio las ofrezca.

## 1.0.0rc1 (4/12/2026)

Primera versión pública. Contrato `contable-conector-v1` (`1.0.0-rc.1`).

- Cliente `ConnectorClient`: token OAuth2 renovado solo, `DZ-Razon-Social`, `Idempotency-Key` estable, reintentos de lo pasajero con `Retry-After`, errores tipados con el `codigo` del contrato y recorrido por cursor.
- Documentos: alta idempotente por versión, consulta, búsqueda por id externo, reclasificación y acuse.
- Terceros, plan de cuentas, centros de costo y mapeo de locales.
- Eventos (`GET /v1/eventos`) y suscripciones de webhooks; `verify_webhook` verifica la firma (Standard Webhooks).
- Emisión de CFE (`/v1/emisiones`), incluido el e-Remito (181), y su PDF.
