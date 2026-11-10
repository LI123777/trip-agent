"""预算服务。"""
from __future__ import annotations

from app.tools.budget_check import total_ticket


class BudgetService:
    def summary(self, itinerary: dict, request: dict, pois: dict) -> dict:
        total = total_ticket(itinerary, pois)
        budget = request.get("budget_cny")
        return {
            "total_ticket_cny": total,
            "budget_cny": budget,
            "over_budget": budget is not None and total > budget,
        }
