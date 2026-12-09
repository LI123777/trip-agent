"""Pydantic 模型：API 请求/响应与内部数据结构。"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Constraint(BaseModel):
    text: str
    kind: Literal["soft", "hard"] = "soft"


class TravelRequest(BaseModel):
    city: str
    days: int = Field(ge=1, le=10)
    budget_cny: int | None = None
    interests: list[str] = Field(default_factory=list)
    constraints: list[Constraint] = Field(default_factory=list)
    dates: str | None = None
    origin_city: str | None = None
    group: str | None = None  # 例如：情侣 / 带老人 / 亲子
    travelers: int = Field(default=1, ge=1, le=20)
    hotel_level: Literal["经济型", "舒适型", "豪华型"] = "舒适型"
    hotel_name: str | None = None  # 用户指定的具体酒店（来自 /hotels 名录）


class Spot(BaseModel):
    poi_id: str
    name: str
    day: int
    start: str = ""  # HH:MM
    end: str = ""
    ticket_cny: float = 0
    duration_min: int = 0
    address: str = ""
    lat: float | None = None
    lon: float | None = None
    category: str = ""
    rating: float | None = None
    tags: list[str] = Field(default_factory=list)
    photo: str = ""
    photos: list[str] = Field(default_factory=list)


class DayPlan(BaseModel):
    day: int
    spots: list[Spot] = Field(default_factory=list)


class Itinerary(BaseModel):
    city: str
    days: list[DayPlan] = Field(default_factory=list)
    total_cost_cny: float = 0
    budget_breakdown: dict | None = None


class Violation(BaseModel):
    type: str
    severity: Literal["low", "high"] = "high"
    detail: str = ""
    evidence: str = ""  # 引用 itinerary 具体字段（day/spot/time）


class StageUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    calls: int = 0
    cache_hits: int = 0
    latency_ms: int = 0


class TokenUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    stages: dict[str, StageUsage] = Field(default_factory=dict)


class GenerateResponse(BaseModel):
    request: TravelRequest
    itinerary: Itinerary | None = None
    violations: list[Violation] = Field(default_factory=list)
    status: Literal["success", "partial", "honest_fail", "error"] = "success"
    engine: str = ""
    token_usage: TokenUsage = TokenUsage()
    cost_cny: float = 0
    duration_ms: int = 0
    trace_id: str = ""
    trip_id: int = 0
    session_id: str = ""
    parent_trip_id: int | None = None
    revision_note: str = ""
    diff: dict | None = None
    agent_trace: list[dict] = Field(default_factory=list)


class TripRevisionItem(BaseModel):
    id: int
    version: int
    parent_trip_id: int | None = None
    engine: str = ""
    status: str = ""
    revision_note: str = ""
    diff_summary: str = ""
    cost_cny: float = 0
    created_at: str = ""


class TripSummary(BaseModel):
    id: int
    city: str
    days: int
    status: str
    cost_cny: float
    created_at: str


class TripBatchDeleteRequest(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=200)


class TripReviseRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=500)
    scope: str = ""
    engine: Literal["hybrid", "agent"] = "hybrid"


class RunSummary(BaseModel):
    id: int
    kind: str
    git_sha: str
    model: str
    prompt_version: str
    metrics: dict
    created_at: str


class CacheStats(BaseModel):
    hits: int = 0
    misses: int = 0
    hit_rate: float = 0.0
    redis_available: bool = False


class TripStatsResponse(BaseModel):
    engine_filter: str | None = None
    total_trips: int = 0
    by_engine: dict[str, int] = Field(default_factory=dict)
    by_status: dict[str, int] = Field(default_factory=dict)
    success_rate: float = 0.0
    latency_ms: dict[str, int] = Field(default_factory=dict)
    total_cost_cny: float = 0.0
    token_usage: dict = Field(default_factory=dict)
    cache: dict = Field(default_factory=dict)
