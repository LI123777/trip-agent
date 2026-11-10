"""编排状态定义。"""
from __future__ import annotations

from typing import TypedDict

from app.models.schemas import GenerateResponse, Itinerary, TravelRequest, Violation


class TripState(TypedDict, total=False):
    request: TravelRequest
    plan: dict
    candidates: list[dict]
    itinerary: Itinerary
    violations: list[Violation]
    turns: int
    response: GenerateResponse


NODE_NAMES = ("plan", "act", "check", "replan", "optimize", "compose", "validate", "degrade")
