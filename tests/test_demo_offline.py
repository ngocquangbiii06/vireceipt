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

    first, mismatch = load_predictions(output / "SYNTHETIC_DEMO-predictions.jsonl")
    assert first.id == "r0001" and first.extra["verification_issues"] == []
    assert mismatch.id == "r0002" and mismatch.decision == "review"
    assert mismatch.extra["schema_valid"]
    assert mismatch.extra["demo"] == "SYNTHETIC_DEMO"
    assert any(issue["code"] == "total" for issue in mismatch.extra["verification_issues"])

    gold = load_gold(output / "SYNTHETIC_DEMO-gold.jsonl")
    assert [row.id for row in gold] == [first.id, mismatch.id]
    assert all(row.receipt["total"] == 20000 for row in gold)
    assert all((output / row.image).read_bytes().startswith(b"\x89PNG\r\n\x1a\n") for row in gold)

    (report_file,) = output.glob("SYNTHETIC_DEMO-reports/*.json")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    assert report["meta"]["run_name"] == "SYNTHETIC_DEMO" and report["meta"]["split"] == "val"
    assert report["summary"]["n"] == 2 and report["summary"]["all_correct"] == 1
    assert report_file.with_suffix(".md").is_file()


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
