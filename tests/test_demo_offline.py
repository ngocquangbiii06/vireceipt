import json
import subprocess
import sys
from pathlib import Path

from vireceipt.eval.io import load_gold, load_predictions

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "demo_offline.py"


def run_demo(output: Path, *, without_pillow: bool = False) -> subprocess.CompletedProcess[str]:
    launcher = []
    if without_pillow:
        launcher = [
            "-c",
            "import runpy, sys; sys.modules['PIL'] = None; "
            "sys.argv.pop(0); runpy.run_path(sys.argv[0], run_name='__main__')",
        ]
    return subprocess.run(
        [sys.executable, *launcher, str(SCRIPT), "--out", str(output)],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


def test_offline_demo_runs_verifier_and_eval(tmp_path):
    output = tmp_path / "demo"
    result = run_demo(output)
    assert result.returncode == 0, result.stderr
    assert "SYNTHETIC_DEMO" in result.stdout

    val_predictions = load_predictions(output / "SYNTHETIC_DEMO-predictions.jsonl")
    first, mismatch = val_predictions[:2]
    assert first.id == "r0001" and first.extra["verification_issues"] == []
    assert mismatch.id == "r0002" and mismatch.decision == "review"
    assert mismatch.extra["schema_valid"]
    assert mismatch.extra["demo"] == "SYNTHETIC_DEMO"
    assert any(issue["code"] == "total" for issue in mismatch.extra["verification_issues"])

    gold = load_gold(output / "SYNTHETIC_DEMO-gold.jsonl")
    assert [row.id for row in gold] == [row.id for row in val_predictions]
    assert all(row.receipt["total"] == 20000 for row in gold)
    assert all((output / row.image).read_bytes().startswith(b"\x89PNG\r\n\x1a\n") for row in gold)

    (report_file,) = output.glob("SYNTHETIC_DEMO-reports/*.json")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    assert report["meta"]["run_name"] == "SYNTHETIC_DEMO" and report["meta"]["split"] == "val"
    assert report["summary"]["n"] == len(val_predictions)
    assert report["summary"]["all_correct"] == len(val_predictions) - 2
    assert report_file.with_suffix(".md").is_file()

    threshold_path = output / "SYNTHETIC_DEMO-threshold.json"
    threshold_report = json.loads(threshold_path.read_text(encoding="utf-8"))
    assert threshold_report["split"] == "val"
    assert threshold_report["accepted"] >= 20
    assert threshold_report["n"] == len(val_predictions)
    assert threshold_report["accepted_accuracy"] >= threshold_report["target_accuracy"]
    assert len(threshold_report["curve"]) > 1
    assert threshold_report["curve"][0]["accepted_accuracy"] < threshold_report["target_accuracy"]
    assert f"target_accuracy={threshold_report['target_accuracy']:.2f}" in result.stdout

    new_predictions = load_predictions(output / "new" / "SYNTHETIC_DEMO-predictions.jsonl")
    assert {row.id for row in new_predictions}.isdisjoint(row.id for row in val_predictions)
    assert {(row.decision, row.extra["decision_reason"]) for row in new_predictions} == {
        ("accept", "accepted"),
        ("review", "below_threshold"),
        ("review", "verification_error"),
    }
    (invalid,) = (
        row for row in new_predictions if row.extra["decision_reason"] == "verification_error"
    )
    assert invalid.extra["schema_valid"]
    assert any(issue["severity"] == "error" for issue in invalid.extra["verification_issues"])

    threshold = threshold_report["threshold"]
    for row in new_predictions:
        assert row.extra["threshold"] == threshold
        assert row.extra["demo"] == "SYNTHETIC_DEMO"
        assert (
            row.confidence < threshold
            if row.extra["decision_reason"] == "below_threshold"
            else row.confidence >= threshold
        )
        assert any(
            all(
                part in line.split()
                for part in (row.id, row.decision, row.extra["decision_reason"])
            )
            for line in result.stdout.splitlines()
        )


def test_offline_demo_refuses_existing_directory(tmp_path):
    result = run_demo(tmp_path)
    assert result.returncode == 2
    assert "already exists" in result.stderr
    assert list(tmp_path.iterdir()) == []


def test_offline_demo_can_write_pngs_without_pillow(tmp_path):
    output = tmp_path / "fallback"
    result = run_demo(output, without_pillow=True)
    assert result.returncode == 0, result.stderr
    png = (output / "SYNTHETIC_DEMO-r0001.png").read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert b"Description\x00SYNTHETIC_DEMO" in png
