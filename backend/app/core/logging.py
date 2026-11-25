"""日志配置：支持请求级 X-Request-ID 串联。"""
from __future__ import annotations

from contextvars import ContextVar
import logging

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get()
        return True


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [req=%(request_id)s] %(name)s | %(message)s",
        force=True,
    )
    req_filter = RequestIdFilter()
    root = logging.getLogger()
    for handler in root.handlers:
        handler.addFilter(req_filter)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
