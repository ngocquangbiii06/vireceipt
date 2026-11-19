"""Regression tests for the round-3 independent review (api/review/training/extractors)."""

import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from vireceipt.api_images import UploadError, validate_image
from vireceipt.decision import decide
from vireceipt.demo_extractor import extract
from vireceipt.eval.io import DataError, load_gold
from vireceipt.extractors.receipt_json import parse_receipt
from vireceipt.review_store import _validate_record
from vireceipt.training import sft_data
from vireceipt.verify import verify_receipt

RECEIPT = extract(Path("r0002.png")).receipt


def _png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (16, 16), "white").save(buf, "PNG")
    return buf.getvalue()


def test_truncated_png_iend_crc_is_rejected() -> None:
    png = _png()
    assert validate_image(png, "image/png") == ".png"
    with pytest.raises(UploadError) as error:
        validate_image(png[:-4], "image/png")
    assert (error.value.status_code, error.value.code) == (422, "invalid_image")


@pytest.mark.parametrize("threshold", [float("nan"), float("inf"), -0.1, 1.5, True, "0.5"])
def test_invalid_threshold_never_accepts(threshold) -> None:
    verification = verify_receipt(RECEIPT)
    assert decide(threshold, 0.0, verification) == ("review", "invalid_threshold")
    assert decide(threshold, 1.0, verification) == ("review", "invalid_threshold")


def test_duplicate_object_keys_are_not_merged() -> None:
    text = json.dumps(RECEIPT).replace('"total": 20000', '"total": 200000, "total": 20000')
    assert text != json.dumps(RECEIPT)
    assert parse_receipt(text) == text
    assert parse_receipt(json.dumps(RECEIPT)) == RECEIPT


def test_duplicate_quality_tags_rejected_by_review_store(tmp_path: Path) -> None:
    (tmp_path / "images").mkdir()
    (tmp_path / "images" / "r0002.png").write_bytes(_png())
    row = dict(
        id="r0002",
        image="images/r0002.png",
        store_id="s1",
        source="own",
        quality=["good", "good"],
        receipt=RECEIPT,
    )
    with pytest.raises(ValueError, match="quality"):
        _validate_record(row, tmp_path.resolve())
    row["quality"] = ["good"]
    _validate_record(row, tmp_path.resolve())
    with pytest.raises(DataError):
        load_gold("x.jsonl", content=json.dumps({**row, "quality": ["good", "good"]}).encode())


def test_sft_export_refuses_all_jsonl(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    labels = tmp_path / "all.jsonl"
    labels.write_text("", encoding="utf-8")
    code = sft_data.main(
        [str(labels), "--images-root", str(tmp_path), "--out", str(tmp_path / "sft.jsonl")]
    )
    assert code == 1
    assert "all.jsonl" in capsys.readouterr().err
    assert not (tmp_path / "sft.jsonl").exists()


@pytest.mark.parametrize("status", ["all", "review"])
def test_review_app_keeps_open_job_when_queue_shifts(status: str, monkeypatch) -> None:
    testing = pytest.importorskip("streamlit.testing.v1")
    from vireceipt.review_client import ReviewClientError

    first = "00000000-0000-4000-8000-000000000001"
    second = "00000000-0000-4000-8000-000000000002"
    png = BytesIO()
    Image.new("RGB", (2, 2)).save(png, "PNG")

    class Client:
        base_url = "http://127.0.0.1:8000"
        changed = False
        calls: list = []

        def __init__(self, url):
            pass

        def list_requests(self, *, status, **kw):
            ids = [second] if self.changed and status == "review" else [first, second]
            return {"items": [{"job_id": i} for i in ids]}

        def get(self, job_id):
            revised = job_id == first and self.changed
            return dict(
                receipt_id="r0002",
                revision=int(revised),
                correction=None,
                status="corrected" if revised else "review",
                prediction={"receipt": RECEIPT},
            )

        def image(self, job_id):
            return png.getvalue()

        def correct(self, job_id, body):
            self.calls.append((job_id, body["expected_revision"], body["notes"]))
            raise ReviewClientError(409)

    import vireceipt.api_review_app as review_app

    monkeypatch.setattr(review_app, "ReviewAPIClient", Client)

    def launch():
        from vireceipt.api_review_app import main

        main([])

    app = testing.AppTest.from_function(launch, default_timeout=45).run()
    app.sidebar.selectbox[0].select(status).run()
    assert app.sidebar.selectbox[1].value == first
    app.text_input[0].input("shop-a")
    app.selectbox[0].select("own")
    app.multiselect[0].set_value(["good"])
    app.text_area[1].input("draft A")
    Client.changed = True
    app.button[1].click().run()
    assert app.sidebar.selectbox[1].value == first
    assert app.text_area[1].value == "draft A"
    assert Client.calls == [(first, 0, "draft A")]
    assert len(app.error) == 1
