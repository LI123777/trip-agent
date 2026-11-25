"""Replanner：规则修复（确定性）+ 把硬/软 violation 转成可执行的修复提示。"""
from __future__ import annotations

import copy

from app.checks.itinerary import run_all as run_hard_checks
from app.orchestrator.planner import compose

FIX_HINTS = {
    "poi_exists": "poi_id 必须来自候选 POI 列表；把不存在的点替换成候选里的点",
    "city_consistency": "只能使用请求城市的 POI",
    "day_count_ok": "days 数量必须等于请求天数",
    "no_duplicate": "同一个景点不能重复出现",
    "budget_ok": "总费用（门票+酒店+餐饮+交通）超预算：换免费或更便宜的候选点，或减少收费景点",
    "budget_exceeded": "总费用（门票+酒店+餐饮+交通）超预算：换免费或更便宜的候选点，或减少收费景点",
    "interest_match": "优先选择与请求兴趣标签匹配的候选点",
    "time_feasible": "当天时间不够：减少景点、换更近的点，或调整时间段",
    "invalid_time_slot": "景点 start/end 必须是合法 HH:MM 且 start 早于 end",
    "time_overlap": "同日景点时间重叠：确保后一个景点的 start 不早于前一个景点的 end",
    "insufficient_travel_time": "同日相邻景点间交通时间不足：留足通勤时间或换更近的点位",
    "outside_open_hours": "景点安排超出营业时间：调整 start/end 至景点 open-close 范围内",
    "schema_valid": "输出必须符合 schema：city + days + spots + poi_id/name/start/end",
    "invalid_json": "输出必须是合法 JSON，不能有解释文字",
    "pacing": "节奏太赶：每天减少 1 个景点",
    "elderly": "带老人/小孩：减少步行、增加休息，避免连续多个户外点",
    "early_start": "不早起：把出发时间改到 09:30 以后",
    "meal": "补充用餐时间或安排餐饮点",
    "weather": "雨天备选：减少户外点或准备室内替代",
    "interest": "兴趣匹配不足：优先选带请求兴趣标签的点",
}


def build_feedback(hard_violations: list[dict], soft_violations: list[dict] | None = None) -> list[str]:
    feedback: list[str] = []
    for violation in hard_violations or []:
        error_type = violation.get("error_type") or violation.get("check") or "unknown"
        hint = FIX_HINTS.get(error_type, "请修复该问题")
        detail = violation.get("detail") or ""
        feedback.append(f"[{error_type}] {hint}" + (f"（detail: {detail}）" if detail else ""))
    for violation in soft_violations or []:
        violation_type = violation.get("type") or "soft"
        hint = FIX_HINTS.get(violation_type, "请修复该软约束问题")
        evidence = violation.get("evidence") or ""
        suggestion = violation.get("suggestion") or ""
        text = f"[{violation_type}] {hint}"
        if evidence:
            text += f"（evidence: {evidence}）"
        if suggestion:
            text += f"（建议: {suggestion}）"
        feedback.append(text)
    return feedback


def signature(hard_violations: list[dict], soft_violations: list[dict] | None = None) -> tuple[str, ...]:
    hard_types = sorted({(v.get("error_type") or v.get("check") or "unknown") for v in hard_violations or []})
    soft_types = sorted({(v.get("type") or "soft") for v in soft_violations or []})
    return tuple(hard_types + [f"soft:{item}" for item in soft_types])


async def repair(
    request: dict,
    candidates: list[dict],
    hard_violations: list[dict],
    soft_violations: list[dict] | None,
    *,
    chat_fn,
) -> tuple[dict | None, str, dict]:
    feedback = build_feedback(hard_violations, soft_violations)
    return await compose(request, candidates, chat_fn=chat_fn, feedback=feedback)


def _total_ticket(itinerary: dict, poi_map: dict) -> float:
    return sum(
        float(poi_map.get(spot.get("poi_id"), {}).get("ticket_cny", 0))
        for day in itinerary.get("days") or []
        for spot in day.get("spots") or []
    )


def _failure_count(checks: list[dict]) -> int:
    return sum(1 for item in checks if not item["ok"])


def apply_rule_repair(
    itinerary: dict,
    hard_violations: list[dict],
    request: dict,
    poi_map: dict,
    candidates: list[dict],
) -> tuple[dict, bool]:
    """确定性局部修复：去重/去未知点/修正天数/超预算删点/兴趣替换/超时删点。

    返回 (修复后行程, 是否有改动)。不调用 LLM。
    """
    working = copy.deepcopy(itinerary or {})
    days = working.get("days")
    if not isinstance(days, list):
        days = []
        working["days"] = days
    changed = False
    city = request.get("city")
    interests = set(request.get("interests") or [])

    # 1) 天数对齐
    required_days = request.get("days")
    if isinstance(required_days, int):
        if len(days) > required_days:
            del days[required_days:]
            changed = True
        while len(days) < required_days:
            days.append({"day": len(days) + 1, "spots": []})
            changed = True

    # 2) 去未知点 / 去跨城点 / 去重
    seen: set[str] = set()
    for day in days:
        spots = day.get("spots") or []
        cleaned: list[dict] = []
        for spot in spots:
            poi_id = spot.get("poi_id")
            poi = poi_map.get(poi_id)
            if not poi or (city and poi.get("city") != city) or poi_id in seen:
                changed = True
                continue
            seen.add(poi_id)
            cleaned.append(spot)
        if cleaned != spots:
            changed = True
        day["spots"] = cleaned

    # 3) 超预算（全费用口径）：固定费用未超预算时，仅从最贵的收费点开始删
    budget = request.get("budget_cny")
    if budget is not None:
        from app.utils.cost_model import fixed_cost

        allowed_tickets = int(budget) - fixed_cost(request)
        while allowed_tickets >= 0 and _total_ticket(working, poi_map) > allowed_tickets:
            paid_spots = [
                spot
                for day in days
                for spot in day.get("spots") or []
                if float(poi_map.get(spot["poi_id"], {}).get("ticket_cny", 0)) > 0
            ]
            if not paid_spots:
                break
            expensive = max(paid_spots, key=lambda spot: float(poi_map.get(spot["poi_id"], {}).get("ticket_cny", 0)))
            for day in days:
                if expensive in (day.get("spots") or []):
                    day["spots"].remove(expensive)
                    changed = True
                    break

    # 4) 兴趣不匹配：用未使用的候选替换
    if interests:
        used = {spot["poi_id"] for day in days for spot in day.get("spots") or []}
        unused = [poi for poi in candidates if poi["id"] not in used]
        for day in days:
            for index, spot in enumerate(day.get("spots") or []):
                poi = poi_map.get(spot.get("poi_id")) or {}
                if interests & set(poi.get("tags") or []):
                    continue
                replacement = next((poi for poi in unused if interests & set(poi.get("tags") or [])), None)
                if replacement is None:
                    continue
                day["spots"][index] = {"poi_id": replacement["id"], "name": replacement["name"]}
                unused.remove(replacement)
                used.add(replacement["id"])
                changed = True

        # 4b) 替换完仍不足 60%：删掉非匹配点（至少保证每天 1 个点在删点前不触发）
        def _ratio() -> float:
            all_spots = [spot for day in days for spot in day.get("spots") or []]
            if not all_spots:
                return 1.0
            hit = sum(1 for spot in all_spots if interests & set(poi_map.get(spot["poi_id"], {}).get("tags") or []))
            return hit / len(all_spots)

        for _ in range(12):
            if _ratio() >= 0.6:
                break
            total = sum(len(day.get("spots") or []) for day in days)
            if total <= len(days):
                break
            candidates_to_drop = [
                (day, index)
                for day in days
                for index, spot in enumerate(day.get("spots") or [])
                if not (interests & set(poi_map.get(spot["poi_id"], {}).get("tags") or []))
            ]
            if not candidates_to_drop:
                break
            day, index = candidates_to_drop[-1]
            day["spots"].pop(index)
            changed = True

    # 5) 时间不够：反复删当天最后一个点
    for _ in range(8):
        checks = run_hard_checks(working, request, poi_map)
        failing = {item.get("error_type") for item in checks if not item["ok"]}
        if not (
            {
                "time_overrun",
                "day_too_long",
                "time_feasible",
                "invalid_time_slot",
                "time_overlap",
                "insufficient_travel_time",
                "outside_open_hours",
            }
            & failing
        ):
            break
        busiest = max(days, key=lambda day: len(day.get("spots") or []), default=None)
        if not busiest or not busiest.get("spots"):
            break
        busiest["spots"].pop()
        changed = True

    return working, changed
