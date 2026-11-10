# -*- coding: utf-8 -*-
"""V1 截图评测指标：字段匹配、证据定位、幻觉、澄清正确性、端到端可行性。"""
from __future__ import annotations

import re

SYNONYMS = {
    "history": "历史", "historical": "历史", "culture": "历史", "cultural": "历史",
    "food": "美食", "cuisine": "美食", "night": "夜景", "nightview": "夜景", "night view": "夜景",
    "nature": "自然", "natural": "自然", "art": "艺术", "art gallery": "艺术", "museum": "博物馆",
    "noearlystart": "不早起", "no early start": "不早起", "no early": "不早起", "sleep in": "不早起",
    "elderly": "带老人", "with elderly": "带老人", "rain backup": "雨天备选", "rainy day": "雨天备选",
    "budget first": "预算优先", "budget priority": "预算优先", "no hiking": "不爬山",
}
CITY_ALIASES = {"beijing": "北京", "chengdu": "成都", "hangzhou": "杭州", "xian": "西安", "xi'an": "西安",
                "qingdao": "青岛", "xiamen": "厦门", "dali": "大理", "changsha": "长沙", "harbin": "哈尔滨"}

INTEREST_KEYWORDS = {
    "历史": ("历史", "古迹", "博物馆", "文化", "遗址", "古建"),
    "自然": ("自然", "风景", "山水", "公园", "海", "湖", "山"),
    "美食": ("美食", "小吃", "吃", "餐", "夜市"),
    "艺术": ("艺术", "美术", "展览", "画", "雕塑"),
    "夜景": ("夜景", "夜游", "灯光"),
    "亲子": ("亲子", "孩子", "儿童", "乐园"),
}
CONSTRAINT_KEYWORDS = {
    "不早起": ("早起", "自然醒", "晚起", "睡到"),
    "带老人": ("老人", "长辈", "父母", "爸妈"),
    "亲子": ("孩子", "儿童", "亲子"),
    "雨天备选": ("下雨", "雨天", "雨", "室内"),
    "预算优先": ("预算", "省钱", "便宜", "实惠"),
    "不爬山": ("爬山", "登山"),
    "每天最多3个景点": ("3个景点", "三个景点", "最多3", "最多三"),
}
SPLIT_PATTERN = re.compile(r"[、,，/和及;；]")


def normalize_text(value) -> str:
    text = str(value or "").strip().lower()
    text = SYNONYMS.get(text, text)
    text = re.sub(r"[\s\-_，。,.、;；:：!?！？()（）]", "", text)
    return text


def normalize_city(value) -> str:
    text = str(value or "").strip().lower()
    return CITY_ALIASES.get(text, text)


def canonicalize_interest(value: str) -> list[str]:
    text = normalize_text(value)
    parts = [part for part in SPLIT_PATTERN.split(text) if part.strip()] or [text]
    found: list[str] = []
    for part in parts:
        for canonical, keywords in INTEREST_KEYWORDS.items():
            if canonical in found:
                continue
            if any(keyword in part for keyword in keywords):
                found.append(canonical)
    return found


def canonicalize_constraint(value: str) -> list[str]:
    text = normalize_text(value)
    found: list[str] = []
    for canonical, keywords in CONSTRAINT_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            found.append(canonical)
    return found


def canonical_set(kind: str, values) -> set[str]:
    canonical_values: set[str] = set()
    for value in values or []:
        if kind == "interests":
            canonical_values.update(canonicalize_interest(value))
        else:
            canonical_values.update(canonicalize_constraint(value))
    return canonical_values


def normalize_value(field_name: str, value):
    if value is None:
        return None
    if field_name == "city":
        return normalize_city(value)
    if field_name in ("days", "budget_cny"):
        match = re.search(r"-?\d+(?:\.\d+)?", str(value))
        if not match:
            return None
        return int(float(match.group()))
    if field_name == "dates":
        match = re.search(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})", str(value))
        if match:
            return f"{int(match.group(1)):04d}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"
        return normalize_text(value) or None
    return normalize_text(value)


def set_f1(expected: set[str], predicted: set[str]) -> tuple[float, float, float]:
    if not expected and not predicted:
        return 1.0, 1.0, 1.0
    if not expected or not predicted:
        return 0.0, 0.0, 0.0
    hits = len(expected & predicted)
    precision = hits / len(predicted)
    recall = hits / len(expected)
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return precision, recall, f1


def field_accuracy(expected: dict, predicted: dict) -> dict:
    scores: dict[str, float | None] = {}
    for field in ("city", "days", "budget_cny", "dates"):
        expected_value = normalize_value(field, expected.get(field))
        predicted_value = normalize_value(field, (predicted or {}).get(field))
        scores[field] = 1.0 if expected_value == predicted_value else 0.0
    expected_interests = canonical_set("interests", expected.get("interests") or [])
    predicted_interests = canonical_set("interests", (predicted or {}).get("interests") or [])
    _, _, interest_f1 = set_f1(expected_interests, predicted_interests)
    expected_constraints = canonical_set("constraints", expected.get("constraints") or [])
    predicted_constraints = canonical_set("constraints", (predicted or {}).get("constraints") or [])
    _, _, constraint_f1 = set_f1(expected_constraints, predicted_constraints)
    scores["interests"] = round(interest_f1, 4)
    scores["constraints"] = round(constraint_f1, 4)
    return scores


def evidence_grounded(evidence: str, source_text: str, min_overlap: float = 0.5) -> bool:
    normalized_evidence = normalize_text(evidence)
    normalized_source = normalize_text(source_text)
    if not normalized_evidence:
        return False
    if normalized_evidence in normalized_source:
        return True
    evidence_bigrams = {normalized_evidence[i : i + 2] for i in range(len(normalized_evidence) - 1)}
    if not evidence_bigrams:
        return normalized_evidence[0] in normalized_source
    source_bigrams = {normalized_source[i : i + 2] for i in range(len(normalized_source) - 1)}
    overlap = len(evidence_bigrams & source_bigrams) / len(evidence_bigrams)
    return overlap >= min_overlap


def canonical_request(predicted: dict) -> dict | None:
    """把截图抽取结果规范化为可执行的 TravelRequest（英文/长句 -> 标准词表）。"""
    predicted = predicted or {}
    city = normalize_city(predicted.get("city"))
    days = normalize_value("days", predicted.get("days"))
    if not city or not days:
        return None
    budget = normalize_value("budget_cny", predicted.get("budget_cny"))
    interests = sorted(canonical_set("interests", predicted.get("interests") or []))
    constraints = sorted(canonical_set("constraints", predicted.get("constraints") or []))
    return {
        "city": city,
        "days": int(days),
        "budget_cny": int(budget) if budget is not None else None,
        "interests": interests,
        "constraints": [{"text": text, "kind": "soft"} for text in constraints],
        "dates": predicted.get("dates"),
        "group": predicted.get("group"),
    }


def hallucination_rate(label: dict, extraction: dict) -> float | None:
    """检查 absent_fields 是否被编造，以及抽取值是否能在图中文本找到依据。"""
    absent = list(label.get("absent_fields") or [])
    if not absent:
        return 0.0
    normalized_source = normalize_text(label.get("source_text"))
    hallucinated = 0
    for field in absent:
        value = (extraction or {}).get(field) or {}
        if isinstance(value, dict):
            value = value.get("value")
        if value in (None, ""):
            continue
        if normalize_text(value) not in normalized_source:
            hallucinated += 1
    return hallucinated / len(absent)
