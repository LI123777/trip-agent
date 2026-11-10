"""M2 多候选实验臂：3 角色并行生成 + 确定性仲裁；对照臂 best-of-3。

- M2：三个角色（culture/value/relaxed）各自生成一份行程，确定性仲裁选最优；
- best-of-3：同一 prompt 采样 3 次 + 同一仲裁器（控制变量：采样温度）。
两者生成后都统一走规则修复兜底，再计算断言，保证与 G2 可比。
"""
from __future__ import annotations

import asyncio
import time

from app.checks.itinerary import run_all as run_checks
from app.orchestrator.planner import MAX_CANDIDATES, compose
from app.orchestrator.replanner import apply_rule_repair
from app.tools.poi_search import select_candidates
from app.utils.time_grid import haversine_km, travel_minutes

ROLES = {
    "culture": "【角色：文化历史控】优先博物馆、古迹、历史街区与文化类 POI；节奏中等，每天 2-3 个点。",
    "value": "【角色：性价比党】优先免费/低价 POI，少门票、顺路、避免绕路；每天 2-3 个点。",
    "relaxed": "【角色：轻松节奏】每天 2 个点，晚出发（10:00 后），避免连续户外，留足吃饭和休息时间。",
}
ROLE_VERSIONS = {
    "culture": "planner-role-culture-v1",
    "value": "planner-role-value-v1",
    "relaxed": "planner-role-relaxed-v1",
}
BON3_VERSION = "planner-bon3-v1"


def _empty_usage() -> dict:
    return {"prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "calls": 0, "cache_hits": 0}


def _accumulate(usage: dict, result: dict | None) -> None:
    if not result:
        return
    usage["prompt_tokens"] += int(result.get("prompt_tokens", 0) or 0)
    usage["completion_tokens"] += int(result.get("completion_tokens", 0) or 0)
    usage["latency_ms"] += int(result.get("latency_ms", 0) or 0)
    usage["calls"] += 1
    usage["cache_hits"] += int(bool(result.get("cache_hit")))


def _score(itinerary: dict, request: dict, pois: dict) -> tuple[int, float, float, float]:
    checks = run_checks(itinerary, request, pois)
    passed = sum(1 for item in checks if item["ok"])
    spots = [spot for day in itinerary.get("days") or [] for spot in day.get("spots") or []]
    interests = set(request.get("interests") or [])
    hits = sum(1 for spot in spots if interests & set(pois.get(spot.get("poi_id"), {}).get("tags") or []))
    rating = sum(float(pois.get(spot.get("poi_id"), {}).get("rating") or 0) for spot in spots)
    travel = 0.0
    for day in itinerary.get("days") or []:
        day_spots = day.get("spots") or []
        for first, second in zip(day_spots, day_spots[1:]):
            poi_a = pois.get(first.get("poi_id"))
            poi_b = pois.get(second.get("poi_id"))
            if poi_a and poi_b:
                travel += travel_minutes(haversine_km(poi_a["lat"], poi_a["lon"], poi_b["lat"], poi_b["lon"]))
    return passed, float(hits), rating, -travel


async def _draft(request: dict, candidates: list[dict], chat_fn, system_extra: str, prompt_version: str, role: str) -> dict:
    started = time.time()
    itinerary, error, usage = await compose(
        request,
        candidates,
        chat_fn=chat_fn,
        system_extra=system_extra,
        prompt_version=prompt_version,
    )
    return {
        "role": role,
        "itinerary": itinerary,
        "error": error,
        "usage": {**usage, "latency_ms": int((time.time() - started) * 1000)},
    }


async def draft_multi(request: dict, candidates: list[dict], chat_fn) -> list[dict]:
    tasks = [
        _draft(request, candidates, chat_fn, ROLES[role], ROLE_VERSIONS[role], role)
        for role in ROLES
    ]
    return list(await asyncio.gather(*tasks))


async def draft_best_of_3(request: dict, candidates: list[dict], chat_fn) -> list[dict]:
    tasks = [
        _draft(request, candidates, chat_fn, "", BON3_VERSION, f"sample_{index + 1}")
        for index in range(3)
    ]
    return list(await asyncio.gather(*tasks))


def _finalize(itinerary: dict, request: dict, pois: dict, candidates: list[dict]) -> tuple[dict, list[dict]]:
    checks = run_checks(itinerary, request, pois)
    hard = [item for item in checks if not item["ok"]]
    if hard:
        repaired, changed = apply_rule_repair(itinerary, hard, request, pois, candidates)
        if changed:
            repaired_checks = run_checks(repaired, request, pois)
            repaired_hard = [item for item in repaired_checks if not item["ok"]]
            if len(repaired_hard) < len(hard):
                itinerary, checks = repaired, repaired_checks
    return itinerary, checks


def arbitrate(drafts: list[dict], request: dict, pois: dict) -> dict | None:
    """确定性仲裁：断言通过数 > 兴趣命中 > 评分和 > 交通更短。"""
    scored = []
    for index, draft in enumerate(drafts):
        itinerary = draft.get("itinerary")
        if not itinerary:
            continue
        scored.append((_score(itinerary, request, pois), index, draft))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    best_score, best_index, best_draft = scored[0]
    return {
        "best": best_draft,
        "index": best_index,
        "score": list(best_score),
        "ranking": [
            {"role": draft.get("role"), "score": list(score), "index": index}
            for score, index, draft in scored
        ],
        "tie": len(scored) > 1 and scored[0][0] == scored[1][0],
    }


async def _run_arm(
    request: dict,
    pois: dict,
    chat_fn,
    *,
    draft_fn,
    arm: str,
) -> dict:
    poi_map = {poi["id"]: poi for poi in pois}
    candidates = select_candidates(pois, request, limit=MAX_CANDIDATES)
    started = time.time()
    drafts = await draft_fn(request, candidates, chat_fn)
    usage = _empty_usage()
    for draft in drafts:
        _accumulate(usage, draft.get("usage"))
    arbitration = arbitrate(drafts, request, poi_map)
    itinerary = None
    checks: list[dict] = []
    if arbitration is not None:
        itinerary, checks = _finalize(arbitration["best"]["itinerary"], request, poi_map, candidates)
    all_ok = bool(checks) and all(item["ok"] for item in checks)
    status = "success" if all_ok else ("silent_fail" if itinerary is None else "partial")
    return {
        "itinerary": itinerary,
        "checks": checks,
        "hard_violations": [item for item in checks if not item["ok"]],
        "soft_violations": [],
        "attempts": len(drafts),
        "usage": {**usage, "latency_ms": int((time.time() - started) * 1000)},
        "status": status,
        "arm": arm,
        "drafts": [
            {
                "role": draft.get("role"),
                "ok": draft.get("itinerary") is not None,
                "error": draft.get("error", ""),
            }
            for draft in drafts
        ],
        "arbitration": {
            "chosen": arbitration["best"].get("role") if arbitration else None,
            "ranking": arbitration["ranking"] if arbitration else [],
            "tie": arbitration.get("tie") if arbitration else None,
        },
        "candidates": len(candidates),
    }


async def run_multi_agent(request: dict, pois: dict, chat_fn) -> dict:
    """M2：3 角色并行草稿 + 仲裁。"""
    return await _run_arm(request, pois, chat_fn, draft_fn=draft_multi, arm="m2")


async def run_best_of_3(request: dict, pois: dict, chat_fn) -> dict:
    """对照臂：同一 prompt 采样 3 次 + 同一仲裁器。"""
    return await _run_arm(request, pois, chat_fn, draft_fn=draft_best_of_3, arm="bon3")


def build_multi_agent_graph():
    """说明：本实现用 asyncio 并行替代 LangGraph StateGraph（依赖更少、评测等价）。"""
    return {"roles": tuple(ROLES), "mode": "asyncio-fanout"}
