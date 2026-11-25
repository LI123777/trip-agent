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
    """轻量幂等迁移：为旧 SQLite 库自动补全新增列。"""
    if not str(engine.url).startswith("sqlite"):
        return
    migrations = (
        ("trace_json", "TEXT DEFAULT '[]'"),
        ("engine", "VARCHAR(32) DEFAULT 'g3'"),
        ("session_id", "VARCHAR(64) DEFAULT ''"),
        ("parent_trip_id", "INTEGER"),
        ("revision_note", "TEXT DEFAULT ''"),
        ("diff_json", "TEXT DEFAULT '{}'"),
    )
    with engine.begin() as connection:
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(trips)")}
        for col_name, col_def in migrations:
            if col_name not in columns:
                connection.exec_driver_sql(f"ALTER TABLE trips ADD COLUMN {col_name} {col_def}")
