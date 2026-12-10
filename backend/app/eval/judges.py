"""LLM-judge：绝对评分（1-5）与可选配对比较。

硬断言全过之后用 judge 区分偏好/偏好质量；不单独作为主指标。
"""
from __future__ import annotations

import json
import time

from openai import AsyncOpenAI

from app.config import settings
from app.eval.stats import cohen_kappa, spearman_rho
from app.llm.client import load_prompt
from app.utils.json_parse import parse_json_loose

PROMPT_VERSION = "judge-v2-rubric"
DIMENSIONS = ("interest_fit", "pacing", "realism", "clarity")


def build_judge_chat_fn(model: str | None = None, temperature: float = 0.0):
    """独立裁判客户端（优先读 JUDGE_* 环境变量，隔离生成模型与裁判模型降低 self-preference）。"""
    api_key = settings.judge_api_key
    if not api_key:
        raise RuntimeError("JUDGE_API_KEY / LLM_API_KEY 未配置")
    judge_model = model or settings.judge_model
    client = AsyncOpenAI(api_key=api_key, base_url=settings.judge_base_url)

    async def _chat(system: str, user: str, prompt_version: str) -> dict:
        started = time.time()
        payload = {
            "model": judge_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "response_format": {"type": "json_object"},
        }
        judge_base = (settings.judge_base_url or "").lower()
        if "dashscope" in judge_base or "aliyuncs.com" in judge_base:
            payload["extra_body"] = {"enable_thinking": False}
        elif "deepseek" in judge_base:
            payload["extra_body"] = {"thinking": {"type": "disabled"}}
        response = await client.chat.completions.create(**payload)
        usage = response.usage
        return {
            "content": response.choices[0].message.content or "",
            "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
            "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
            "latency_ms": int((time.time() - started) * 1000),
            "cache_hit": False,
            "judge_model": judge_model,
        }

    return _chat


def calibrate_against_human(
    judge_rows: list[dict],
    human_rows: list[dict],
    *,
    pairwise_rows: list[dict] | None = None,
) -> dict:
    """计算 LLM Judge 与人工标注之间的校准指标（Spearman / 加权 Kappa / 一致率 / MAE / 换序一致率）。"""
    judge_by_id = {str(row["id"]): int(row["overall"]) for row in judge_rows if row.get("overall") is not None}
    human_by_id = {str(row["id"]): int(row["overall"]) for row in human_rows if row.get("overall") is not None}
    common_ids = sorted(set(judge_by_id) & set(human_by_id))
    if not common_ids:
        return {
            "n": 0,
            "spearman_rho": 0.0,
            "cohen_kappa_weighted": 0.0,
            "cohen_kappa_exact": 0.0,
            "exact_agreement": 0.0,
            "within_one_agreement": 0.0,
            "mae": 0.0,
            "pairwise_consistency": None,
        }

    h_scores = [human_by_id[cid] for cid in common_ids]
    j_scores = [judge_by_id[cid] for cid in common_ids]
    n = len(common_ids)
    exact = sum(1 for h, j in zip(h_scores, j_scores) if h == j) / n
    within_one = sum(1 for h, j in zip(h_scores, j_scores) if abs(h - j) <= 1) / n
    mae = sum(abs(h - j) for h, j in zip(h_scores, j_scores)) / n

    pairwise_consistency = None
    if pairwise_rows:
        consistent = sum(1 for row in pairwise_rows if row.get("consistent"))
        pairwise_consistency = round(consistent / len(pairwise_rows), 4)

    return {
        "n": n,
        "spearman_rho": spearman_rho([float(x) for x in h_scores], [float(x) for x in j_scores]),
        "cohen_kappa_weighted": cohen_kappa(h_scores, j_scores, weighted=True, labels=[1, 2, 3, 4, 5]),
        "cohen_kappa_exact": cohen_kappa(h_scores, j_scores, weighted=False, labels=[1, 2, 3, 4, 5]),
        "exact_agreement": round(exact, 4),
        "within_one_agreement": round(within_one, 4),
        "mae": round(mae, 4),
        "pairwise_consistency": pairwise_consistency,
    }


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
