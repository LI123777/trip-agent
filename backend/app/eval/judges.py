"""LLM-judge：绝对评分（1-5）与可选配对比较。

硬断言全过之后用 judge 区分偏好/偏好质量；不单独作为主指标。
"""
from __future__ import annotations

import json

from app.llm.client import load_prompt
from app.utils.json_parse import parse_json_loose

PROMPT_VERSION = "judge-v1"
DIMENSIONS = ("interest_fit", "pacing", "realism", "clarity")


def compact_itinerary(itinerary: dict, pois: dict) -> dict:
    if not itinerary:
        return {}
    days = []
    for day in itinerary.get("days") or []:
        spots = []
        for spot in day.get("spots") or []:
            poi = pois.get(spot.get("poi_id")) or {}
            spots.append(
                {
                    "name": spot.get("name") or poi.get("name"),
                    "start": spot.get("start"),
                    "end": spot.get("end"),
                    "ticket_cny": poi.get("ticket_cny"),
                    "tags": (poi.get("tags") or [])[:4],
                }
            )
        days.append({"day": day.get("day"), "spots": spots})
    return {"city": itinerary.get("city"), "days": days}


def build_messages(request: dict, itinerary: dict, pois: dict) -> tuple[str, str]:
    system = load_prompt("judge")
    payload = {
        "request": request,
        "itinerary": compact_itinerary(itinerary, pois),
    }
    return system, json.dumps(payload, ensure_ascii=False)


def parse_judge(content: str) -> dict:
    payload = parse_json_loose(content)
    if not isinstance(payload, dict):
        raise ValueError("judge output is not an object")
    scores: dict[str, int] = {}
    raw_scores = payload.get("scores") or {}
    for dimension in DIMENSIONS:
        try:
            value = int(round(float(raw_scores.get(dimension, payload.get("overall", 3)))))
        except (TypeError, ValueError):
            value = 3
        scores[dimension] = max(1, min(5, value))
    try:
        overall = int(round(float(payload.get("overall", sum(scores.values()) / len(scores)))))
    except (TypeError, ValueError):
        overall = round(sum(scores.values()) / len(scores))
    evidence = [str(item) for item in (payload.get("evidence") or []) if str(item).strip()]
    return {
        "scores": scores,
        "overall": max(1, min(5, overall)),
        "reason": str(payload.get("reason") or ""),
        "evidence": evidence[:3],
    }


async def absolute_judge(request: dict, itinerary: dict, pois: dict, *, chat_fn) -> dict:
    system, user = build_messages(request, itinerary, pois)
    result = await chat_fn(system, user, PROMPT_VERSION)
    try:
        parsed = parse_judge(result["content"])
    except ValueError as exc:  # noqa: BLE001
        return {"scores": {}, "overall": 0, "reason": f"judge_parse_error: {exc}", "evidence": [],
                "raw": result["content"][:500], "tokens": {"prompt": result.get("prompt_tokens", 0),
                                                           "completion": result.get("completion_tokens", 0)}}
    return {**parsed, "raw": None,
            "tokens": {"prompt": result.get("prompt_tokens", 0),
                       "completion": result.get("completion_tokens", 0)}}


async def pairwise_judge(request: dict, itinerary_a: dict, itinerary_b: dict, pois: dict, *, chat_fn) -> dict:
    """配对比较：A/B 换序各判一次，取一致结果；不一致则报平局。"""
    system = (
        "你是行程评审。只输出 JSON：{\"winner\": \"A\"|\"B\"|\"tie\", \"reason\": \"...\"}。"
        "比较两份行程哪个更符合用户请求，优先看偏好匹配与可执行性，不要被长度影响。"
    )

    async def ask(first: dict, second: dict) -> str:
        user = json.dumps(
            {
                "request": request,
                "itinerary_A": compact_itinerary(first, pois),
                "itinerary_B": compact_itinerary(second, pois),
            },
            ensure_ascii=False,
        )
        result = await chat_fn(system, user, "judge-pairwise-v1")
        try:
            return str(parse_json_loose(result["content"]).get("winner", "tie")).lower()
        except ValueError:
            return "tie"

    forward = await ask(itinerary_a, itinerary_b)
    backward = await ask(itinerary_b, itinerary_a)
    mapped_backward = {"a": "b", "b": "a"}.get(backward, backward)
    if forward == mapped_backward and forward in ("a", "b"):
        winner = forward
        consistent = True
    else:
        winner = "tie"
        consistent = False
    return {"winner": winner, "consistent": consistent, "forward": forward, "backward": backward}
