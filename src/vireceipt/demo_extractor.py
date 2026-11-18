"""Fixed synthetic_demo predictions for local demos without OCR or model inference."""

import os
import ssl
from pathlib import Path
from typing import TYPE_CHECKING

from vireceipt.database import DatabaseConfig
from vireceipt.extraction import ExtractionResult

if TYPE_CHECKING:
    from fastapi import FastAPI


class _DemoDatabaseConfig(DatabaseConfig):
    def ssl_context(self) -> ssl.SSLContext | bool:
        """Allow a plain connection to the unpublished demo Postgres service."""
        if self.host == "db":
            return False
        return super().ssl_context()


def extract(image: Path) -> ExtractionResult:
    """Return the same schema-valid synthetic_demo receipt for any image."""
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
        }
    )


def create_demo_app() -> "FastAPI":
    """Create the demo API with optional PostgreSQL storage."""
    from vireceipt.api import create_app

    password = os.environ.get("VIRECEIPT_DEMO_DB_PASSWORD")
    if password is None:
        return create_app(extract)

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
    return create_app(extract, store=RequestStore(config))
