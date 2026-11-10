"""历史服务：SQLAlchemy CRUD。"""
from __future__ import annotations

import json

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.db_models import Trip
from app.models.schemas import TripSummary


def _to_summary(trip: Trip) -> TripSummary:
    request = json.loads(trip.request_json or "{}")
    return TripSummary(
        id=trip.id,
        city=request.get("city", ""),
        days=request.get("days", 0),
        status=trip.status,
        cost_cny=trip.cost_cny,
        created_at=trip.created_at.isoformat(),
    )


class HistoryService:
    async def list_trips(self, page: int = 1, size: int = 20) -> list[TripSummary]:
        with SessionLocal() as db:
            trips = db.scalars(select(Trip).order_by(Trip.id.desc()).offset((page - 1) * size).limit(size)).all()
            return [_to_summary(trip) for trip in trips]

    async def delete(self, trip_id: int) -> None:
        with SessionLocal() as db:
            trip = db.get(Trip, trip_id)
            if trip is None:
                from app.core.errors import AppError

                raise AppError(404, "NOT_FOUND", f"trip {trip_id} not found")
            db.delete(trip)
            db.commit()


def get_history_service() -> HistoryService:
    return HistoryService()
