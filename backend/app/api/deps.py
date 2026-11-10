"""FastAPI 依赖注入。"""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.stats_service import cache_service


def get_cache():
    return cache_service


def get_db_session() -> Iterator[Session]:
    yield from get_db()
