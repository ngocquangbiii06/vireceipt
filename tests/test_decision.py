from pathlib import Path

import pytest

from vireceipt.checks import Issue
from vireceipt.grounding import GroundingResult
from vireceipt.verify import Verification

VALID = Verification(True, ())
INVALID = Verification(False, ())
WITH_ERROR = Verification(True, (Issue("date", "error", "invalid date"),))
WITH_WARNING = Verification(True, (Issue("date", "warning", "old date"),))
UNGROUNDED = Verification(True, (), GroundingResult(True, ("total",)))


def test_readme_describes_default_review_and_configured_accept():
    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    intro = readme.split("> **Status:", 1)[0]
    decision = readme.split("source images and frozen `data/labels/test.jsonl`", 1)[1].split(
        "Score the resulting JSONL", 1
    )[0]
    for passage in (intro, decision):
        assert "`review`" in passage and "`no_threshold`" in passage
        assert "threshold report" in passage and "`accept`" in passage


@pytest.mark.parametrize(
    "threshold,confidence,verification,error,expected",
    [
        (None, None, INVALID, "extractor_failed", ("review", "no_threshold")),
        (0.8, None, VALID, None, ("review", "no_confidence")),
        (0.8, 0.79, VALID, None, ("review", "below_threshold")),
        (0.8, 0.8, INVALID, None, ("review", "verification_error")),
        (0.8, None, VALID, "extractor_failed", ("review", "verification_error")),
        (0.8, 0.8, WITH_ERROR, None, ("review", "verification_error")),
        (0.8, 0.8, UNGROUNDED, None, ("review", "not_grounded")),
        (0.8, 0.8, WITH_WARNING, None, ("accept", "accepted")),
        (0.0, 0.0, VALID, None, ("accept", "accepted")),
    ],
)
def test_decision_requires_confidence_and_verification(
    threshold, confidence, verification, error, expected
):
    from vireceipt.decision import decide

    assert decide(threshold, confidence, verification, error=error) == expected


@pytest.mark.parametrize(
    "content,expected",
    [('{"split":"val","threshold":1}', 1.0), ('{"split":"train","threshold":null}', None)],
)
def test_load_threshold_accepts_validation_and_training_reports(tmp_path, content, expected):
    from vireceipt.decision import load_threshold

    report = tmp_path / "threshold.json"
    report.write_text(content, encoding="utf-8")
    assert load_threshold(report) == expected


@pytest.mark.parametrize(
    "content",
    [
        None,
        "bad json",
        "[]",
        "{}",
        '{"split":"val"}',
        '{"threshold":0.8}',
        '{"split":"val","threshold":0.8,"coverage":NaN}',
    ]
    + [
        '{"split":"val","threshold":' + threshold + "}"
        for threshold in ("-0.01", "1.01", "true", '"0.8"', "NaN", "Infinity")
    ],
)
def test_load_threshold_rejects_bad_reports(tmp_path, content):
    from vireceipt.decision import load_threshold

    report = tmp_path / "threshold.json"
    if content is not None:
        report.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="Threshold report"):
        load_threshold(report)


def test_threshold_loader_never_opens_frozen_test_labels(tmp_path, monkeypatch):
    from vireceipt.decision import load_threshold

    monkeypatch.setattr(Path, "open", lambda *args, **kwargs: pytest.fail("Opened test labels"))
    with pytest.raises(ValueError, match="frozen test labels"):
        load_threshold(tmp_path / "data" / "labels" / "test.jsonl")
