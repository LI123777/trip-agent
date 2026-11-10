"""Critic：程序化断言包装（硬约束）。"""
from __future__ import annotations

from app.checks.itinerary import run_all as run_hard_checks
from app.models.schemas import Itinerary, TravelRequest, Violation


def to_violations(results: list[dict]) -> list[Violation]:
    return [
        Violation(type=item["error_type"], detail=str(item.get("detail", "")), severity="high")
        for item in results
        if not item.get("ok")
    ]


def check(itinerary: Itinerary, request: TravelRequest, pois: dict) -> list[Violation]:
    results = run_hard_checks(itinerary.model_dump(), request.model_dump(), pois)
    return to_violations(results)
