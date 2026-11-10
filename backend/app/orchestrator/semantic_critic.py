"""M1 语义 Critic Agent：软约束（带老人/不早起/节奏/雨天）用 LLM 判断。"""
from __future__ import annotations

import json

from app.llm.client import load_prompt
from app.utils.json_parse import parse_json_loose

PROMPT_VERSION = "semantic-critic-v1"
MAX_HIGH = 3


def has_soft_constraints(request: dict) -> bool:
    if request.get("group"):
        return True
    return any((constraint.get("kind") == "soft") for constraint in request.get("constraints") or [])


def build_messages(itinerary: dict, request: dict) -> tuple[str, str]:
    system = load_prompt("semantic_critic")
    payload = {"itinerary": itinerary, "request": request}
    return system, json.dumps(payload, ensure_ascii=False)


def parse_violations(content: str) -> list[dict]:
    payload = parse_json_loose(content)
    items = payload.get("violations") if isinstance(payload, dict) else []
    cleaned: list[dict] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        evidence = str(item.get("evidence") or "").strip()
        if not evidence:  # 纪律：evidence 必须引用具体 day/spot/time
            continue
        severity = item.get("severity") if item.get("severity") in ("low", "high") else "high"
        cleaned.append(
            {
                "type": str(item.get("type") or "soft"),
                "severity": severity,
                "evidence": evidence,
                "suggestion": str(item.get("suggestion") or ""),
            }
        )
    high = [violation for violation in cleaned if violation["severity"] == "high"][:MAX_HIGH]
    low = [violation for violation in cleaned if violation["severity"] != "high"][:3]
    return high + low


async def semantic_check(
    itinerary: dict,
    request: dict,
    *,
    chat_fn,
) -> tuple[list[dict], dict]:
    """返回 (soft violations, llm usage)。没有软约束时不调用 LLM。"""
    if not has_soft_constraints(request):
        return [], {"prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "cache_hit": False}
    system, user = build_messages(itinerary, request)
    result = await chat_fn(system, user, PROMPT_VERSION)
    try:
        violations = parse_violations(result["content"])
    except ValueError:
        violations = []
    return violations, result
