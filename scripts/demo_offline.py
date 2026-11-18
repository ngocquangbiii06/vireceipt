"""Select a threshold on synthetic validation receipts and apply it to a new batch."""

import argparse
import json
import struct
import zlib
from dataclasses import replace
from pathlib import Path
from typing import Any

from vireceipt.decision import load_threshold
from vireceipt.demo_extractor import extract
from vireceipt.eval.cli import main as eval_main
from vireceipt.eval.io import Prediction
from vireceipt.eval.threshold import main as threshold_main
from vireceipt.extraction import ExtractionResult, extract_images, write_predictions

MARKER = "SYNTHETIC_DEMO"
TARGET_ACCURACY = 0.95
VAL_IDS = tuple(f"r{number:04d}" for number in range(1, 23))
NEW_IDS = ("r0023", "r0024", "r0025")
TOTAL_MISMATCH_IDS = {"r0002", "r0022"}
INVALID_DATE_ID = "r0025"
CONFIDENCE_BY_ID = {"r0002": 0.50, "r0020": 0.80, "r0022": 0.50, "r0024": 0.50}
REPO_ROOT = Path(__file__).resolve().parents[1]


def _png_chunk(kind: bytes, content: bytes) -> bytes:
    return (
        struct.pack(">I", len(content))
        + kind
        + content
        + struct.pack(">I", zlib.crc32(kind + content))
    )


def _write_image(path: Path, record_id: str, receipt: dict[str, Any]) -> None:
    try:
        from PIL import Image, ImageDraw, PngImagePlugin
    except ImportError:
        # One white grayscale pixel, with an uncompressed provenance label.
        path.write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
            + _png_chunk(b"tEXt", b"Description\0" + MARKER.encode("ascii"))
            + _png_chunk(b"IDAT", zlib.compress(b"\x00\xff"))
            + _png_chunk(b"IEND", b"")
        )
        return

    image = Image.new("RGB", (260, 150), "white")
    item = receipt["items"][0]
    text = (
        f"{MARKER}   {record_id}\n"
        f"{receipt['issued_at']['date']} {receipt['issued_at']['time']}\n\n"
        f"{item['quantity']} x Banh mi   {item['amount']:,} VND\n"
        f"TOTAL   {receipt['total']:,} VND"
    )
    ImageDraw.Draw(image).multiline_text((12, 12), text, fill="black", spacing=6)
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Description", MARKER)
    image.save(path, pnginfo=metadata)


def _extract_for_demo(image: Path) -> ExtractionResult:
    record_id = image.stem.removeprefix(f"{MARKER}-")
    result = extract(image)
    if record_id in TOTAL_MISMATCH_IDS:
        result.receipt["total"] += 10000
    if record_id == INVALID_DATE_ID:
        result.receipt["issued_at"]["date"] = "2024-02-31"
    return replace(result, confidence=CONFIDENCE_BY_ID.get(record_id, 0.90))


def _generate_images(out: Path, ids: tuple[str, ...]) -> dict[str, Path]:
    images = {record_id: out / f"{MARKER}-{record_id}.png" for record_id in ids}
    for record_id, image in images.items():
        _write_image(image, record_id, extract(image).receipt)
    return images


def _run_batch(
    images: dict[str, Path], output: Path, *, threshold: float | None = None
) -> list[Prediction]:
    predictions = extract_images(images, _extract_for_demo, threshold=threshold)
    for prediction in predictions:
        prediction.extra["demo"] = MARKER
    write_predictions(predictions, output)
    return predictions


def main(argv: list[str] | None = None) -> int:
    """Generate synthetic files in a fresh directory and print the threshold decisions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    out = parser.parse_args(argv).out
    if any(out.resolve().is_relative_to(REPO_ROOT / name) for name in ("data", "locks", "results")):
        parser.error("--out must be outside the repository's data, locks and results directories")
    try:
        out.mkdir(parents=True)
    except FileExistsError:
        parser.error("--out already exists")

    gold_path = out / f"{MARKER}-gold.jsonl"
    pred_path = out / f"{MARKER}-predictions.jsonl"
    images = _generate_images(out, VAL_IDS)
    with gold_path.open("w", encoding="utf-8") as stream:
        for record_id, image in images.items():
            receipt = extract(image).receipt
            row = {"id": record_id, "store_id": MARKER, "receipt": receipt, "image": image.name}
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    _run_batch(images, pred_path)

    val_args = ["--gold", str(gold_path), "--pred", str(pred_path), "--split", "val"]
    status = eval_main([*val_args, "--run-name", MARKER, "--out", str(out / f"{MARKER}-reports")])
    if status:
        return status

    threshold_path = out / f"{MARKER}-threshold.json"
    print(f"{MARKER} val threshold selection (target_accuracy={TARGET_ACCURACY:.2f})")
    status = threshold_main(
        [*val_args, "--target-accuracy", str(TARGET_ACCURACY), "--out", str(threshold_path)]
    )
    if status:
        return status

    new_out = out / "new"
    new_out.mkdir()
    predictions = _run_batch(
        _generate_images(new_out, NEW_IDS),
        new_out / pred_path.name,
        threshold=load_threshold(threshold_path),
    )
    print(f"\n{MARKER} new batch")
    print("id     confidence  decision  decision_reason")
    for prediction in predictions:
        print(
            f"{prediction.id}  {prediction.confidence:>10.2f}  "
            f"{prediction.decision:<8}  {prediction.extra['decision_reason']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
