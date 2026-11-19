"""Load the receipt JSON Schema and validate receipts against it."""

import json
import math
import re
from functools import cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator

SCHEMA_VERSION = "1.0"


@cache
def load_schema() -> dict[str, Any]:
    """Return the receipt JSON Schema shipped with the package."""
    text = files("vireceipt").joinpath("schemas/receipt.schema.json").read_text(encoding="utf-8")
    return json.loads(text)


@cache
def _validator() -> Draft202012Validator:
    schema = load_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _non_finite_paths(value: Any, path: tuple = ()) -> list[str]:
    """Locate NaN/Infinity numbers, which JSON Schema accepts but JSON itself does not."""
    if isinstance(value, float) and not math.isfinite(value):
        return ["/".join(map(str, path)) or "<root>"]
    children = (
        value.items()
        if isinstance(value, dict)
        else enumerate(value)
        if isinstance(value, list)
        else ()
    )
    return [bad for key, child in children for bad in _non_finite_paths(child, (*path, key))]


def _pattern_errors(receipt: Any) -> list[str]:
    """Re-check the date/time patterns with ASCII-only full matches.

    jsonschema matches with Python regex rules, so a trailing newline or non-ASCII digits
    would pass patterns that the schema file means as ECMA-262 full, ASCII matches.
    """
    issued = receipt.get("issued_at") if isinstance(receipt, dict) else None
    if not isinstance(issued, dict):
        return []
    properties = load_schema()["properties"]["issued_at"]["properties"]
    errors = []
    for field in ("date", "time"):
        value = issued.get(field)
        if isinstance(value, str) and not re.fullmatch(
            properties[field]["pattern"], value, flags=re.ASCII
        ):
            pattern = properties[field]["pattern"]
            errors.append(f"issued_at/{field}: {value!r} does not match '{pattern}'")
    return errors


def validate_receipt(receipt: Any) -> list[str]:
    """Return schema errors for `receipt` as readable strings; an empty list means valid."""
    errors = sorted(_validator().iter_errors(receipt), key=lambda e: list(e.absolute_path))
    messages = [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in errors]
    if not messages:
        messages.extend(_pattern_errors(receipt))
        messages.extend(f"{path}: number must be finite" for path in _non_finite_paths(receipt))
    return messages


def is_valid_receipt(receipt: Any) -> bool:
    """Return True when `receipt` matches the schema."""
    return not validate_receipt(receipt)
