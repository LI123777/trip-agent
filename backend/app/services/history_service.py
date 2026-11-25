"""历史服务：SQLAlchemy CRUD。"""
from __future__ import annotations

import asyncio
import json

from sqlalchemy import delete, select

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
    def _list_sync(self, page: int, size: int) -> list[TripSummary]:
        with SessionLocal() as db:
            trips = db.scalars(select(Trip).order_by(Trip.id.desc()).offset((page - 1) * size).limit(size)).all()
            return [_to_summary(trip) for trip in trips]

    async def list_trips(self, page: int = 1, size: int = 20) -> list[TripSummary]:
        return await asyncio.to_thread(self._list_sync, page, size)

    def _delete_sync(self, trip_id: int) -> None:
        with SessionLocal() as db:
            trip = db.get(Trip, trip_id)
            if trip is None:
                from app.core.errors import AppError

                raise AppError(404, "NOT_FOUND", f"trip {trip_id} not found")
            db.delete(trip)
            db.commit()

    async def delete(self, trip_id: int) -> None:
        await asyncio.to_thread(self._delete_sync, trip_id)

    def _delete_many_sync(self, ids: list[int]) -> tuple[int, list[int]]:
        unique_ids = list(dict.fromkeys(ids))
        with SessionLocal() as db:
            existing = set(db.scalars(select(Trip.id).where(Trip.id.in_(unique_ids))).all())
            if existing:
                db.execute(delete(Trip).where(Trip.id.in_(existing)))
                db.commit()
        not_found = [trip_id for trip_id in unique_ids if trip_id not in existing]
        return len(existing), not_found

    async def delete_many(self, ids: list[int]) -> tuple[int, list[int]]:
        """批量删除；返回 (实际删除数, 不存在的 id 列表)。"""
        return await asyncio.to_thread(self._delete_many_sync, ids)


def get_history_service() -> HistoryService:
    return HistoryService()
