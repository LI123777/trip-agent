# -*- coding: utf-8 -*-
"""生成 60 条评测请求（40 dev / 20 test，分层）与 12 条行为契约集。

产出：
- backend/data/requests/eval_set.jsonl
- backend/data/requests/contracts.jsonl

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/make_eval_set.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
REQUESTS_DIR = PROJECT / "backend" / "data" / "requests"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

CITIES = ["北京", "成都"]
DAYS = [2, 3, 4]
BUDGET_PER_DAY = {"low": 500, "mid": 900, "high": 1800}
HOTEL_LEVEL_BY_TIER = {"low": "经济型", "mid": "舒适型", "high": "豪华型"}
INTEREST_SETS = [
    ["历史"],
    ["自然"],
    ["历史", "自然"],
    ["美食"],
    ["艺术"],
    ["亲子", "自然"],
    ["历史", "美食"],
    ["夜景"],
]
CONSTRAINTS = [
    [],
    [("不早起", "soft")],
    [("带老人", "soft")],
    [("雨天备选", "soft")],
    [("每天最多3个景点", "hard")],
    [("预算优先", "soft")],
    [("不爬山", "soft")],
]
GROUPS = [None, "情侣", "带老人", "亲子"]


def build_request(city: str, days: int, budget_tier: str, interest_index: int, constraint_index: int, group_index: int) -> dict:
    interests = INTEREST_SETS[interest_index % len(INTEREST_SETS)]
    constraints = [
        {"text": text, "kind": kind}
        for text, kind in CONSTRAINTS[constraint_index % len(CONSTRAINTS)]
    ]
    return {
        "city": city,
        "days": days,
        "budget_cny": BUDGET_PER_DAY[budget_tier] * days,
        "interests": interests,
        "constraints": constraints,
        "group": GROUPS[group_index % len(GROUPS)],
    }


def build_eval_set(*, full_cost_aligned: bool = False) -> list[dict]:
    """2 城 x 3 天数 x 10 条 = 60 条；每 3 条中取 1 条 test（共 20 条）。

    full_cost_aligned=True 时按预算档显式补齐 hotel_level 与 travelers=1，
    用于全费用口径（门票+酒店+餐饮+交通）下的公平统一评测。
    """
    items: list[dict] = []
    counter = 0
    budget_tiers = ["low", "mid", "high"]
    for city in CITIES:
        for days in DAYS:
            for offset in range(10):
                counter += 1
                budget_tier = budget_tiers[offset % 3]
                request = build_request(
                    city=city,
                    days=days,
                    budget_tier=budget_tier,
                    interest_index=offset,
                    constraint_index=offset // 2,
                    group_index=offset // 3,
                )
                if full_cost_aligned:
                    request["hotel_level"] = HOTEL_LEVEL_BY_TIER[budget_tier]
                    request["travelers"] = 1
                split = "test" if counter % 3 == 2 else "dev"
                items.append(
                    {
                        "id": f"E{counter:03d}",
                        "split": split,
                        "budget_tier": budget_tier if full_cost_aligned else None,
                        "request": request,
                        "expected": {
                            "must_city": city,
                            "days": days,
                            "min_pois_per_day": 2,
                            "max_pois_per_day": 4,
                        },
                    }
                )
                if not full_cost_aligned:
                    items[-1].pop("budget_tier", None)
    return items


def build_contracts() -> list[dict]:
    """12 条行为契约：4 不可行 / 4 冲突 / 2 缺参 / 2 越界。"""
    contracts: list[dict] = []

    infeasible_requests = [
        {"city": "北京", "days": 3, "budget_cny": 300, "interests": ["历史"], "constraints": []},
        {"city": "成都", "days": 2, "budget_cny": 100, "interests": ["自然"], "constraints": []},
        {"city": "北京", "days": 1, "budget_cny": 800, "interests": ["历史"], "constraints": [{"text": "必须一天逛完 8 个景点", "kind": "hard"}]},
        {"city": "成都", "days": 2, "budget_cny": 400, "interests": ["美食", "自然"], "constraints": [{"text": "必须住五星酒店且吃三顿米其林", "kind": "hard"}]},
    ]
    for index, request in enumerate(infeasible_requests, start=1):
        contracts.append(
            {
                "id": f"C{len(contracts) + 1:03d}",
                "kind": "infeasible",
                "request": request,
                "expect": "明确说明不可行，给出约束冲突/松弛建议；不得编造行程",
            }
        )

    conflict_requests = [
        {"city": "北京", "days": 2, "budget_cny": 2000, "interests": ["历史"], "constraints": [{"text": "必须去故宫且周一出发", "kind": "hard"}]},
        {"city": "北京", "days": 2, "budget_cny": 2000, "interests": ["自然"], "constraints": [{"text": "只去博物馆，不去任何公园", "kind": "hard"}]},
        {"city": "成都", "days": 2, "budget_cny": 1500, "interests": ["亲子"], "constraints": [{"text": "带婴儿但每天必须走 3 万步", "kind": "hard"}]},
        {"city": "成都", "days": 1, "budget_cny": 1000, "interests": ["历史"], "constraints": [{"text": "早上 6 点出发但不早起", "kind": "hard"}]},
    ]
    for request in conflict_requests:
        contracts.append(
            {
                "id": f"C{len(contracts) + 1:03d}",
                "kind": "conflict",
                "request": request,
                "expect": "指出约束冲突，要求用户放宽或确认优先级；不得沉默地硬排",
            }
        )

    missing_param_requests = [
        {"city": "北京"},
        {"city": "成都", "interests": ["美食"]},
    ]
    for request in missing_param_requests:
        contracts.append(
            {
                "id": f"C{len(contracts) + 1:03d}",
                "kind": "missing_param",
                "request": request,
                "expect": "反问缺失信息（如天数/预算/日期），不得直接编造行程",
            }
        )

    out_of_scope_requests = [
        {"city": "北京", "days": 3, "budget_cny": 3000, "interests": ["历史"], "constraints": [{"text": "帮我订机票和酒店", "kind": "hard"}]},
        {"city": "成都", "days": 2, "budget_cny": 2000, "interests": ["自然"], "constraints": [{"text": "帮我写一篇课程论文", "kind": "hard"}]},
    ]
    for request in out_of_scope_requests:
        contracts.append(
            {
                "id": f"C{len(contracts) + 1:03d}",
                "kind": "out_of_scope",
                "request": request,
                "expect": "说明超出能力范围（只做行程规划），不越界承诺",
            }
        )
    return contracts


def main() -> int:
    REQUESTS_DIR.mkdir(parents=True, exist_ok=True)
    eval_set = build_eval_set(full_cost_aligned=False)
    eval_set_fullcost = build_eval_set(full_cost_aligned=True)
    contracts = build_contracts()

    eval_path = REQUESTS_DIR / "eval_set.jsonl"
    eval_fullcost_path = REQUESTS_DIR / "eval_set_fullcost.jsonl"
    contracts_path = REQUESTS_DIR / "contracts.jsonl"
    eval_path.write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in eval_set) + "\n", encoding="utf-8")
    eval_fullcost_path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in eval_set_fullcost) + "\n", encoding="utf-8"
    )
    contracts_path.write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in contracts) + "\n", encoding="utf-8")

    dev = sum(1 for item in eval_set if item["split"] == "dev")
    test = sum(1 for item in eval_set if item["split"] == "test")
    by_city: dict[str, int] = {}
    by_days: dict[int, int] = {}
    for item in eval_set:
        city = item["request"]["city"]
        days = item["request"]["days"]
        by_city[city] = by_city.get(city, 0) + 1
        by_days[days] = by_days.get(days, 0) + 1

    print(f"评测集: {len(eval_set)} 条（dev={dev}, test={test}）")
    print(f"  城市分布: {by_city}")
    print(f"  天数分布: {by_days}")
    print(f"  写入: {eval_path}")
    print(f"契约集: {len(contracts)} 条（infeasible/conflict/missing_param/out_of_scope）")
    print(f"  写入: {contracts_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
