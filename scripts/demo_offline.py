"""Run the extraction, verification and evaluation pipeline on synthetic receipts."""

import argparse
import json
import struct
import zlib
from pathlib import Path
from typing import Any

from vireceipt.demo_extractor import extract
from vireceipt.eval.cli import main as eval_main
from vireceipt.extraction import ExtractionResult, extract_images, write_predictions

MARKER = "SYNTHETIC_DEMO"
MISMATCH_ID = "r0002"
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
    result = extract(image)
    if image.stem == f"{MARKER}-{MISMATCH_ID}":
        result.receipt["total"] += 10000
    return result


def main(argv: list[str] | None = None) -> int:
    """Generate synthetic files in a fresh output directory and print the eval summary."""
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
    images = {record_id: out / f"{MARKER}-{record_id}.png" for record_id in ("r0001", MISMATCH_ID)}
    with gold_path.open("w", encoding="utf-8") as stream:
        for record_id, image in images.items():
            receipt = extract(image).receipt
            _write_image(image, record_id, receipt)
            row = {"id": record_id, "store_id": MARKER, "receipt": receipt, "image": image.name}
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    predictions = extract_images(images, _extract_for_demo)
    for prediction in predictions:
        prediction.extra["demo"] = MARKER
        codes = ", ".join(issue["code"] for issue in prediction.extra["verification_issues"])
        print(f"{MARKER} {prediction.id} {prediction.decision} ({codes or 'no verifier issues'})")
    write_predictions(predictions, pred_path)

    return eval_main(
        [
            "--gold",
            str(gold_path),
            "--pred",
            str(pred_path),
            "--split",
            "val",
            "--run-name",
            MARKER,
            "--out",
            str(out / f"{MARKER}-reports"),
        ]
    )


if __name__ == "__main__":
    raise SystemExit(main())
