"""软约束半结构化断言：将高频体验型软约束转化为可复现、可量化的评测指标。"""
from __future__ import annotations

from app.utils.cost_model import estimate_cost
from app.utils.time_grid import to_min

INDOOR_CATEGORIES = {"museum", "art", "food"}
INDOOR_KEYWORDS = ("博物", "美术", "艺术馆", "纪念馆", "科技馆", "室内", "书店", "茶馆", "商场")
CLIMBING_KEYWORDS = ("爬山", "登山", "徒步", "长城", "青城山", "香山", "华山", "黄山", "慕田峪", "八达岭", "登山道")


def _constraint_texts(request: dict) -> list[str]:
    texts = [str(item.get("text") or "").strip() for item in (request.get("constraints") or []) if isinstance(item, dict)]
    return [text for text in texts if text]


def _is_indoor(spot: dict, poi: dict) -> bool:
    category = spot.get("category") or poi.get("category") or ""
    if category in INDOOR_CATEGORIES:
        return True
    name = str(spot.get("name") or poi.get("name") or "")
    tags = " ".join(str(t) for t in (poi.get("tags") or []))
    return any(word in name or word in tags for word in INDOOR_KEYWORDS)


def _is_climbing(spot: dict, poi: dict) -> bool:
    name = str(spot.get("name") or poi.get("name") or "")
    tags = " ".join(str(t) for t in (poi.get("tags") or []))
    return any(word in name or word in tags for word in CLIMBING_KEYWORDS)


def _safe_min(hhmm: object) -> int | None:
    if not isinstance(hhmm, str) or ":" not in hhmm:
        return None
    try:
        return to_min(hhmm.strip())
    except (TypeError, ValueError):
        return None


def evaluate_soft_constraints(itinerary: dict | None, request: dict, pois: dict) -> dict:
    """对行程执行软约束半结构化校验，返回 {applicable, satisfied, rate, checks}。"""
    if not isinstance(itinerary, dict) or not itinerary.get("days"):
        return {"applicable": 0, "satisfied": 0, "rate": None, "checks": []}

    texts = _constraint_texts(request)
    joined = " ".join(texts)
    group = str(request.get("group") or "")
    days = [day for day in (itinerary.get("days") or []) if isinstance(day, dict)]
    all_spots = [spot for day in days for spot in (day.get("spots") or []) if isinstance(spot, dict)]

    checks: list[dict] = []

    # 1) 不早起：每日首点 start >= 09:30
    if "不早起" in joined or "晚起" in joined or "睡懒觉" in joined:
        early_days = []
        missing_time = False
        for day in days:
            spots = day.get("spots") or []
            if not spots:
                continue
            first_start = _safe_min(spots[0].get("start"))
            if first_start is None:
                missing_time = True
            elif first_start < 9 * 60 + 30:
                early_days.append(f"第{day.get('day')}天 {spots[0].get('start')}")
        ok = (not early_days) and (not missing_time)
        detail = "每日均 09:30 及之后出发" if ok else (
            "缺少显式出发时间" if missing_time else f"出发偏早：{', '.join(early_days)}"
        )
        checks.append({"rule": "late_start", "ok": ok, "detail": detail})

    # 2) 带老人 / 亲子 / 轻松节奏：每天 <= 3 点且避免登山高强度点
    if any(word in joined for word in ("带老人", "老人", "亲子", "轻松")) or group in ("带老人", "亲子"):
        busy_days = [day.get("day") for day in days if len(day.get("spots") or []) > 3]
        climbing = [
            spot.get("name") or spot.get("poi_id")
            for spot in all_spots
            if _is_climbing(spot, pois.get(spot.get("poi_id")) or {})
        ]
        ok = (not busy_days) and (not climbing)
        parts = []
        if busy_days:
            parts.append(f"第{busy_days}天超过3个点")
        if climbing:
            parts.append(f"含高强度爬山点：{climbing[:2]}")
        checks.append({"rule": "gentle_pacing", "ok": ok, "detail": "节奏适中且无爬山点" if ok else "；".join(parts)})

    # 3) 雨天备选：室内点位占比 >= 40%
    if "雨天" in joined or "室内" in joined:
        indoor_count = sum(1 for spot in all_spots if _is_indoor(spot, pois.get(spot.get("poi_id")) or {}))
        ratio = (indoor_count / len(all_spots)) if all_spots else 0.0
        ok = ratio >= 0.4
        checks.append({"rule": "rainy_indoor_ratio", "ok": ok, "detail": f"室内点占比 {indoor_count}/{len(all_spots)} ({ratio:.0%})"})

    # 4) 每天最多 3 个景点
    if "最多3个" in joined or "最多 3 个" in joined:
        over = [day.get("day") for day in days if len(day.get("spots") or []) > 3]
        ok = not over
        checks.append({"rule": "max_3_spots_per_day", "ok": ok, "detail": "每日均 <=3 个点" if ok else f"超出天：{over}"})

    # 5) 不爬山
    if "不爬山" in joined or "不登山" in joined:
        climbing = [
            spot.get("name") or spot.get("poi_id")
            for spot in all_spots
            if _is_climbing(spot, pois.get(spot.get("poi_id")) or {})
        ]
        ok = not climbing
        checks.append({"rule": "no_climbing", "ok": ok, "detail": "未安排爬山类景点" if ok else f"含爬山点：{climbing[:3]}"})

    # 6) 预算优先：总费用 <= 85% 预算
    if ("预算优先" in joined or "省钱" in joined) and request.get("budget_cny"):
        budget = float(request["budget_cny"])
        total = float(estimate_cost(request, itinerary, pois)["total"])
        ok = total <= budget * 0.85
        checks.append({"rule": "budget_priority", "ok": ok, "detail": f"总费用 ¥{total:.0f} / 预算 ¥{budget:.0f} ({total / budget:.0%})"})

    applicable = len(checks)
    satisfied = sum(1 for item in checks if item["ok"])
    return {
        "applicable": applicable,
        "satisfied": satisfied,
        "rate": round(satisfied / applicable, 4) if applicable else None,
        "checks": checks,
    }
