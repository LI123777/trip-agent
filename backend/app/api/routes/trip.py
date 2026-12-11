from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from app.core.errors import AppError
from app.models.schemas import GenerateResponse, TravelRequest, TripReviseRequest, TripRevisionItem
from app.services.trip_service import TripService, get_trip_service

router = APIRouter(tags=["trip"])

SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


def _format_sse(event_name: str, payload: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _stream_runner(coro_factory) -> StreamingResponse:
    async def event_generator():
        queue: asyncio.Queue[dict | None] = asyncio.Queue()

        async def on_event(evt: dict) -> None:
            await queue.put(evt)

        async def worker() -> None:
            try:
                await coro_factory(on_event)
            except AppError as exc:
                await queue.put({"event": "error", "data": {"code": exc.code, "message": exc.message}})
            except Exception as exc:  # noqa: BLE001
                await queue.put({"event": "error", "data": {"code": "INTERNAL_ERROR", "message": str(exc)}})
            finally:
                await queue.put(None)

        task = asyncio.create_task(worker())
        try:
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if item is None:
                    break
                yield _format_sse(str(item.get("event") or "message"), item.get("data") or {})
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    return StreamingResponse(event_generator(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/trip/generate", response_model=GenerateResponse)
async def generate_trip(
    request: TravelRequest,
    engine: str = Query("g3", pattern="^(g3|g2|g2c|agent|hybrid|langgraph)$"),
    service: TripService = Depends(get_trip_service),
) -> GenerateResponse:
    """engine=hybrid：原生协同；langgraph：LangGraph StateGraph 协同；agent：纯 ReAct；g3：纯 CP-SAT；g2/g2c：旧状态机。"""
    return await service.generate(request, engine=engine)


@router.post("/trip/generate/stream")
async def generate_trip_stream(
    request: TravelRequest,
    engine: str = Query("hybrid", pattern="^(g3|g2|g2c|agent|hybrid|langgraph)$"),
    service: TripService = Depends(get_trip_service),
) -> StreamingResponse:
    """SSE 流式生成：实时推送预检、思考、并发工具调用、CP-SAT 求解与最终结果。"""
    return _stream_runner(lambda on_event: service.generate(request, engine=engine, on_event=on_event))


@router.post("/trip/{trip_id}/revise", response_model=GenerateResponse)
async def revise_trip(
    trip_id: int,
    payload: TripReviseRequest,
    service: TripService = Depends(get_trip_service),
) -> GenerateResponse:
    """基于当前行程做多轮真实修改，生成新版本并记录结构化 Diff。"""
    return await service.revise(trip_id, payload.instruction, scope=payload.scope, engine=payload.engine)


@router.post("/trip/{trip_id}/revise/stream")
async def revise_trip_stream(
    trip_id: int,
    payload: TripReviseRequest,
    service: TripService = Depends(get_trip_service),
) -> StreamingResponse:
    """SSE 流式修订：实时推送调整过程并返回新版本与 Diff。"""
    return _stream_runner(
        lambda on_event: service.revise(
            trip_id,
            payload.instruction,
            scope=payload.scope,
            engine=payload.engine,
            on_event=on_event,
        )
    )


@router.get("/trip/{trip_id}/revisions", response_model=list[TripRevisionItem])
async def list_trip_revisions(
    trip_id: int,
    service: TripService = Depends(get_trip_service),
) -> list[dict]:
    """查询同会话的完整多轮修订版本链。"""
    return await service.list_revisions(trip_id)


@router.get("/trip/{trip_id}")
async def get_trip(trip_id: int, service: TripService = Depends(get_trip_service)) -> dict:
    return await service.get_trip(trip_id)
