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


# --- round 3b: labeling, eval CLI, scripts -------------------------------------------------


def test_label_image_path_keeps_inner_spaces(tmp_path: Path) -> None:
    from vireceipt.labeling import form

    images = tmp_path / "data" / "images"
    images.mkdir(parents=True)
    for name in ("a b.png", "a  b.png"):
        (images / name).write_bytes(_png())
    label = form.build_record({"id": "r0001", "store_id": "demo", "image": "images/a  b.png"})
    assert label["image"] == "images/a  b.png"
    labels = tmp_path / "all.jsonl"
    labels.write_text(json.dumps(label) + "\n", encoding="utf-8")
    assert [p.name for p in form.unlabeled_images(images, labels)] == ["a b.png"]


def test_concurrent_label_saves_are_all_kept(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from vireceipt.labeling import form

    labels = tmp_path / "labels" / "all.jsonl"

    def save(number: int) -> None:
        form.upsert_record(
            labels,
            form.build_record(
                {"id": f"r{number:04}", "store_id": "s", "image": f"images/{number}.png"}
            ),
        )

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(save, range(1, 17)))
    ids = [json.loads(line)["id"] for line in labels.read_text(encoding="utf-8").splitlines()]
    assert sorted(ids) == [f"r{n:04}" for n in range(1, 17)]
    assert not list(labels.parent.glob("*.lock"))


def _eval(gold, pred, out, *extra):
    from vireceipt.eval import cli

    return cli.main(
        ["--gold", str(gold), "--pred", str(pred), "--run-name", "demo", "--out", str(out), *extra]
    )


def test_eval_refuses_test_labels_under_another_split(gold_path, pred_path, tmp_path, capsys):
    labels = tmp_path / "test.jsonl"
    labels.write_text(gold_path.read_text(encoding="utf-8"), encoding="utf-8")
    assert _eval(labels, pred_path, tmp_path / "out", "--split", "val") == 1
    assert "test.jsonl" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()


def test_changing_out_dir_does_not_reset_the_run_once_rule(gold_path, pred_path, tmp_path, capsys):
    from vireceipt.eval import lock

    lock_file = tmp_path / "test.sha256"
    lock.write_lock(gold_path, lock_file)
    args = ("--split", "test", "--final", "--lock", str(lock_file))
    assert _eval(gold_path, pred_path, tmp_path / "first", *args) == 0
    assert _eval(gold_path, pred_path, tmp_path / "second", *args) == 1
    assert "--rerun-reason" in capsys.readouterr().err
    assert not (tmp_path / "second").exists()
    assert _eval(gold_path, pred_path, tmp_path / "second", *args, "--rerun-reason", "typo") == 0


def test_lock_hash_can_be_computed_from_the_bytes_that_will_be_scored(gold_path, tmp_path):
    from vireceipt.eval import lock

    labels = tmp_path / "labels.jsonl"  # a copy: the fixture is shared by other tests
    labels.write_bytes(gold_path.read_bytes())
    digest, _ = lock.canonical_hash(labels)
    snapshot = labels.read_bytes()
    labels.write_text(
        labels.read_text(encoding="utf-8").replace("08:05", "08:06"), encoding="utf-8"
    )
    assert lock.canonical_hash(labels, content=snapshot)[0] == digest
    assert lock.canonical_hash(labels)[0] != digest


def test_two_val_runs_in_the_same_second_keep_both_reports(
    gold_path, pred_path, tmp_path, monkeypatch
):
    from datetime import UTC, datetime

    from vireceipt.eval import cli

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 20, tzinfo=UTC)

    monkeypatch.setattr(cli, "datetime", Frozen)
    for model in ("A", "B"):
        assert _eval(gold_path, pred_path, tmp_path, "--split", "val", "--model", model) == 0
    models = sorted(
        json.loads(p.read_text(encoding="utf-8"))["meta"]["model"]
        for p in tmp_path.glob("*-demo*-val.json")
    )
    assert models == ["A", "B"]


def test_git_state_survives_output_that_cannot_be_decoded(monkeypatch):
    from types import SimpleNamespace

    from vireceipt.eval import report

    monkeypatch.setattr(
        report.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=None, returncode=0)
    )
    assert report.git_state() == {"commit": "unknown", "dirty": False}


def test_markdown_cell_keeps_pipes_inside_the_cell():
    from vireceipt.eval.report import _cell

    assert _cell("OCR | LLM\nv2") == "OCR \\| LLM v2"
    assert _cell(None) == ""


@pytest.mark.parametrize("url", ["http://127.0.0.1:8000/#", "http://127.0.0.1:8000/?x=1"])
def test_bench_rejects_urls_with_fragment_markers(url, tmp_path, monkeypatch):
    import runpy

    script = Path(__file__).resolve().parents[1] / "scripts" / "bench_api.py"
    monkeypatch.syspath_prepend(str(script.parent))
    module = runpy.run_path(str(script), run_name="bench_for_test")
    with pytest.raises(SystemExit) as stop:
        module["main"](["--base-url", url, "--out", str(tmp_path / "r.json"), "--requests", "1"])
    assert stop.value.code == 2
    assert not (tmp_path / "r.json").exists()


def test_compose_smoke_retries_a_truncated_health_response(monkeypatch):
    import runpy
    from http.client import IncompleteRead

    script = Path(__file__).resolve().parents[1] / "scripts" / "compose_smoke.py"
    module = runpy.run_path(str(script), run_name="smoke_for_test")
    calls = []

    def flaky(base_url, path, **kwargs):
        calls.append(path)
        if len(calls) == 1:
            raise IncompleteRead(b'{"status":')
        return {"status": "ok"}

    wait = module["_wait_for_health"]
    wait.__globals__["_request_json"] = flaky
    wait("http://127.0.0.1:8000", timeout=5)
    assert len(calls) == 2
