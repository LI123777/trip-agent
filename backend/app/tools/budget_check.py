"""预算核算工具。"""
from __future__ import annotations


def total_ticket(itinerary: dict, pois: dict) -> float:
    return sum(
        float(pois.get(spot.get("poi_id"), {}).get("ticket_cny", 0))
        for day in itinerary.get("days") or []
        for spot in day.get("spots") or []
    )
