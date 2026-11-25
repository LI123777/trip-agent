"""RAG 检索与缓存服务单元测试（全离线，不调用外部 Embedding/Redis）。"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.rag import ingest, retriever
from app.services.guide_service import GuideService, guide_cache_key


def test_chunk_markdown_splits_sections_and_attaches_metadata() -> None:
    text = "## 故宫预约\n故宫需提前 7 天在小程序预约，周一闭馆。\n\n## 交通贴士\n建议地铁 1 号线天安门东站出站。"
    chunks = ingest.chunk_markdown(
        text,
        city="北京",
        source="xhs_北京.md",
        extra_metadata={"platform": "小红书"},
    )
    assert len(chunks) == 2
    assert chunks[0]["id"] == "北京:xhs_北京.md:0"
    assert chunks[0]["metadata"]["city"] == "北京"
    assert chunks[0]["metadata"]["platform"] == "小红书"
    assert "周一闭馆" in chunks[0]["text"]


def test_load_guide_chunks_uses_cache_and_invalidates_on_change(tmp_path: Path) -> None:
    ingest.clear_chunks_cache()
    guide_file = tmp_path / "xhs_测试城.md"
    guide_file.write_text("## 预约提示\n博物馆周一闭馆。", encoding="utf-8")

    first = ingest.load_guide_chunks(tmp_path)
    second = ingest.load_guide_chunks(tmp_path)
    assert first is second  # 命中进程内缓存
    assert len(first) == 1 and first[0]["metadata"]["city"] == "测试城"

    # 文件内容变化后自动失效并重载
    guide_file.write_text("## 预约提示\n博物馆周一闭馆。\n\n## 美食建议\n老街夜市很好吃。", encoding="utf-8")
    third = ingest.load_guide_chunks(tmp_path)
    assert third is not first
    assert len(third) == 2


def test_lexical_search_filters_by_city() -> None:
    hits = retriever.lexical_search("故宫 预约", city="北京", top_k=5)
    assert hits, "北京本地攻略应命中故宫相关片段"
    assert all((hit["metadata"] or {}).get("city") == "北京" for hit in hits)


@pytest.mark.asyncio
async def test_retrieve_falls_back_to_general_for_unknown_city(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail_vector(*args, **kwargs):
        raise RuntimeError("embedding unavailable")

    monkeypatch.setattr(retriever, "vector_search", fail_vector)
    hits = await retriever.retrieve("预约 避坑 天气", city="不存在的城市XYZ", top_k=3)
    assert hits, "无专属攻略城市应回退到通用指南"
    assert all((hit["metadata"] or {}).get("city") == "通用" for hit in hits)


@pytest.mark.asyncio
async def test_retrieve_degrades_gracefully_when_vector_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail_vector(*args, **kwargs):
        raise RuntimeError("chroma offline")

    monkeypatch.setattr(retriever, "vector_search", fail_vector)
    hits = await retriever.retrieve("故宫 预约", city="北京", top_k=3)
    assert hits
    assert all("lexical" in hit["sources"] for hit in hits)


def test_guide_cache_key_is_deterministic_sha256() -> None:
    expected = hashlib.sha256("故宫 预约".encode("utf-8")).hexdigest()[:16]
    assert guide_cache_key("  故宫 预约  ", "北京") == f"trip:guide:北京:{expected}"
    assert guide_cache_key("故宫 预约", None) == f"trip:guide:all:{expected}"


@pytest.mark.asyncio
async def test_guide_service_uses_deterministic_cache_key(monkeypatch: pytest.MonkeyPatch) -> None:
    seen_keys: list[str] = []

    class FakeCache:
        async def get_json(self, key: str):
            seen_keys.append(key)
            return None

        async def set_json(self, key: str, value, ttl_seconds: int):
            seen_keys.append(f"set:{key}")

    async def fake_retrieve(query: str, city: str | None = None, top_k: int = 5):
        return [{"id": "c1", "text": "tip", "metadata": {"city": city}, "score": 0.8}]

    import app.services.guide_service as module

    monkeypatch.setattr(module, "cache_service", FakeCache())
    monkeypatch.setattr(module, "retrieve", fake_retrieve)
    result = await GuideService().search("故宫 预约", city="北京")
    assert result["ok"] is True
    expected_key = guide_cache_key("故宫 预约", "北京")
    assert seen_keys == [expected_key, f"set:{expected_key}"]
