"""FastAPI 入口。"""
from __future__ import annotations

from contextlib import asynccontextmanager
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import eval as eval_routes
from app.api.routes import export as export_routes
from app.api.routes import guides as guide_routes
from app.api.routes import cities as city_routes
from app.api.routes import health, history, trip, vision, weather
from app.api.routes import hotels as hotel_routes
from app.api.routes import integrations as integration_routes
from app.core.errors import install_error_handlers
from app.core.logging import get_logger, request_id_ctx, setup_logging
from app.db.init_db import init_db
from app.integrations.mcp_pool import mcp_pool
from app.services.stats_service import cache_service

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    init_db()
    await cache_service.start()
    yield
    mcp_pool.close_all()
    await cache_service.close()


app = FastAPI(title="trip-agent", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 本地演示；生产收紧
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    req_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    token = request_id_ctx.set(req_id)
    started = time.time()
    try:
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        logger.info(
            "%s %s -> %s (%dms)",
            request.method,
            request.url.path,
            response.status_code,
            int((time.time() - started) * 1000),
        )
        return response
    finally:
        request_id_ctx.reset(token)


install_error_handlers(app)


@app.get("/", include_in_schema=False)
async def root() -> dict:
    """根路径给个说明，避免直接访问 8000 端口看到 404。"""
    return {
        "name": "trip-agent",
        "docs": "/docs",
        "health": "/health",
        "frontend_dev": "http://127.0.0.1:5173",
        "note": "UI 请访问 /docs（API 文档）或前端 dev server；/ 不是前端页面",
    }


for router in (
    health.router,
    trip.router,
    history.router,
    weather.router,
    export_routes.router,
    eval_routes.router,
    vision.router,
    guide_routes.router,
    city_routes.router,
    hotel_routes.router,
    integration_routes.router,
):
    app.include_router(router)
