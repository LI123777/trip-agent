"""建表与目录初始化。"""
from __future__ import annotations

from app import config
from app.db.base import Base
from app.db.session import engine
from app.models import db_models  # noqa: F401  确保模型已注册


def init_db() -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    config.FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    _ensure_trip_columns()


def _ensure_trip_columns() -> None:
    """轻量迁移：SQLite 旧库补上 trace_json 列。"""
    if not str(engine.url).startswith("sqlite"):
        return
    with engine.begin() as connection:
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(trips)")}
        if "trace_json" not in columns:
            connection.exec_driver_sql("ALTER TABLE trips ADD COLUMN trace_json TEXT DEFAULT '[]'")
