"""SQLAlchemy 模型：最小历史存储。"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Trip(Base):
    __tablename__ = "trips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_json: Mapped[str] = mapped_column(Text, default="{}")
    itinerary_json: Mapped[str] = mapped_column(Text, default="{}")
    violations_json: Mapped[str] = mapped_column(Text, default="[]")
    token_usage_json: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(32), default="success")
    engine: Mapped[str] = mapped_column(String(32), default="g3")
    cost_cny: Mapped[float] = mapped_column(Float, default=0.0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    trace_json: Mapped[str] = mapped_column(Text, default="[]")
    session_id: Mapped[str] = mapped_column(String(64), default="")
    parent_trip_id: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    revision_note: Mapped[str] = mapped_column(Text, default="")
    diff_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(32), default="eval")
    git_sha: Mapped[str] = mapped_column(String(64), default="")
    model: Mapped[str] = mapped_column(String(64), default="")
    prompt_version: Mapped[str] = mapped_column(String(32), default="")
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class SpotTicket(Base):
    """景点参考门票持久化缓存表：统一沉淀百炼联网核价、外部门票 MCP 与人工校准结果。"""

    __tablename__ = "spot_tickets"
    __table_args__ = (
        UniqueConstraint("city", "spot_norm", name="uq_spot_tickets_city_norm"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    city: Mapped[str] = mapped_column(String(64), index=True)
    spot_norm: Mapped[str] = mapped_column(String(160))
    spot_name: Mapped[str] = mapped_column(String(160))
    price_cny: Mapped[float] = mapped_column(Float, default=0.0)
    note: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(32), default="web_search")
    model: Mapped[str] = mapped_column(String(64), default="")
    hit_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
