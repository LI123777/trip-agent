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
