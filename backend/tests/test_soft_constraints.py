"""软约束半结构化断言单元测试。"""
from __future__ import annotations

from app.checks.soft_constraints import evaluate_soft_constraints

POIS = {
    "p_museum": {"id": "p_museum", "name": "国家博物馆", "category": "museum", "ticket_cny": 0, "tags": ["历史", "室内"]},
    "p_park": {"id": "p_park", "name": "北海公园", "category": "park", "ticket_cny": 10, "tags": ["自然"]},
    "p_mount": {"id": "p_mount", "name": "八达岭长城", "category": "attraction", "ticket_cny": 40, "tags": ["历史", "爬山"]},
    "p_food": {"id": "p_food", "name": "老北京烤鸭", "category": "food", "ticket_cny": 0, "tags": ["美食"]},
}


def test_late_start_passes_and_fails() -> None:
    req = {"city": "北京", "days": 1, "budget_cny": 500, "constraints": [{"text": "不早起", "kind": "soft"}]}
    late_it = {"city": "北京", "days": [{"day": 1, "spots": [{"poi_id": "p_museum", "name": "国家博物馆", "start": "10:00", "end": "12:00"}]}]}
    early_it = {"city": "北京", "days": [{"day": 1, "spots": [{"poi_id": "p_museum", "name": "国家博物馆", "start": "09:00", "end": "11:00"}]}]}

    ok_res = evaluate_soft_constraints(late_it, req, POIS)
    bad_res = evaluate_soft_constraints(early_it, req, POIS)
    assert ok_res["applicable"] == 1 and ok_res["rate"] == 1.0
    assert bad_res["applicable"] == 1 and bad_res["rate"] == 0.0


def test_rainy_and_no_climbing_and_elderly_and_budget_priority() -> None:
    req = {
        "city": "北京",
        "days": 1,
        "budget_cny": 500,
        "hotel_level": "经济型",
        "travelers": 1,
        "group": "带老人",
        "constraints": [
            {"text": "雨天备选", "kind": "soft"},
            {"text": "不爬山", "kind": "soft"},
            {"text": "预算优先", "kind": "soft"},
            {"text": "每天最多3个景点", "kind": "hard"},
        ],
    }
    good_it = {
        "city": "北京",
        "days": [
            {
                "day": 1,
                "spots": [
                    {"poi_id": "p_museum", "name": "国家博物馆", "start": "09:30", "end": "11:30"},
                    {"poi_id": "p_food", "name": "老北京烤鸭", "start": "12:00", "end": "13:00"},
                ],
            }
        ],
    }
    res_good = evaluate_soft_constraints(good_it, req, POIS)
    assert res_good["applicable"] == 5
    assert res_good["rate"] == 1.0, res_good

    bad_it = {
        "city": "北京",
        "days": [
            {
                "day": 1,
                "spots": [
                    {"poi_id": "p_mount", "name": "八达岭长城", "start": "09:00", "end": "12:00"},
                    {"poi_id": "p_park", "name": "北海公园", "start": "13:00", "end": "14:30"},
                    {"poi_id": "p_park", "name": "北海公园", "start": "15:00", "end": "16:00"},
                    {"poi_id": "p_park", "name": "北海公园", "start": "16:30", "end": "17:30"},
                ],
            }
        ],
    }
    res_bad = evaluate_soft_constraints(bad_it, req, POIS)
    by_rule = {item["rule"]: item["ok"] for item in res_bad["checks"]}
    assert by_rule["gentle_pacing"] is False
    assert by_rule["rainy_indoor_ratio"] is False
    assert by_rule["no_climbing"] is False
    assert by_rule["max_3_spots_per_day"] is False
