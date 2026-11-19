"""Threshold report validation and extraction decisions."""

import json
import math
from pathlib import Path
from typing import Literal, Never

from vireceipt.verify import Verification


def _reject_constant(value: str) -> Never:
    raise ValueError(f"Invalid JSON constant {value}")


def load_threshold(path: Path) -> float | None:
    """Read the selected threshold from a train or validation report, with or without scope."""
    try:
        path = path.resolve()
    except (OSError, RuntimeError, ValueError):
        raise ValueError("Threshold report path could not be resolved") from None
    if tuple(part.casefold() for part in path.parts[-3:]) == ("data", "labels", "test.jsonl"):
        raise ValueError("Threshold report cannot use frozen test labels")
    try:
        report = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_constant)
    except (OSError, ValueError, RecursionError):
        raise ValueError("Threshold report must be a readable UTF-8 JSON file") from None
    if not isinstance(report, dict) or not {"split", "threshold"} <= report.keys():
        raise ValueError("Threshold report requires split and threshold keys")
    if report["split"] not in ("val", "train"):
        raise ValueError("Threshold report split must be val or train")
    value = report["threshold"]
    if value is None:
        return None
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError("Threshold report threshold must be null or a number in [0, 1]")
    return float(value)


def decide(
    threshold: float | None,
    confidence: float | None,
    verification: Verification,
    *,
    error: str | None = None,
) -> tuple[Literal["review", "accept"], str]:
    """Return the decision and the first applicable reason."""
    if threshold is None:
        return "review", "no_threshold"
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, int | float)
        or not math.isfinite(threshold)
        or not 0 <= threshold <= 1
    ):
        return "review", "invalid_threshold"
    if (
        error is not None
        or not verification.schema_valid
        or any(issue.severity == "error" for issue in verification.issues)
    ):
        return "review", "verification_error"
    if confidence is None:
        return "review", "no_confidence"
    if confidence < threshold:
        return "review", "below_threshold"
    if verification.grounding.checked and verification.grounding.unsupported_fields:
        return "review", "not_grounded"
    return "accept", "accepted"
