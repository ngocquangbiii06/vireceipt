import hashlib
import json
from pathlib import Path

import pytest


@pytest.fixture
def threshold_args(tmp_path, receipt):
    gold = tmp_path / "gold.jsonl"
    pred = tmp_path / "pred.jsonl"
    out = tmp_path / "threshold.json"
    rows = [(0.0, None), (0.5, receipt), (0.5, None), (0.8, receipt), (None, receipt)]
    gold.write_text(
        "\n".join(
            json.dumps({"id": str(i), "store_id": "s", "receipt": receipt})
            for i in range(len(rows))
        ),
        encoding="utf-8",
    )
    pred.write_text(
        "\n".join(
            json.dumps({"id": str(i), "confidence": confidence, "receipt": value})
            for i, (confidence, value) in enumerate(rows)
        ),
        encoding="utf-8",
    )
    return [
        "--gold",
        str(gold),
        "--pred",
        str(pred),
        "--split",
        "val",
        "--out",
        str(out),
        "--target-accuracy",
        "0.66",
        "--min-accepted",
        "2",
    ], out


def test_selects_highest_coverage_without_splitting_ties(threshold_args, capsys):
    from vireceipt.eval.threshold import main

    args, out = threshold_args
    assert main(args) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["threshold"] == 0.5
    assert (report["n"], report["accepted"], report["coverage"]) == (5, 3, 0.6)
    assert report["accepted_accuracy"] == 2 / 3
    assert [(p["threshold"], p["accepted"]) for p in report["curve"]] == [
        (0.0, 4),
        (0.5, 3),
        (0.8, 1),
    ]
    assert report["gold_sha256"] == hashlib.sha256(Path(args[1]).read_bytes()).hexdigest()
    assert report["pred_sha256"] == hashlib.sha256(Path(args[3]).read_bytes()).hexdigest()
    assert "0.667" in capsys.readouterr().out


def test_no_eligible_threshold_still_writes_report(threshold_args, capsys):
    from vireceipt.eval.threshold import main

    args, out = threshold_args
    assert main([*args, "--target-accuracy", "1"]) == 1
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["threshold"] is None
    assert report["accepted"] == 0
    assert report["accepted_accuracy"] is None
    assert len(report["curve"]) == 3
    assert "no_threshold" in capsys.readouterr().out


@pytest.mark.parametrize(
    "option,value", [("--split", "test"), ("--gold", "test.jsonl"), ("--pred", "TEST.JSONL")]
)
def test_test_split_guard_runs_before_either_input_is_loaded(
    threshold_args, monkeypatch, option, value
):
    from vireceipt.eval import threshold

    def unexpected_read(*args):
        pytest.fail("input loader called before rejecting test")

    monkeypatch.setattr(threshold, "load_gold", unexpected_read)
    monkeypatch.setattr(threshold, "load_predictions", unexpected_read)
    args, out = threshold_args
    with pytest.raises(SystemExit) as exc:
        threshold.main([*args, option, value])
    assert exc.value.code == 2
    assert not out.exists()


def test_report_requires_overwrite_flag(threshold_args):
    from vireceipt.eval.threshold import main

    args, out = threshold_args
    out.write_text("original", encoding="utf-8")
    assert main(args) != 0
    assert out.read_text(encoding="utf-8") == "original"
    assert main([*args, "--overwrite"]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["threshold"] == 0.5
