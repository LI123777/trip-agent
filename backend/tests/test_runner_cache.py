import asyncio
from pathlib import Path

from app.eval.report import summarize
from app.eval.runner import _CachedToolChat, _run_g3_one, cache_key
from app.tools.poi_search import load_city_pois


def test_cache_key_changes_with_prompt_version() -> None:
    a = cache_key(model="m", prompt_version="v1", messages=[{"role": "user", "content": "hi"}], thinking="enabled")
    b = cache_key(model="m", prompt_version="v2", messages=[{"role": "user", "content": "hi"}], thinking="enabled")
    assert a != b


def test_cache_key_changes_with_thinking() -> None:
    a = cache_key(model="m", prompt_version="v1", messages=[], thinking="enabled")
    b = cache_key(model="m", prompt_version="v1", messages=[], thinking="disabled")
    assert a != b


def test_cached_tool_chat_reuses_disk_fixture(tmp_path: Path) -> None:
    class FakeLLM:
        model = "test-model"
        calls = 0

        async def chat_tools(self, *, messages, tools, temperature=0.1):
            self.calls += 1
            return {
                "content": "",
                "tool_calls": [{"id": "c1", "name": "optimize_schedule", "arguments": "{}"}],
                "prompt_tokens": 20,
                "completion_tokens": 10,
                "latency_ms": 5,
            }

    llm = FakeLLM()
    cached = _CachedToolChat(llm, tmp_path, prompt_version="hybrid-v1")  # type: ignore[arg-type]
    msgs = [{"role": "user", "content": "北京 2 天"}]
    tools = [{"function": {"name": "optimize_schedule"}}]

    r1 = asyncio.run(cached(msgs, tools))
    r2 = asyncio.run(cached(msgs, tools))
    assert r1["cache_hit"] is False
    assert r2["cache_hit"] is True
    assert llm.calls == 1
    assert cached.cache_hits == 1


def test_runner_g3_and_report_include_soft_eval_metrics() -> None:
    pois = load_city_pois("北京")
    item = {
        "id": "E003",
        "split": "dev",
        "request": {
            "city": "北京", "days": 2, "budget_cny": 3600, "hotel_level": "豪华型", "travelers": 1,
            "interests": ["历史", "自然"], "constraints": [{"text": "不早起", "kind": "soft"}],
        },
    }
    row = _run_g3_one(item, pois)
    assert row["status"] == "success"
    assert "soft_eval" in row and row["soft_eval"]["applicable"] == 1
    summary = summarize([row])
    cfg = summary["configs"]["g3"]
    assert cfg["soft_applicable"] == 1
    assert cfg["soft_rate"] is not None
