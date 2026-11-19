"""Select a confidence threshold using labelled training or validation receipts."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict

from vireceipt.eval.io import load_gold, load_predictions
from vireceipt.eval.metrics import ReceiptResult, score_all
from vireceipt.eval.report import git_state


class ThresholdPoint(TypedDict):
    threshold: float
    accepted: int
    coverage: float
    accepted_accuracy: float


def _curve(results: list[ReceiptResult]) -> list[ThresholdPoint]:
    counts: Counter[float] = Counter()
    correct_counts: Counter[float] = Counter()
    for result in results:
        if result.confidence is not None:
            counts[result.confidence] += 1
            correct_counts[result.confidence] += result.all_correct

    points: list[ThresholdPoint] = []
    accepted = correct = 0
    for threshold in sorted(counts, reverse=True):
        accepted += counts[threshold]
        correct += correct_counts[threshold]
        points.append(
            ThresholdPoint(
                threshold=threshold,
                accepted=accepted,
                coverage=accepted / len(results),
                accepted_accuracy=correct / accepted,
            )
        )
    return points[::-1]


def main(argv: list[str] | None = None) -> int:
    """Write a threshold report and return the CLI exit status."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, required=True, help="labels JSONL")
    parser.add_argument("--pred", type=Path, required=True, help="predictions JSONL")
    parser.add_argument("--split", required=True, choices=("val", "train"))
    parser.add_argument("--target-accuracy", type=float, required=True)
    parser.add_argument("--min-accepted", type=int, default=20)
    parser.add_argument("--out", type=Path, required=True, help="threshold report JSON")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)

    if not 0 < args.target_accuracy <= 1:
        parser.error("--target-accuracy must be in (0, 1]")
    if args.min_accepted < 1:
        parser.error("--min-accepted must be positive")

    try:
        resolved = {}
        for path in (args.gold, args.pred, args.out):
            resolved[path] = path.resolve()
            if (
                path.name.casefold() == "test.jsonl"
                or resolved[path].name.casefold() == "test.jsonl"
            ):
                parser.error("test.jsonl cannot be used for threshold selection")

        out = resolved[args.out]
        for option, source in (("--gold", resolved[args.gold]), ("--pred", resolved[args.pred])):
            same_file = out == source
            if not same_file:
                with suppress(FileNotFoundError):
                    same_file = out.samefile(source)
            if same_file:
                parser.error(f"--out must not refer to the same file as {option}")

        gold_bytes = args.gold.read_bytes()
        pred_bytes = (
            gold_bytes if resolved[args.pred] == resolved[args.gold] else args.pred.read_bytes()
        )
        results = score_all(
            load_gold(args.gold, content=gold_bytes),
            load_predictions(args.pred, content=pred_bytes),
        )
        curve = _curve(results)
        selected = next(
            (
                point
                for point in curve
                if point["accepted_accuracy"] >= args.target_accuracy
                and point["accepted"] >= args.min_accepted
            ),
            None,
        )
        git_commit = git_state()["commit"]
        report = {
            "threshold": None,
            "accepted": 0,
            "coverage": 0.0,
            "accepted_accuracy": None,
            **(selected or {}),
            "scope": (
                "At each threshold, the measured set includes all predictions with "
                "confidence >= threshold. Verifier and grounding gates can only remove "
                "predictions from that set, so accepted_accuracy does not guarantee final "
                "accept accuracy."
            ),
            "target_accuracy": args.target_accuracy,
            "min_accepted": args.min_accepted,
            "n": len(results),
            "curve": curve,
            "split": args.split,
            "gold_sha256": hashlib.sha256(gold_bytes).hexdigest(),
            "pred_sha256": hashlib.sha256(pred_bytes).hexdigest(),
            "git_commit": None if git_commit == "unknown" else git_commit,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w" if args.overwrite else "x", encoding="utf-8") as output:
            output.write(json.dumps(report, indent=2) + "\n")
    except FileExistsError:
        print(f"error: {args.out} already exists; pass --overwrite to replace it", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if selected is None:
        print(f"no_threshold; report: {args.out}")
        return 1
    print(
        f"threshold={selected['threshold']:.3f}, accepted={selected['accepted']}/{len(results)}, "
        f"coverage={selected['coverage']:.3f}, "
        f"accepted_accuracy={selected['accepted_accuracy']:.3f}; "
        f"report: {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
