"""V1 截图评测指标单元测试（不联网）。"""
from __future__ import annotations

from app.intake.vision_eval import (
    canonical_request,
    canonical_set,
    evidence_grounded,
    field_accuracy,
    hallucination_rate,
    normalize_value,
    set_f1,
)


def test_normalize_value() -> None:
    assert normalize_value("budget_cny", "2500 元") == 2500
    assert normalize_value("days", "3天") == 3
    assert normalize_value("dates", "2026-11-15") == "2026-11-15"
    assert normalize_value("city", "Beijing") == "北京"


def test_canonical_sets() -> None:
    assert canonical_set("interests", ["历史建筑和美术馆", "自然风景"]) == {"历史", "艺术", "自然"}
    assert canonical_set("constraints", ["如果下雨要有室内备选方案", "不要早起"]) == {"雨天备选", "不早起"}


def test_set_f1() -> None:
    precision, recall, f1 = set_f1({"历史", "美食"}, {"历史"})
    assert round(precision, 2) == 1.0
    assert round(recall, 2) == 0.5
    assert round(f1, 2) == 0.67


def test_field_accuracy_with_canonicalization() -> None:
    expected = {"city": "北京", "days": 3, "budget_cny": 2500, "dates": "2026-11-15",
                "interests": ["历史", "美食"], "constraints": ["不早起"]}
    predicted = {"city": "Beijing", "days": 3, "budget_cny": 2500, "dates": "2026-11-15",
                 "interests": ["历史建筑", "food"], "constraints": ["no early start"]}
    scores = field_accuracy(expected, predicted)
    assert scores["city"] == 1.0
    assert scores["interests"] == 1.0
    assert scores["constraints"] == 1.0


def test_evidence_grounded() -> None:
    source = "我想去北京玩三天，预算 2500 元"
    assert evidence_grounded("北京", source) is True
    assert evidence_grounded("预算 2500 元", source) is True
    assert evidence_grounded("去上海", source) is False


def test_hallucination_rate() -> None:
    label = {"absent_fields": ["budget_cny"], "source_text": "去北京玩三天"}
    assert hallucination_rate(label, {"budget_cny": {"value": None}}) == 0.0
    assert hallucination_rate(label, {"budget_cny": {"value": "3000"}}) == 1.0


def test_canonical_request() -> None:
    request = canonical_request({"city": "Beijing", "days": "3", "budget_cny": "2500",
                                 "interests": ["history", "food"], "constraints": ["no early start"]})
    assert request is not None
    assert request["city"] == "北京"
    assert request["days"] == 3
    assert set(request["interests"]) == {"历史", "美食"}
    assert request["constraints"][0]["text"] == "不早起"
    assert canonical_request({"city": None, "days": 2}) is None
