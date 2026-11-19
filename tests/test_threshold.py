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


@pytest.mark.parametrize(
    "input_option,alias",
    [("--gold", None), ("--pred", None), ("--gold", "symlink"), ("--pred", "hardlink")],
)
def test_report_cannot_overwrite_an_input(threshold_args, monkeypatch, capsys, input_option, alias):
    from vireceipt.eval.threshold import main

    args, out = threshold_args
    source = Path(args[args.index(input_option) + 1])
    original = source.read_bytes()
    if alias == "symlink":
        try:
            out.symlink_to(source)
        except OSError as error:
            pytest.skip(f"Cannot create symlink: {error}")
    elif alias == "hardlink":
        out.hardlink_to(source)
    else:
        out = source

    opened = []
    original_open = Path.open

    def track_open(path, *args, **kwargs):
        if path.parent == source.parent:
            opened.append(path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", track_open)
    with pytest.raises(SystemExit) as exc:
        main([*args, "--out", str(out), "--overwrite"])
    assert exc.value.code == 2
    assert f"--out must not refer to the same file as {input_option}" in capsys.readouterr().err
    assert opened == []
    assert source.read_bytes() == original


def test_threshold_scores_and_hashes_each_input_from_one_read(threshold_args, monkeypatch):
    from vireceipt.eval import threshold

    args, out = threshold_args
    inputs = {Path(args[1]): "gold_sha256", Path(args[3]): "pred_sha256"}
    snapshots = {path: path.read_bytes() for path in inputs}
    reads = []
    original_open, original_score = Path.open, threshold.score_all

    def track_open(path, mode="r", *args, **kwargs):
        if path in inputs and mode.startswith("r"):
            reads.append(path)
        return original_open(path, mode, *args, **kwargs)

    def score_and_replace(gold, predictions):
        results = original_score(gold, predictions)
        for path in inputs:
            path.write_bytes(b"replacement")
        return results

    monkeypatch.setattr(Path, "open", track_open)
    monkeypatch.setattr(threshold, "score_all", score_and_replace)
    assert threshold.main(args) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["threshold"] == 0.5
    assert {key: report[key] for key in inputs.values()} == {
        key: hashlib.sha256(snapshots[path]).hexdigest() for path, key in inputs.items()
    }
    assert reads == list(inputs)


def test_threshold_report_explains_scope_and_remains_compatible(threshold_args):
    from vireceipt.decision import load_threshold
    from vireceipt.eval.threshold import main

    args, out = threshold_args
    assert main(args) == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    scope = report.pop("scope")
    assert "confidence >= threshold" in scope
    assert "Verifier and grounding" in scope
    assert "accepted_accuracy does not guarantee final accept accuracy" in scope
    assert load_threshold(out) == 0.5

    out.write_text(json.dumps(report), encoding="utf-8")
    assert load_threshold(out) == 0.5
