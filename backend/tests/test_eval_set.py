"""评测集与契约集的数据完整性测试。"""
from __future__ import annotations

import json
from pathlib import Path

REQUESTS_DIR = Path(__file__).resolve().parents[1] / "data" / "requests"
EVAL_PATH = REQUESTS_DIR / "eval_set.jsonl"
CONTRACTS_PATH = REQUESTS_DIR / "contracts.jsonl"


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_eval_set_has_60_with_40_20_split() -> None:
    items = _read_jsonl(EVAL_PATH)
    assert len(items) == 60
    assert sum(1 for item in items if item["split"] == "dev") == 40
    assert sum(1 for item in items if item["split"] == "test") == 20
    assert len({item["id"] for item in items}) == 60


def test_eval_set_is_stratified() -> None:
    items = _read_jsonl(EVAL_PATH)
    by_city: dict[str, int] = {}
    by_days: dict[int, int] = {}
    for item in items:
        by_city[item["request"]["city"]] = by_city.get(item["request"]["city"], 0) + 1
        by_days[item["request"]["days"]] = by_days.get(item["request"]["days"], 0) + 1
    assert by_city == {"北京": 30, "成都": 30}
    assert by_days == {2: 20, 3: 20, 4: 20}


def test_contracts_cover_four_kinds() -> None:
    contracts = _read_jsonl(CONTRACTS_PATH)
    assert len(contracts) == 12
    kinds = [item["kind"] for item in contracts]
    assert kinds.count("infeasible") == 4
    assert kinds.count("conflict") == 4
    assert kinds.count("missing_param") == 2
    assert kinds.count("out_of_scope") == 2


def test_rag_eval_set_integrity() -> None:
    rag_path = REQUESTS_DIR / "rag_eval_set.jsonl"
    items = _read_jsonl(rag_path)
    assert len(items) == 36
    assert len({item["id"] for item in items}) == 36
    categories = {item["category"] for item in items}
    assert {"booking", "route", "food_pitfall", "local_poi", "general_fallback", "cross_city"} <= categories


def test_fullcost_eval_set_stratified_and_has_hotel_levels() -> None:
    fullcost_path = REQUESTS_DIR / "eval_set_fullcost.jsonl"
    items = _read_jsonl(fullcost_path)
    assert len(items) == 60
    assert sum(1 for item in items if item["split"] == "dev") == 40
    assert sum(1 for item in items if item["split"] == "test") == 20
    levels = {item["request"].get("hotel_level") for item in items}
    assert levels == {"经济型", "舒适型", "豪华型"}
