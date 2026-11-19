"""Fixed synthetic_demo predictions for local demos without OCR or model inference."""

import os
import re
import ssl
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING

from vireceipt.database import DatabaseConfig
from vireceipt.extraction import ExtractionResult

if TYPE_CHECKING:
    from fastapi import FastAPI, Request, Response
    from starlette.middleware.base import RequestResponseEndpoint

_receipt_id: ContextVar[str | None] = ContextVar("demo_receipt_id", default=None)


class _DemoDatabaseConfig(DatabaseConfig):
    def ssl_context(self) -> ssl.SSLContext | bool:
        """Allow a plain connection to the unpublished demo Postgres service."""
        if self.host == "db":
            return False
        return super().ssl_context()


def extract(image: Path) -> ExtractionResult:
    """Return a fixed synthetic_demo receipt with confidence based on the receipt ID."""
    match = re.fullmatch(r"r([0-9]{4})", _receipt_id.get() or image.stem)
    confidence = 0.9 if match and int(match[1]) % 2 == 0 else 0.5
    return ExtractionResult(
        {
            "schema_version": "1.0",
            "seller": {"name": "synthetic_demo", "address": None, "phone": None, "tax_code": None},
            "issued_at": {"date": "2024-01-15", "time": "09:30"},
            "items": [{"name": "Bánh mì", "quantity": 2, "unit_price": 10000, "amount": 20000}],
            "subtotal": 20000,
            "discount": 0,
            "vat": 0,
            "total": 20000,
            "currency": "VND",
            "payment_method": "cash",
        },
        confidence=confidence,
    )


def create_demo_app() -> "FastAPI":
    """Create the demo API with optional PostgreSQL storage."""
    from vireceipt.api import create_app

    password = os.environ.get("VIRECEIPT_DEMO_DB_PASSWORD")
    store = None
    if password is not None:
        from vireceipt.database import init_database
        from vireceipt.request_store import RequestStore

        config = _DemoDatabaseConfig(
            host=os.environ.get("VIRECEIPT_DEMO_DB_HOST", "127.0.0.1"),
            user="vireceipt",
            database="vireceipt",
            password=password,
        )
        try:
            init_database(config)
        except Exception:
            raise RuntimeError("PostgreSQL storage initialization failed") from None
        store = RequestStore(config)

    app = create_app(extract, store=store)

    @app.middleware("http")
    async def bind_receipt_id(
        request: "Request", call_next: "RequestResponseEndpoint"
    ) -> "Response":
        # The shared API gives extractors a temporary path named receipt.png or receipt.jpg.
        token = _receipt_id.set(request.query_params.get("receipt_id"))
        try:
            return await call_next(request)
        finally:
            _receipt_id.reset(token)

    return app
