"""D4 编排层测试：循环终止、反馈修复、语义 Critic 纪律（全部用 fake LLM，不联网）。"""
from __future__ import annotations

import json

import pytest

from app.orchestrator.loop import run_agent
from app.orchestrator.replanner import build_feedback, signature
from app.orchestrator.semantic_critic import has_soft_constraints, parse_violations, semantic_check

POIS = [
    {"id": "p1", "name": "A", "city": "北京", "lat": 39.90, "lon": 116.40, "category": "museum",
     "open": "09:00", "close": "17:00", "duration_min": 120, "ticket_cny": 60, "tags": ["历史"], "rating": 4.8},
    {"id": "p2", "name": "B", "city": "北京", "lat": 39.91, "lon": 116.41, "category": "park",
     "open": "09:00", "close": "18:00", "duration_min": 90, "ticket_cny": 0, "tags": ["自然"], "rating": 4.6},
]

REQUEST = {"city": "北京", "days": 1, "budget_cny": 400, "interests": ["历史", "自然"],
           "constraints": [], "hotel_level": "经济型", "travelers": 1}

VALID = json.dumps(
    {
        "city": "北京",
        "days": [
            {"day": 1, "spots": [
                {"poi_id": "p1", "name": "A", "start": "09:00", "end": "11:00"},
                {"poi_id": "p2", "name": "B", "start": "11:30", "end": "13:00"},
            ]}
        ],
    },
    ensure_ascii=False,
)


class FakeChat:
    def __init__(self, planner_responses: list[str], semantic_responses: list[str] | None = None) -> None:
        self.planner = list(planner_responses)
        self.semantic = list(semantic_responses or [])
        self.calls: list[str] = []

    async def __call__(self, system: str, user: str, prompt_version: str) -> dict:
        self.calls.append(prompt_version)
        if prompt_version.startswith("planner"):
            content = self.planner.pop(0) if self.planner else VALID
        else:
            content = self.semantic.pop(0) if self.semantic else '{"violations": []}'
        return {"content": content, "prompt_tokens": 10, "completion_tokens": 5,
                "latency_ms": 1, "cache_hit": False}


@pytest.mark.asyncio
async def test_invalid_json_then_valid_replans_and_succeeds() -> None:
    chat = FakeChat(["{not valid json", VALID])
    result = await run_agent(REQUEST, POIS, config="g2", chat_fn=chat, use_rag=False)
    assert result["status"] == "success"
    assert result["attempts"] == 2
    assert chat.calls == ["planner-v2-rag", "planner-v2-rag"]


@pytest.mark.asyncio
async def test_always_invalid_json_stops_after_max_repairs() -> None:
    chat = FakeChat(["{bad", "{bad", "{bad", "{bad"])
    result = await run_agent(REQUEST, POIS, config="g2", max_repairs=2, chat_fn=chat, use_rag=False)
    assert result["status"] == "silent_fail"
    assert result["attempts"] == 3


@pytest.mark.asyncio
async def test_unknown_poi_replan_fixes_it() -> None:
    bad = json.dumps({"city": "北京", "days": [{"day": 1, "spots": [{"poi_id": "ghost", "name": "X"}]}]}, ensure_ascii=False)
    chat = FakeChat([bad, VALID])
    result = await run_agent(REQUEST, POIS, config="g2", chat_fn=chat, use_rag=False)
    assert result["status"] == "success"
    assert result["attempts"] == 2
    assert chat.calls == ["planner-v2-rag", "planner-v2-rag"]


@pytest.mark.asyncio
async def test_repeated_same_failure_stops_early() -> None:
    bad = json.dumps({"city": "北京", "days": [{"day": 1, "spots": [{"poi_id": "ghost", "name": "X"}]}]}, ensure_ascii=False)
    chat = FakeChat([bad, bad, bad])
    result = await run_agent(REQUEST, POIS, config="g2", chat_fn=chat, use_rag=False)
    assert result["status"] == "partial"
    assert result["repeated"] is True
    assert result["attempts"] == 2


@pytest.mark.asyncio
async def test_g2c_semantic_violation_triggers_replan() -> None:
    request = {**REQUEST, "constraints": [{"text": "不早起", "kind": "soft"}]}
    late_valid = json.dumps(
        {"city": "北京", "days": [{"day": 1, "spots": [
            {"poi_id": "p1", "name": "A", "start": "10:00", "end": "12:00"},
            {"poi_id": "p2", "name": "B", "start": "12:30", "end": "14:00"},
        ]}]},
        ensure_ascii=False,
    )
    violation = json.dumps(
        {"violations": [{"type": "early_start", "severity": "high",
                         "evidence": "第1天 09:00 出发，与不早起冲突", "suggestion": "改到 10:00"}]},
        ensure_ascii=False,
    )
    chat = FakeChat([VALID, late_valid], [violation, '{"violations": []}'])
    result = await run_agent(request, POIS, config="g2c", chat_fn=chat, use_rag=False)
    assert result["status"] == "success"
    assert result["attempts"] == 2
    assert result["soft_violations"] == []


@pytest.mark.asyncio
async def test_no_soft_constraints_skips_semantic_critic() -> None:
    chat = FakeChat([VALID])
    result = await run_agent(REQUEST, POIS, config="g2c", chat_fn=chat, use_rag=False)
    assert result["status"] == "success"
    assert chat.calls == ["planner-v2-rag"]


def test_parse_violations_requires_evidence_and_caps_high() -> None:
    content = json.dumps(
        {"violations": [
            {"type": "early_start", "severity": "high", "evidence": "第1天 09:00"},
            {"type": "pacing", "severity": "high", "evidence": ""},
            {"type": "elderly", "severity": "high", "evidence": "第2天 3 个户外点"},
            {"type": "pacing", "severity": "high", "evidence": "第1天 4 个点"},
            {"type": "weather", "severity": "high", "evidence": "第2天 户外"},
            {"type": "meal", "severity": "low", "evidence": "第1天 无午餐"},
        ]},
        ensure_ascii=False,
    )
    violations = parse_violations(content)
    assert len([v for v in violations if v["severity"] == "high"]) <= 3
    assert all(v["evidence"] for v in violations)
    assert any(v["severity"] == "low" for v in violations)


def test_build_feedback_maps_types_to_hints() -> None:
    feedback = build_feedback(
        [{"check": "time_feasible", "error_type": "time_overrun", "detail": "day1"}],
        [{"type": "early_start", "evidence": "第1天 09:00"}],
    )
    assert any("time_overrun" in item for item in feedback)
    assert any("early_start" in item for item in feedback)


def test_signature_stable() -> None:
    assert signature([{"check": "time_feasible"}], [{"type": "early_start"}]) == signature(
        [{"check": "time_feasible"}], [{"type": "early_start"}]
    )


def test_rule_repair_removes_duplicates_and_overrun_spots() -> None:
    from app.orchestrator.replanner import apply_rule_repair

    poi_map = {poi["id"]: poi for poi in POIS}
    itinerary = {
        "city": "北京",
        "days": [{"day": 1, "spots": [{"poi_id": "p1"}, {"poi_id": "p1"}, {"poi_id": "p2"}, {"poi_id": "p1"}]}],
    }
    repaired, changed = apply_rule_repair(
        itinerary,
        [{"check": "time_feasible", "error_type": "time_overrun"}],
        REQUEST,
        poi_map,
        POIS,
    )
    assert changed is True
    assert len(repaired["days"][0]["spots"]) <= 2  # 去重 + 超时删点


def test_has_soft_constraints() -> None:
    assert has_soft_constraints({"constraints": [{"kind": "soft"}]}) is True
    assert has_soft_constraints({"group": "带老人"}) is True
    assert has_soft_constraints({"constraints": [{"kind": "hard"}]}) is False



@pytest.mark.asyncio
async def test_run_agent_injects_guide_hints() -> None:
    captured: dict[str, str] = {}

    class CapturingChat(FakeChat):
        async def __call__(self, system: str, user: str, prompt_version: str) -> dict:
            captured["system"] = system
            captured["user"] = user
            return await super().__call__(system, user, prompt_version)

    async def fake_retriever(query: str, city: str | None = None, top_k: int = 3):
        return [{"id": "g1", "text": "故宫周一闭馆，需提前预约", "metadata": {"city": "北京", "source": "beijing.md"}, "score": 0.9}]

    chat = CapturingChat([VALID])
    result = await run_agent(REQUEST, POIS, config="g2", chat_fn=chat, guide_retriever=fake_retriever)
    assert result["guide_hits"] == 1
    assert result["status"] == "success"
    assert "guide_hints" in captured["user"] or "攻略" in captured["system"]


def test_rule_repair_uses_full_cost_budget_model() -> None:
    from app.orchestrator.replanner import apply_rule_repair
    from app.utils.cost_model import fixed_cost

    poi_map = {poi["id"]: poi for poi in POIS}
    # 固定费用约 105（1天经济型餐饮80+市内交通25）；设置预算 120，剩余门票预算仅 15
    req = {**REQUEST, "budget_cny": fixed_cost(REQUEST) + 15}
    itinerary = {
        "city": "北京",
        "days": [{"day": 1, "spots": [{"poi_id": "p1", "name": "A"}, {"poi_id": "p2", "name": "B"}]}],
    }
    repaired, changed = apply_rule_repair(
        itinerary,
        [{"check": "budget_ok", "error_type": "budget_exceeded"}],
        req,
        poi_map,
        POIS,
    )
    assert changed is True
    remaining_ids = [spot["poi_id"] for spot in repaired["days"][0]["spots"]]
    assert remaining_ids == ["p2"]  # 删掉门票 60 的 p1，保留免费 p2


def test_rule_repair_does_not_wipe_itinerary_when_fixed_cost_exceeds_budget() -> None:
    from app.orchestrator.replanner import apply_rule_repair

    poi_map = {poi["id"]: poi for poi in POIS}
    req = {**REQUEST, "budget_cny": 10}  # 远低于固定费用
    itinerary = {
        "city": "北京",
        "days": [{"day": 1, "spots": [{"poi_id": "p2", "name": "B"}]}],
    }
    repaired, _ = apply_rule_repair(
        itinerary,
        [{"check": "budget_ok", "error_type": "budget_exceeded"}],
        req,
        poi_map,
        POIS,
    )
    assert len(repaired["days"][0]["spots"]) == 1
