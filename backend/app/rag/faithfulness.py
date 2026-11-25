"""RAG 忠实度与攻略对齐校验：检测行程/摘要是否采纳攻略避坑建议及是否存在硬冲突。"""
from __future__ import annotations

from datetime import datetime


def _is_monday(date_str: str | None) -> bool:
    if not date_str:
        return False
    try:
        dt = datetime.strptime(str(date_str).strip()[:10], "%Y-%m-%d")
        return dt.weekday() == 0
    except ValueError:
        return False


def evaluate_guide_grounding(
    itinerary: dict | None,
    guide_hits: list[dict],
    *,
    request: dict | None = None,
    pois: dict | None = None,
    summary_note: str = "",
) -> dict:
    """轻量确定性 RAG 忠实度与避坑一致性评估。

    返回 {grounding_score, matched_guides, total_guides, conflict_warnings, cited_spots}。
    """
    if not guide_hits:
        return {
            "grounding_score": 1.0,
            "matched_guides": 0,
            "total_guides": 0,
            "conflict_warnings": [],
            "cited_spots": [],
        }

    request = request or {}
    pois = pois or {}
    days = (itinerary or {}).get("days") or []
    spots = [spot for day in days for spot in (day.get("spots") or []) if isinstance(spot, dict)]
    spot_names = [str(spot.get("name") or "") for spot in spots]
    combined_output = " ".join(spot_names + [summary_note or ""])

    matched_guides = 0
    cited_spots: list[str] = []
    conflict_warnings: list[str] = []

    for hit in guide_hits:
        text = str(hit.get("text") or "")
        hit_city = (hit.get("metadata") or {}).get("city") or ""
        # 1) 景点实体命中检查
        hit_spots = [name for name in spot_names if len(name) >= 2 and name[:2] in text]
        if hit_spots:
            matched_guides += 1
            for name in hit_spots:
                if name not in cited_spots:
                    cited_spots.append(name)
        elif hit_city and (hit_city == request.get("city") or hit_city == "通用"):
            # 通用或同城攻略若与摘要建议关键词重合，计入参考命中
            if any(word in text and word in combined_output for word in ("预约", "错峰", "地铁", "室内", "雨天", "休息")):
                matched_guides += 1

        # 2) 典型避坑冲突检查：周一闭馆 vs 周一排博物馆
        if "周一" in text and "闭馆" in text and _is_monday(request.get("dates")) and days:
            day1_spots = days[0].get("spots") or []
            for spot in day1_spots:
                poi = pois.get(spot.get("poi_id")) or {}
                cat = spot.get("category") or poi.get("category")
                if cat == "museum" or "博物" in str(spot.get("name") or ""):
                    conflict_warnings.append(f"攻略提醒周一闭馆，但第1天（周一）安排了 {spot.get('name')}")

        # 3) 远郊单日排布冲突（如长城/都江堰攻略提醒单独一天，不宜塞满市区点）
        if "单独一天" in text or "别和市区" in text:
            for day in days:
                day_spots = day.get("spots") or []
                if len(day_spots) >= 4:
                    names = " ".join(str(s.get("name") or "") for s in day_spots)
                    if any(far in names for far in ("长城", "八达岭", "慕田峪", "都江堰", "青城山", "兵马俑", "乌镇")):
                        conflict_warnings.append(f"第{day.get('day')}天含远郊景点且安排 {len(day_spots)} 个点，与攻略建议冲突")

    coverage = matched_guides / len(guide_hits)
    penalty = min(0.6, 0.3 * len(conflict_warnings))
    grounding_score = round(max(0.0, min(1.0, 0.5 + 0.5 * coverage - penalty)), 4)
    return {
        "grounding_score": grounding_score,
        "matched_guides": matched_guides,
        "total_guides": len(guide_hits),
        "conflict_warnings": conflict_warnings,
        "cited_spots": cited_spots[:6],
    }
