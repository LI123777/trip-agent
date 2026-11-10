"""预算核算工具。"""
from __future__ import annotations

from app.tools.base import ToolResult


def total_ticket(itinerary: dict, pois: dict) -> float:
    return sum(
        float(pois.get(spot["poi_id"], {}).get("ticket_cny", 0))
        for day in itinerary.get("days", [])
        for spot in day.get("spots", [])
    )


async def budget_check(itinerary: dict, request: dict, pois: dict) -> ToolResult:
    budget = request.get("budget_cny")
    total = total_ticket(itinerary, pois)
    return ToolResult(
        ok=budget is None or total <= budget,
        data={"total_ticket_cny": total, "budget_cny": budget},
    )
