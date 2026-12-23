"""Python client of the DeepZide accounting service's Connector SDK (contract ``contable-conector-v1``).

    from deepzide_contable import ConnectorClient

    client = ConnectorClient(base_url, client_id, client_secret, legal_entity_id=legal_entity_id)
    result = client.documents.create(documento)

Standard library only. See the README for the full guide.
"""

__version__ = "1.1.0rc14"

from deepzide_contable.client import (  # __version__ first: the client reads it
    ApiResponse,
    ConnectorClient,
    CostCenterResult,
    DocumentResult,
    EmissionResult,
    ErpEventResult,
    EventPage,
    GoodsReceiptResult,
    PurchaseOrderResult,
    ReplicaResult,
    TreasuryResult,
    WebAccess,
    stable_key,
)
from deepzide_contable.errors import (
    AuthenticationError,
    ConflictError,
    ConnectorError,
    LockedError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitedError,
    ServerError,
    TransportError,
    ValidationError,
    WebhookVerificationError,
)
from deepzide_contable.transport import HttpResponse, Transport, UrllibTransport
from deepzide_contable.webhooks import verify as verify_webhook

__all__ = [
    "ApiResponse",
    "AuthenticationError",
    "ConflictError",
    "ConnectorClient",
    "ConnectorError",
    "CostCenterResult",
    "DocumentResult",
    "EmissionResult",
    "ErpEventResult",
    "EventPage",
    "GoodsReceiptResult",
    "HttpResponse",
    "LockedError",
    "NotFoundError",
    "PermissionDeniedError",
    "PurchaseOrderResult",
    "RateLimitedError",
    "ReplicaResult",
    "ServerError",
    "Transport",
    "TransportError",
    "TreasuryResult",
    "UrllibTransport",
    "ValidationError",
    "WebAccess",
    "WebhookVerificationError",
    "__version__",
    "stable_key",
    "verify_webhook",
]
