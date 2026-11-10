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
