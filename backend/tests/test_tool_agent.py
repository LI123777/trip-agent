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


def test_hybrid_agent_calls_optimize_schedule_and_submits_solved() -> None:
    pois, _ = _valid_itinerary()
    seen_tool_names: list[list[str]] = []
    streamed_events: list[dict] = []

    responses = [
        {
            "content": "",
            "tool_calls": [
                {"id": "h1", "name": "search_pois", "arguments": json.dumps({"keyword": "故宫", "limit": 5})},
                {"id": "h2", "name": "optimize_schedule", "arguments": json.dumps({"earliest_start": "10:00", "max_per_day": 2})},
            ],
            "prompt_tokens": 30,
            "completion_tokens": 20,
            "latency_ms": 3,
        },
        {
            "content": "",
            "tool_calls": [
                {"id": "h3", "name": "submit_itinerary", "arguments": json.dumps({"use_solved": True, "summary_note": "已按不早起安排"})},
            ],
            "prompt_tokens": 40,
            "completion_tokens": 15,
            "latency_ms": 2,
        },
    ]

    async def fake_chat(messages, tools):
        seen_tool_names.append([tool["function"]["name"] for tool in tools])
        return responses.pop(0)

    result = asyncio.run(
        run_tool_agent(
            REQUEST,
            pois,
            mode="hybrid",
            chat_fn=fake_chat,
            on_event=lambda evt: streamed_events.append(evt),
            mcp_servers={},
        )
    )
    assert result["status"] == "success", result
    assert "optimize_schedule" in seen_tool_names[0]
    assert result["summary_note"] == "已按不早起安排"
    assert all(item["ok"] for item in result["checks"])
    all_spots = [spot for day in result["itinerary"]["days"] for spot in day["spots"]]
    assert all(spot["start"] >= "10:00" for spot in all_spots)
    assert any(evt["data"]["tool"] == "optimize_schedule" for evt in streamed_events if evt.get("event") == "step")


def test_hybrid_agent_recovers_from_solver_infeasible_diagnosis() -> None:
    pois, _ = _valid_itinerary()
    observations: list[dict] = []

    responses = [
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

    async def fake_chat(messages, tools):
        for msg in messages:
            if msg.get("role") == "tool" and msg.get("tool_call_id") == "r1":
                observations.append(json.loads(msg["content"]))
        return responses.pop(0)

    result = asyncio.run(run_tool_agent(REQUEST, pois, mode="hybrid", chat_fn=fake_chat, mcp_servers={}))
    assert result["status"] == "success", result
    assert observations and observations[0]["ok"] is False
    assert observations[0]["diagnosis"]["reason_code"] == "must_visit_not_found"


def test_context_trimming_and_itinerary_diff() -> None:
    from app.orchestrator.context import compute_itinerary_diff, trim_agent_messages

    pois, valid = _valid_itinerary()
    # 1) 测试上下文超长时折叠早期 tool observation
    big_obs = json.dumps({"ok": True, "count": 10, "pois": [{"poi_id": f"p{i}", "name": f"景点{i}", "desc": "x" * 200} for i in range(10)]}, ensure_ascii=False)
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "req"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "t1", "type": "function", "function": {"name": "search_pois", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "t1", "name": "search_pois", "content": big_obs},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "t2", "type": "function", "function": {"name": "get_hotels", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "t2", "name": "get_hotels", "content": '{"ok": true}'},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "t3", "type": "function", "function": {"name": "optimize_schedule", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "t3", "name": "optimize_schedule", "content": '{"ok": true}'},
    ]
    trimmed, stats = trim_agent_messages(messages, max_chars=500, keep_recent_turns=2)
    assert stats["trimmed"] is True
    assert stats["compressed_count"] == 1
    assert stats["chars_after"] < stats["chars_before"]
    assert '"compressed": true' in trimmed[3]["content"]
    assert trimmed[5]["content"] == '{"ok": true}'  # 最近 2 轮保留原样

    # 2) 测试行程结构化 Diff
    after = json.loads(json.dumps(valid))
    after["days"][0]["spots"][0]["start"] = "10:00"
    after["days"][0]["spots"][0]["end"] = "12:00"
    after["days"][0]["spots"][1] = {"poi_id": pois[-1]["id"], "name": pois[-1]["name"], "start": "13:00", "end": "14:30"}
    valid["total_cost_cny"] = 2000
    after["total_cost_cny"] = 1940
    diff = compute_itinerary_diff(valid, after)
    assert diff["changed"] is True
    assert diff["added_count"] == 1
    assert diff["removed_count"] == 1
    assert diff["time_changed_count"] == 1
    assert diff["cost_delta_cny"] == -60
    assert "第1天" in diff["summary"]


def test_hybrid_agent_food_only_request_passes_all_hard_checks() -> None:
    pois, _ = _valid_itinerary()
    food_req = {
        "city": "北京",
        "days": 3,
        "budget_cny": 1500,
        "hotel_level": "经济型",
        "travelers": 1,
        "interests": ["美食"],
        "constraints": [{"text": "不早起", "kind": "soft"}],
    }
    responses = [
        {
            "content": "",
            "tool_calls": [
                {
                    "id": "f1",
                    "name": "optimize_schedule",
                    "arguments": json.dumps({"earliest_start": "10:00", "max_per_day": 3}),
                }
            ],
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "latency_ms": 1,
        },
        {
            "content": "",
            "tool_calls": [{"id": "f2", "name": "submit_itinerary", "arguments": json.dumps({"use_solved": True})}],
            "prompt_tokens": 10,
            "completion_tokens": 10,
            "latency_ms": 1,
        },
    ]

    async def fake_chat(messages, tools):
        return responses.pop(0)

    result = asyncio.run(run_tool_agent(food_req, pois, mode="hybrid", chat_fn=fake_chat, mcp_servers={}))
    assert result["status"] == "success", result
    assert all(item["ok"] for item in result["checks"]), result["checks"]


def test_tool_agent_preserves_deepseek_reasoning_content_across_turns() -> None:
    pois, _ = _valid_itinerary()
    seen_assistant_msgs: list[dict] = []
    responses = [
        {
            "content": "",
            "reasoning_content": "先调用求解器排程再提交",
            "tool_calls": [
                {"id": "ds1", "name": "optimize_schedule", "arguments": json.dumps({"earliest_start": "09:30"})}
            ],
            "prompt_tokens": 12,
            "completion_tokens": 15,
            "latency_ms": 1,
        },
        {
            "content": "",
            "reasoning_content": "已通过 8 类硬校验，直接提交",
            "tool_calls": [{"id": "ds2", "name": "submit_itinerary", "arguments": json.dumps({"use_solved": True})}],
            "prompt_tokens": 14,
            "completion_tokens": 10,
            "latency_ms": 1,
        },
    ]

    async def fake_chat(messages, tools):
        for msg in messages:
            if msg.get("role") == "assistant" and msg.get("tool_calls"):
                seen_assistant_msgs.append(dict(msg))
        return responses.pop(0)

    req = {
        "city": "北京",
        "days": 2,
        "budget_cny": 4000,
        "hotel_level": "舒适型",
        "travelers": 1,
        "interests": ["历史", "美食"],
        "constraints": [],
    }
    result = asyncio.run(run_tool_agent(req, pois, mode="hybrid", chat_fn=fake_chat, mcp_servers={}))
    assert result["status"] == "success", result
    assert seen_assistant_msgs
    assert seen_assistant_msgs[0].get("reasoning_content") == "先调用求解器排程再提交"


def test_deepseek_v4_flash_native_vision_and_thinking_extra_body(monkeypatch) -> None:
    from app.config import Settings
    from app.llm import client as llm_client_mod

    fake_settings = Settings(
        model_name="deepseek-v4.1-flash-1017",
        llm_api_key="test-key",
        llm_base_url="https://api.deepseek.com",
        vision_model="",
        thinking_mode="disabled",
    )
    monkeypatch.setattr(llm_client_mod, "settings", fake_settings)
    cli = llm_client_mod.LLMClient()
    assert cli.image_client_ready() is True
    assert cli._thinking_extra_body() == {"thinking": {"type": "disabled"}}
    assert cli._thinking_extra_body("enabled") == {"thinking": {"type": "enabled"}}

    bailian_settings = Settings(
        model_name="deepseek-v4.1-flash-1017",
        llm_api_key="test-key",
        llm_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        vision_model="deepseek-v4.1-flash-1017",
        thinking_mode="disabled",
    )
    monkeypatch.setattr(llm_client_mod, "settings", bailian_settings)
    bailian_cli = llm_client_mod.LLMClient()
    assert bailian_cli.image_client_ready() is True
    assert bailian_cli._thinking_extra_body() == {"enable_thinking": False}
    assert bailian_cli._thinking_extra_body("enabled") == {"enable_thinking": True}

    glm_settings = Settings(
        model_name="glm-4-flash",
        llm_api_key="test-key",
        llm_base_url="https://open.bigmodel.cn/api/paas/v4",
        vision_model="",
        thinking_mode="disabled",
    )
    monkeypatch.setattr(llm_client_mod, "settings", glm_settings)
    glm_cli = llm_client_mod.LLMClient()
    assert glm_cli.image_client_ready() is False
    assert glm_cli._thinking_extra_body() is None
