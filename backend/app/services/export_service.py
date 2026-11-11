"""导出服务：Markdown（PDF 可选，Phase 1.5）。"""
from __future__ import annotations

import json

from app.db.session import SessionLocal
from app.models.db_models import Trip

CHECK_ORDER = (
    "schema_valid", "city_consistency", "poi_exists", "day_count_ok",
    "no_duplicate", "budget_ok", "interest_match", "time_feasible",
)


class ExportService:
    async def to_markdown(self, trip_id: int) -> str:
        with SessionLocal() as db:
            trip = db.get(Trip, trip_id)
            if trip is None:
                from app.core.errors import AppError

                raise AppError(404, "NOT_FOUND", f"trip {trip_id} not found")
            request = json.loads(trip.request_json or "{}")
            itinerary = json.loads(trip.itinerary_json or "{}")
            violations = json.loads(trip.violations_json or "[]")

        lines = [f"# {request.get('city', '')} {request.get('days', '')} 日行程", ""]
        interests = "、".join(request.get("interests") or []) or "无"
        lines.append(
            f"- 预算：{request.get('budget_cny', '未指定')} 元 ｜ 兴趣：{interests} ｜ "
            f"酒店：{request.get('hotel_level', '舒适型')} ｜ 同行：{request.get('group') or '无特殊'} ｜ "
            f"出发地：{request.get('origin_city') or '未填'}"
        )
        breakdown = itinerary.get("budget_breakdown") or {}
        if breakdown.get("hotel_name"):
            lines.append(
                f"- 酒店：{breakdown['hotel_name']}（{breakdown.get('hotel_level', '')}，"
                f"⭐{breakdown.get('hotel_rating') or '-'}）"
                + (f" ｜ {breakdown.get('hotel_address')}" if breakdown.get("hotel_address") else "")
            )
        if request.get("constraints"):
            lines.append("- 约束：" + "；".join(str(item.get("text", "")) for item in request["constraints"]))
        lines.append(f"- 生成状态：{trip.status} ｜ 耗时：{trip.duration_ms} ms ｜ 成本：¥{trip.cost_cny:.4f}")
        lines.append("")

        total_ticket = 0.0
        for day in itinerary.get("days") or []:
            lines.append(f"## 第 {day.get('day')} 天")
            lines.append("")
            for spot in day.get("spots") or []:
                lines.append(
                    f"- {spot.get('start', '')}–{spot.get('end', '')} **{spot.get('name', '')}**"
                    f"（门票 ¥{spot.get('ticket_cny', 0)}）"
                )
                total_ticket += float(spot.get("ticket_cny") or 0)
            lines.append("")
        lines.append(f"## 费用")
        lines.append("")
        breakdown = itinerary.get("budget_breakdown") or {}
        if breakdown:
            lines.append(f"- 门票合计：¥{breakdown.get('tickets', 0):.0f}")
            lines.append(
                f"- 酒店（{breakdown.get('hotel_name') or breakdown.get('hotel_level', '')}，"
                f"{breakdown.get('hotel_nights', 0)} 晚 × {breakdown.get('hotel_rooms', 1)} 间）："
                f"¥{breakdown.get('hotel', 0):.0f}"
            )
            lines.append(f"- 餐饮：¥{breakdown.get('meals', 0):.0f}")
            lines.append(f"- 市内交通：¥{breakdown.get('local_transport', 0):.0f}")
            lines.append(
                f"- 城际路费（{breakdown.get('intercity_mode', '未计算')}）：¥{breakdown.get('intercity_transport', 0):.0f}"
                f" {breakdown.get('intercity_note', '')}"
            )
            lines.append(f"- **合计：¥{breakdown.get('total', 0):.0f}** ｜ 预算：{request.get('budget_cny', '未指定')} 元"
                         f"（{'在预算内' if breakdown.get('within_budget') else '超预算'}）")
        else:
            lines.append(f"- 门票合计：¥{total_ticket:.0f} ｜ 预算：{request.get('budget_cny', '未指定')} 元")
        lines.append("")

        lines.append("## 校验")
        lines.append("")
        if violations:
            for item in violations:
                lines.append(f"- FAIL `{item.get('type')}`：{item.get('detail', '')}")
        else:
            lines.append("- 8 类硬断言全部通过")
        lines.append("")
        lines.append("> 由 trip-agent 生成（LLM 负责偏好/文案，CP-SAT 负责可行性）。")
        return "\n".join(lines)


def get_export_service() -> ExportService:
    return ExportService()
