"""工具调用 Agent 单元测试（不调用真实 LLM/网络）。"""
from __future__ import annotations

import asyncio
import json

from app.checks.itinerary import run_all
from app.orchestrator.tool_agent import run_tool_agent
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


def test_tool_agent_searches_submits_and_repairs() -> None:
    pois, valid = _valid_itinerary()
    invalid = json.loads(json.dumps(valid))
    invalid["days"] = invalid["days"][:1]
    invalid["days"][0]["spots"] = invalid["days"][0]["spots"][:1]

    responses = [
        {"content": "", "tool_calls": [{"id": "c1", "name": "search_pois", "arguments": json.dumps({"keyword": "故宫", "limit": 5})}],
         "prompt_tokens": 10, "completion_tokens": 5, "latency_ms": 1},
        {"content": "", "tool_calls": [{"id": "c2", "name": "submit_itinerary", "arguments": json.dumps({"itinerary": invalid})}],
         "prompt_tokens": 10, "completion_tokens": 5, "latency_ms": 1},
        {"content": "", "tool_calls": [{"id": "c3", "name": "submit_itinerary", "arguments": json.dumps({"itinerary": valid})}],
         "prompt_tokens": 10, "completion_tokens": 5, "latency_ms": 1},
    ]

    async def fake_chat(messages, tools):
        return responses.pop(0)

    result = asyncio.run(run_tool_agent(REQUEST, pois, chat_fn=fake_chat))
    assert result["status"] == "success"
    assert result["itinerary"]["days"]
    assert all(item["ok"] for item in result["checks"])
    tools = [step["tool"] for step in result["trace"] if step["node"] == "tool"]
    assert tools == ["search_pois", "submit_itinerary", "submit_itinerary"]
    assert result["usage"]["calls"] == 3


def test_tool_agent_stops_at_max_steps() -> None:
    pois, _ = _valid_itinerary()

    async def fake_chat(messages, tools):
        return {
            "content": "",
            "tool_calls": [{"id": "c1", "name": "search_pois", "arguments": json.dumps({"limit": 3})}],
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "latency_ms": 1,
        }

    result = asyncio.run(run_tool_agent(REQUEST, pois, chat_fn=fake_chat, max_steps=2))
    assert result["status"] == "error"
    assert result["itinerary"] is None
    assert any(step["node"] == "max_steps" for step in result["trace"])


def test_tool_agent_parallel_tool_calls_preserve_ids_and_args() -> None:
    pois, valid = _valid_itinerary()
    seen_messages: list[list[dict]] = []

    responses = [
        {
            "content": "",
            "tool_calls": [
                {"id": "call_poi_1", "name": "search_pois", "arguments": json.dumps({"keyword": "故宫", "limit": 3})},
                {"id": "call_poi_2", "name": "search_pois", "arguments": json.dumps({"keyword": "北海", "limit": 3})},
                {"id": "call_hotels", "name": "get_hotels", "arguments": json.dumps({"level": "舒适型"})},
            ],
            "prompt_tokens": 20,
            "completion_tokens": 15,
            "latency_ms": 2,
        },
        {
            "content": "",
            "tool_calls": [{"id": "call_submit", "name": "submit_itinerary", "arguments": json.dumps({"itinerary": valid})}],
            "prompt_tokens": 30,
            "completion_tokens": 25,
            "latency_ms": 2,
        },
    ]

    async def fake_chat(messages, tools):
        seen_messages.append(json.loads(json.dumps(messages, ensure_ascii=False)))
        return responses.pop(0)

    result = asyncio.run(run_tool_agent(REQUEST, pois, chat_fn=fake_chat))
    assert result["status"] == "success", result
    assert len(seen_messages) == 2

    # 第二轮请求必须带回三个独立且顺序正确的 tool observation
    tool_msgs = [msg for msg in seen_messages[1] if msg.get("role") == "tool"]
    assert [(msg["tool_call_id"], msg["name"]) for msg in tool_msgs] == [
        ("call_poi_1", "search_pois"),
        ("call_poi_2", "search_pois"),
        ("call_hotels", "get_hotels"),
    ]
    poi_res_1 = json.loads(tool_msgs[0]["content"])
    poi_res_2 = json.loads(tool_msgs[1]["content"])
    hotel_res = json.loads(tool_msgs[2]["content"])
    assert any("故宫" in item["name"] for item in poi_res_1["pois"])
    assert any("北海" in item["name"] for item in poi_res_2["pois"])
    assert hotel_res["ok"] is True and hotel_res["level"] == "舒适型"

    tool_trace = [step for step in result["trace"] if step["node"] == "tool"]
    assert [step["tool"] for step in tool_trace] == ["search_pois", "search_pois", "get_hotels", "submit_itinerary"]
