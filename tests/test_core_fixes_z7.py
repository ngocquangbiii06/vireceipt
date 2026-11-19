"""Regression tests for the independent core review of 2026-11-19 (Z7-01)."""

import json
from copy import deepcopy
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path

import pytest

from vireceipt.eval.io import DataError, GoldRecord, Prediction, load_gold, load_predictions

FIXTURE = Path(__file__).parent / "fixtures" / "gold.jsonl"


def _gold_row(**changes):
    row = json.loads(FIXTURE.read_text(encoding="utf-8").splitlines()[0])
    row.update(changes)
    return row


def _bytes(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def test_missing_source_is_unspecified_and_never_test_eligible():
    from vireceipt.split import split_by_store

    row = _gold_row()
    del row["source"]
    (record,) = load_gold("labels.jsonl", content=_bytes(row))
    assert record.source == "unspecified"
    with pytest.raises(ValueError):
        split_by_store([record], test_n=1, val_frac=0, seed=13)


def _hash_of(tmp_path, **changes):
    from vireceipt.eval.lock import canonical_hash

    path = tmp_path / "labels.jsonl"
    path.write_bytes(_bytes(_gold_row(**changes)) + b"\n")
    return canonical_hash(path)[0]


def test_lock_hash_covers_source_and_image(tmp_path):
    base = _hash_of(tmp_path)
    assert _hash_of(tmp_path, source="mcocr") != base
    assert _hash_of(tmp_path, image="images/other.jpg") != base
    assert _hash_of(tmp_path) == base


def test_request_store_rejects_keys_that_collide_after_json(receipt):
    from vireceipt.database import DatabaseConfig
    from vireceipt.request_store import RequestStore

    prediction = Prediction("r0001", {"1": "text", 1: "number"}, decision="review")
    store = RequestStore(DatabaseConfig("localhost", "demo", "demo"))
    with pytest.raises(ValueError, match="Prediction must be strict"):
        store.save(prediction, "image/png", b"x")


def test_item_f1_is_zero_when_nothing_matches():
    from vireceipt.eval.metrics import score_receipt, summarize

    gold = load_gold("labels.jsonl", content=_bytes(_gold_row()))[0]
    wrong = deepcopy(gold.receipt)
    for item in wrong["items"]:
        item["name"] = "khác hẳn"
        item["amount"] += 1
    items = summarize([score_receipt(gold, Prediction(gold.id, wrong))]).items
    assert items["matched"] == 0 and items["gold"] == 2 and items["predicted"] == 2
    assert items["f1"] == 0.0


@pytest.mark.parametrize("field", ["latency_ms", "cost_usd"])
@pytest.mark.parametrize("bad", ["12 ms", True, -1, float("nan")])
def test_prediction_metrics_must_be_non_negative_finite_numbers(field, bad):
    row = {"id": "r0001", "receipt": _gold_row()["receipt"], field: bad}
    raw = json.dumps(row).encode("utf-8")
    with pytest.raises(DataError, match=rf"labels.jsonl:1: {field}"):
        load_predictions("labels.jsonl", content=raw)


def test_prediction_metrics_accept_numbers():
    row = {"id": "r0001", "receipt": _gold_row()["receipt"], "latency_ms": 12, "cost_usd": 0.5}
    (pred,) = load_predictions("p.jsonl", content=_bytes(row))
    assert pred.latency_ms == 12 and pred.cost_usd == 0.5


def test_line_amount_uses_exact_arithmetic(receipt):
    from vireceipt.verify import verify_receipt

    quantity, price = 0.49999999999999994, 100000000000000001
    with localcontext() as context:
        context.prec = 80
        exact = int((Decimal(str(quantity)) * price).quantize(Decimal(1), ROUND_HALF_UP))
    codes = {}
    for amount in (exact, exact + 1):
        line = {"name": "Kẹo", "quantity": quantity, "unit_price": price, "amount": amount}
        receipt["items"] = [line]
        receipt.update(subtotal=amount, total=amount, discount=None, vat=None)
        codes[amount] = [i.code for i in verify_receipt(receipt, today=date(2026, 11, 19)).issues]
    assert "line_amount" not in codes[exact]
    assert "line_amount" in codes[exact + 1]


def test_default_today_is_the_vietnam_date(receipt, monkeypatch):
    from vireceipt import checks

    monkeypatch.setattr(checks, "_utc_now", lambda: datetime(2026, 11, 18, 18, 30, tzinfo=UTC))
    receipt["issued_at"]["date"] = "2026-11-19"
    assert "date_future" not in [i.code for i in checks.check_receipt(receipt)]
    receipt["issued_at"]["date"] = "2026-11-20"
    assert "date_future" in [i.code for i in checks.check_receipt(receipt)]


def test_duplicate_quality_tags_are_rejected():
    row = _gold_row(quality=["blurry", "blurry"])
    with pytest.raises(DataError, match="labels.jsonl:1: duplicate quality tag"):
        load_gold("labels.jsonl", content=_bytes(row))


@pytest.mark.parametrize("key", ["id", "store_id"])
@pytest.mark.parametrize("bad", [[], 7, "", None])
def test_id_and_store_id_must_be_non_empty_strings(key, bad):
    with pytest.raises(DataError, match=f"labels.jsonl:1: {key}"):
        load_gold("labels.jsonl", content=_bytes(_gold_row(**{key: bad})))


def test_validation_fraction_is_not_inflated_by_float_error():
    from vireceipt.split import split_by_store

    receipt_ = _gold_row()["receipt"]
    records = [GoldRecord(f"r{i:04d}", f"shop-{i}", receipt_) for i in range(50)]
    groups = split_by_store(records, test_n=0, val_frac=0.14, seed=13)
    assert len(groups["val"]) == 7


@pytest.mark.parametrize("quality", [["blurry", "blurry"], [["good"]], [{"a": 1}]])
def test_correction_quality_must_be_distinct_hashable_known_tags(receipt, quality):
    from vireceipt.request_corrections import prepare_correction

    with pytest.raises(ValueError):
        prepare_correction(receipt, store_id="shop", source="own", quality=quality)


@pytest.mark.parametrize("quality", [["blurry", "blurry"], [["good"]], [{"a": 1}]])
def test_labeling_form_quality_must_be_distinct_hashable_known_tags(receipt, quality):
    from vireceipt.labeling.form import build_record

    form = dict(id="r0001", image="images/a.jpg", store_id="shop", quality=quality)
    with pytest.raises(ValueError):
        build_record(form)


def test_item_scoring_ignores_quantity_and_unit_price_as_documented(receipt):
    from vireceipt.eval.metrics import score_receipt

    gold = GoldRecord("r0001", "shop", receipt)
    wrong_qty = deepcopy(receipt)
    wrong_qty["items"][0]["quantity"] = 99
    wrong_qty["items"][0]["unit_price"] = 1
    result = score_receipt(gold, Prediction("r0001", wrong_qty))
    # Documented limit (README, Evaluation protocol): only name and amount decide a match.
    assert result.items_tp == result.items_gold == result.items_pred


@pytest.mark.parametrize(
    ("gold_name", "pred_name", "gold_amount", "pred_amount", "matched"),
    [
        ("Sữa tươi", "Sữa tươi", 100, 100, True),
        ("Sữa tươi", "sữa  tươi!", 100, 100, True),
        ("Sữa tươi", "Sữa tươi", 100, 101, False),
        ("Sữa tươi", "Sua tuoi", 100, 100, False),
        ("Sữa tươi", "Bánh mì", 100, 100, False),
        ("Sữa tươi", "Sữa tươi", None, 5, True),
    ],
)
def test_item_matching_boundaries(gold_name, pred_name, gold_amount, pred_amount, matched):
    from vireceipt.eval.metrics import match_items

    gold = [{"name": gold_name, "quantity": 1, "unit_price": None, "amount": gold_amount}]
    pred = [{"name": pred_name, "quantity": 1, "unit_price": None, "amount": pred_amount}]
    assert match_items(gold, pred) == (1 if matched else 0)


def test_matching_is_one_to_one():
    from vireceipt.eval.metrics import match_items

    item = {"name": "Kẹo", "quantity": 1, "unit_price": None, "amount": 5}
    assert match_items([item, item], [item]) == 1
    assert match_items([item], [item, item]) == 1
    assert match_items([item, item], [item, item]) == 2
