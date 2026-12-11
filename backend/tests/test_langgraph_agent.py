"""LangGraph StateGraph 神经符号编排引擎单测与 API 集成测试（不依赖真实网络）。"""
from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver

from app.main import app
from app.orchestrator.langgraph_agent import (
    get_langgraph_mermaid,
    get_thread_checkpoints,
    run_langgraph_agent,
)
from app.tools.poi_search import load_city_pois

REQUEST = {
    "city": "北京",
    "days": 2,
    "budget_cny": 6000,
    "interests": ["历史", "美食"],
    "constraints": [{"text": "不早起", "kind": "soft"}],
    "dates": None,
    "origin_city": None,
    "group": None,
    "travelers": 2,
    "hotel_level": "舒适型",
    "hotel_name": None,
}


def _valid_itinerary() -> tuple[list[dict], dict]:
    pois = load_city_pois("北京")
    by_name = {poi["name"]: poi for poi in pois}

    def spot(name: str, start: str, end: str) -> dict:
        return {"poi_id": by_name[name]["id"], "name": name, "start": start, "end": end}

    itinerary = {
        "city": "北京",
        "days": [
            {
                "day": 1,
                "spots": [
                    spot("故宫博物院", "09:00", "11:00"),
                    spot("中国国家博物馆", "11:30", "13:00"),
                    spot("重庆文记勇盛牛肉面(红庙店)", "13:30", "14:30"),
                ],
            },
            {
                "day": 2,
                "spots": [
                    spot("天安门广场", "09:00", "10:30"),
                    spot("北海公园", "11:00", "15:00"),
                    spot("紫光园·烤鸭·北京菜(崇文门店)", "17:00", "18:00"),
                ],
            },
        ],
    }
    return pois, itinerary


def test_langgraph_mermaid_contains_all_nodes() -> None:
    mermaid = get_langgraph_mermaid()
    for node_name in (
        "discover_mcp",
        "trim_context",
        "planner_llm",
        "execute_tools",
        "max_steps_guard",
        "finalize",
    ):
        assert node_name in mermaid, mermaid


def test_langgraph_cyclic_hard_check_gate_and_checkpoints() -> None:
    pois, valid = _valid_itinerary()
    invalid = json.loads(json.dumps(valid))
    invalid["days"] = invalid["days"][:1]
    invalid["days"][0]["spots"] = invalid["days"][0]["spots"][:1]

    responses = [
        {
            "content": "",
            "tool_calls": [{"id": "lg1", "name": "search_pois", "arguments": json.dumps({"keyword": "故宫", "limit": 5})}],
            "prompt_tokens": 12,
            "completion_tokens": 6,
            "latency_ms": 2,
        },
        {
            "content": "",
            "tool_calls": [{"id": "lg2", "name": "submit_itinerary", "arguments": json.dumps({"itinerary": invalid})}],
            "prompt_tokens": 15,
            "completion_tokens": 8,
            "latency_ms": 2,
        },
        {
            "content": "",
            "tool_calls": [{"id": "lg3", "name": "submit_itinerary", "arguments": json.dumps({"itinerary": valid})}],
            "prompt_tokens": 18,
            "completion_tokens": 9,
            "latency_ms": 2,
        },
    ]

    async def fake_chat(messages, tools):
        return responses.pop(0)

    saver = MemorySaver()
    result = asyncio.run(
        run_langgraph_agent(
            REQUEST,
            pois,
            mode="agent",
            chat_fn=fake_chat,
            mcp_servers={},
            thread_id="thread-repair-1",
            checkpointer=saver,
        )
    )
    assert result["status"] == "success", result
    assert result["graph_engine"] == "langgraph"
    assert result["thread_id"] == "thread-repair-1"
    assert result["checkpoint_id"]
    assert result["turn_count"] == 1
    assert all(item["ok"] for item in result["checks"])
    tools = [step["tool"] for step in result["trace"] if step["node"] == "tool"]
    assert tools == ["search_pois", "submit_itinerary", "submit_itinerary"]
    assert result["usage"]["calls"] == 3

    snapshots = asyncio.run(get_thread_checkpoints("thread-repair-1", checkpointer=saver))
    assert len(snapshots) >= 5
    assert snapshots[0]["status"] == "success"
    assert snapshots[0]["turn_count"] == 1


def test_langgraph_hybrid_parallel_tools_solver_and_sse() -> None:
    pois, _ = _valid_itinerary()
    streamed: list[dict] = []
    seen_messages: list[list[dict]] = []

    responses = [
        {
            "content": "",
            "reasoning_content": "先并发查 POI 与酒店，再调用 CP-SAT 求解器按不早起排程。",
            "tool_calls": [
                {"id": "p1", "name": "search_pois", "arguments": json.dumps({"keyword": "故宫", "limit": 4})},
                {"id": "p2", "name": "get_hotels", "arguments": json.dumps({"level": "舒适型"})},
                {"id": "p3", "name": "optimize_schedule", "arguments": json.dumps({"earliest_start": "10:00", "max_per_day": 2})},
            ],
            "prompt_tokens": 30,
            "completion_tokens": 20,
            "latency_ms": 3,
        },
        {
            "content": "",
            "tool_calls": [
                {"id": "p4", "name": "submit_itinerary", "arguments": json.dumps({"use_solved": True, "summary_note": "LangGraph 协同完成"})},
            ],
            "prompt_tokens": 25,
            "completion_tokens": 12,
            "latency_ms": 2,
        },
    ]

    async def fake_chat(messages, tools):
        seen_messages.append(json.loads(json.dumps(messages, ensure_ascii=False)))
        return responses.pop(0)

    result = asyncio.run(
        run_langgraph_agent(
            REQUEST,
            pois,
            mode="hybrid",
            chat_fn=fake_chat,
            on_event=lambda evt: streamed.append(evt),
            mcp_servers={},
            checkpointer=MemorySaver(),
        )
    )
    assert result["status"] == "success", result
    assert result["summary_note"] == "LangGraph 协同完成"
    assert all(item["ok"] for item in result["checks"])
    all_spots = [spot for day in result["itinerary"]["days"] for spot in day["spots"]]
    assert all(spot["start"] >= "10:00" for spot in all_spots)

    # 验证第 2 轮保留了 DeepSeek reasoning_content 且 tool observation 顺序完整
    assistant_msgs = [msg for msg in seen_messages[1] if msg.get("role") == "assistant"]
    assert assistant_msgs and assistant_msgs[0].get("reasoning_content") == "先并发查 POI 与酒店，再调用 CP-SAT 求解器按不早起排程。"
    tool_msgs = [msg for msg in seen_messages[1] if msg.get("role") == "tool"]
    assert [msg["tool_call_id"] for msg in tool_msgs] == ["p1", "p2", "p3"]

    assert any(evt["data"].get("tool") == "optimize_schedule" for evt in streamed if evt.get("event") == "step")


def test_langgraph_recovers_from_solver_conflict_and_enforces_max_steps() -> None:
    pois, _ = _valid_itinerary()
    observations: list[dict] = []

    recover_responses = [
        {
            "content": "",
            "tool_calls": [{"id": "r1", "name": "optimize_schedule", "arguments": json.dumps({"must_visit_ids": ["ghost_id"]})}],
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "latency_ms": 1,
        },
        {
            "content": "",
            "tool_calls": [{"id": "r2", "name": "optimize_schedule", "arguments": json.dumps({"earliest_start": "09:30", "max_per_day": 3})}],
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "latency_ms": 1,
        },
        {
            "content": "",
            "tool_calls": [{"id": "r3", "name": "submit_itinerary", "arguments": json.dumps({"use_solved": True})}],
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "latency_ms": 1,
        },
    ]

    async def recover_chat(messages, tools):
        for msg in messages:
            if msg.get("role") == "tool" and msg.get("tool_call_id") == "r1":
                observations.append(json.loads(msg["content"]))
        return recover_responses.pop(0)

    recovered = asyncio.run(
        run_langgraph_agent(REQUEST, pois, mode="hybrid", chat_fn=recover_chat, mcp_servers={}, checkpointer=MemorySaver())
    )
    assert recovered["status"] == "success", recovered
    assert observations and observations[0]["diagnosis"]["reason_code"] == "must_visit_not_found"

    async def looping_chat(messages, tools):
        return {
            "content": "",
            "tool_calls": [{"id": "loop", "name": "search_pois", "arguments": json.dumps({"limit": 2})}],
            "prompt_tokens": 5,
            "completion_tokens": 5,
            "latency_ms": 1,
        }

    stopped = asyncio.run(
        run_langgraph_agent(
            REQUEST,
            pois,
            mode="hybrid",
            max_steps=2,
            chat_fn=looping_chat,
            mcp_servers={},
            checkpointer=MemorySaver(),
        )
    )
    assert stopped["status"] == "error"
    assert stopped["itinerary"] is None
    assert any(step["node"] == "max_steps" for step in stopped["trace"])


def test_langgraph_multiturn_thread_continuity() -> None:
    pois, _ = _valid_itinerary()
    saver = MemorySaver()
    thread_id = "session-multiturn-demo"

    def make_two_step_chat(note: str):
        queue = [
            {
                "content": "",
                "tool_calls": [{"id": f"opt-{note}", "name": "optimize_schedule", "arguments": json.dumps({"earliest_start": "10:00", "max_per_day": 2})}],
                "prompt_tokens": 15,
                "completion_tokens": 10,
                "latency_ms": 1,
            },
            {
                "content": "",
                "tool_calls": [{"id": f"sub-{note}", "name": "submit_itinerary", "arguments": json.dumps({"use_solved": True, "summary_note": note})}],
                "prompt_tokens": 15,
                "completion_tokens": 10,
                "latency_ms": 1,
            },
        ]

        async def _chat(messages, tools):
            return queue.pop(0)

        return _chat

    turn1 = asyncio.run(
        run_langgraph_agent(
            REQUEST,
            pois,
            mode="hybrid",
            chat_fn=make_two_step_chat("turn1"),
            mcp_servers={},
            thread_id=thread_id,
            checkpointer=saver,
        )
    )
    turn2 = asyncio.run(
        run_langgraph_agent(
            REQUEST,
            pois,
            mode="hybrid",
            chat_fn=make_two_step_chat("turn2"),
            current_itinerary=turn1["itinerary"],
            instruction="第 2 天轻松一点",
            mcp_servers={},
            thread_id=thread_id,
            checkpointer=saver,
        )
    )
    assert turn1["status"] == "success" and turn1["turn_count"] == 1
    assert turn2["status"] == "success" and turn2["turn_count"] == 2
    # 每轮仅返回本轮 trace，但 Checkpointer 历史同时保存两轮的累积轨迹
    assert len(turn1["trace"]) == 4
    assert len(turn2["trace"]) == 4
    snapshots = asyncio.run(get_thread_checkpoints(thread_id, checkpointer=saver))
    assert snapshots[0]["turn_count"] == 2
    assert snapshots[0]["trace_len"] == 8


def test_langgraph_api_generate_stream_and_revise(monkeypatch) -> None:
    with TestClient(app) as client:
        base = client.post("/trip/generate?engine=g3", json=REQUEST)
        assert base.status_code == 200, base.text
        valid_itinerary = base.json()["itinerary"]
        captured_calls: list[dict] = []

        async def fake_langgraph_agent(*args, **kwargs):
            captured_calls.append(dict(kwargs))
            on_event = kwargs.get("on_event")
            step = {
                "step": 1,
                "node": "tool",
                "tool": "optimize_schedule",
                "ok": True,
                "error_type": "",
                "detail": {"ok": True, "solve_ms": 4, "graph": "langgraph"},
                "latency_ms": 4,
                "tokens": {},
            }
            if on_event is not None:
                outcome = on_event({"event": "step", "data": step})
                if hasattr(outcome, "__await__"):
                    await outcome
            return {
                "itinerary": valid_itinerary,
                "checks": [{"check": "schema_valid", "ok": True}],
                "status": "success",
                "usage": {"prompt_tokens": 120, "completion_tokens": 45, "latency_ms": 12, "calls": 2},
                "trace": [step],
                "graph_engine": "langgraph",
                "thread_id": kwargs.get("thread_id", ""),
                "checkpoint_id": "cp-test",
                "turn_count": 1,
            }

        import app.orchestrator.langgraph_agent as lg_module

        monkeypatch.setattr(lg_module, "run_langgraph_agent", fake_langgraph_agent)

        # 1) 同步生成
        gen = client.post("/trip/generate?engine=langgraph", json=REQUEST)
        assert gen.status_code == 200, gen.text
        gen_payload = gen.json()
        assert gen_payload["status"] == "success"
        assert gen_payload["engine"] == "langgraph"
        assert gen_payload["session_id"]
        assert captured_calls[0]["thread_id"] == gen_payload["session_id"]

        # 2) SSE 流式生成
        stream_res = client.post("/trip/generate/stream?engine=langgraph", json=REQUEST)
        assert stream_res.status_code == 200, stream_res.text
        assert "event: start" in stream_res.text
        assert "event: step" in stream_res.text
        assert "event: done" in stream_res.text

        # 3) 修订接口支持 engine=langgraph 并复用同一 session_id 与锁定天
        rev = client.post(
            f"/trip/{gen_payload['trip_id']}/revise",
            json={"instruction": "第 1 天轻松一点", "scope": "第1天", "engine": "langgraph"},
        )
        assert rev.status_code == 200, rev.text
        rev_payload = rev.json()
        assert rev_payload["engine"] == "langgraph"
        assert rev_payload["session_id"] == gen_payload["session_id"]
        assert captured_calls[-1]["thread_id"] == gen_payload["session_id"]
        assert 2 in (captured_calls[-1].get("locked_days") or {})

        # 清理测试写入的记录
        for tid in (base.json()["trip_id"], gen_payload["trip_id"], rev_payload["trip_id"]):
            client.delete(f"/trip/{tid}")
