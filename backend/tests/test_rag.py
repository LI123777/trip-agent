"""RAG 检索、RRF 融合、Rerank 降级、忠实度与缓存服务单元测试（全离线）。"""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from app.rag import ingest, reranker, retriever
from app.rag.faithfulness import evaluate_guide_grounding
from app.services.guide_service import GuideService, guide_cache_key


def test_chunk_markdown_splits_sections_and_filters_boilerplate() -> None:
    text = (
        "# 北京 攻略摘要\n\n> 说明：免责声明\n\n"
        "## 故宫预约\n故宫需提前 7 天在小程序预约，周一闭馆。\n\n"
        "## 交通贴士\n建议地铁 1 号线天安门东站出站。\n\n"
        "## 参考来源（小红书）\n- 某笔记：https://www.xiaohongshu.com/discovery/item/123"
    )
    cleaned = ingest.chunk_markdown(
        text,
        city="北京",
        source="xhs_北京.md",
        extra_metadata={"platform": "小红书"},
        filter_boilerplate=True,
    )
    assert len(cleaned) == 2
    assert cleaned[0]["id"] == "北京:xhs_北京.md:0"
    assert cleaned[0]["metadata"]["section"] == "故宫预约"
    assert cleaned[0]["metadata"]["platform"] == "小红书"
    assert all("参考来源" not in c["text"] for c in cleaned)

    raw = ingest.chunk_markdown(text, city="北京", source="xhs_北京.md", filter_boilerplate=False)
    assert len(raw) == 4


def test_load_guide_chunks_uses_cache_and_invalidates_on_change(tmp_path: Path) -> None:
    ingest.clear_chunks_cache()
    guide_file = tmp_path / "xhs_测试城.md"
    guide_file.write_text("## 预约提示\n博物馆周一闭馆。", encoding="utf-8")

    first = ingest.load_guide_chunks(tmp_path)
    second = ingest.load_guide_chunks(tmp_path)
    assert first is second
    assert len(first) == 1 and first[0]["metadata"]["city"] == "测试城"

    guide_file.write_text("## 预约提示\n博物馆周一闭馆。\n\n## 美食建议\n老街夜市很好吃。", encoding="utf-8")
    third = ingest.load_guide_chunks(tmp_path)
    assert third is not first
    assert len(third) == 2


def test_bm25_idf_and_city_filter() -> None:
    hits = retriever.bm25_search("故宫 预约 周一闭馆", city="北京", top_k=5)
    assert hits
    assert all((hit["metadata"] or {}).get("city") == "北京" for hit in hits)
    assert "预约" in hits[0]["text"]

    # 无城市过滤时依靠高 IDF 词精准定位对应城市
    cross = retriever.bm25_search("鼓浪屿 船票 厦门大学", city=None, top_k=3)
    assert cross and (cross[0]["metadata"] or {}).get("city") == "厦门"


def test_rrf_fuse_boosts_dual_recall() -> None:
    vec = [
        {"id": "c1", "text": "a", "metadata": {}, "score": 0.91},
        {"id": "c2", "text": "b", "metadata": {}, "score": 0.85},
    ]
    bm25 = [
        {"id": "c2", "text": "b", "metadata": {}, "score": 12.5},
        {"id": "c3", "text": "c", "metadata": {}, "score": 9.0},
    ]
    fused = retriever.rrf_fuse([("vector", vec, 1.0), ("bm25", bm25, 1.0)], k=60)
    assert fused[0]["id"] == "c2"
    assert set(fused[0]["sources"]) == {"vector", "bm25"}


@pytest.mark.asyncio
async def test_reranker_reorders_and_degrades_gracefully(monkeypatch: pytest.MonkeyPatch) -> None:
    hits = [
        {"id": "c1", "text": "普通路线说明", "score": 0.03},
        {"id": "c2", "text": "故宫提前7天实名预约且周一闭馆", "score": 0.02},
    ]
    monkeypatch.setenv("RERANK_ENABLED", "1")
    monkeypatch.setenv("RERANK_API_KEY", "test-key")

    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"results": [{"index": 1, "relevance_score": 0.96}, {"index": 0, "relevance_score": 0.12}]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return FakeResp()

    monkeypatch.setattr(reranker.httpx, "AsyncClient", FakeClient)
    reranker.clear_rerank_cache()
    out = await reranker.rerank_hits("故宫预约", hits, top_k=2)
    assert out[0]["id"] == "c2"
    assert out[0]["reranked"] is True
    assert out[0]["rerank_cached"] is False
    assert out[0]["rerank_score"] == 0.96

    # 模拟接口故障平滑降级（清空缓存确保真正走到网络降级分支）
    reranker.clear_rerank_cache()

    class BrokenClient(FakeClient):
        async def post(self, *args, **kwargs):
            raise RuntimeError("rerank timeout")

    monkeypatch.setattr(reranker.httpx, "AsyncClient", BrokenClient)
    fallback = await reranker.rerank_hits("故宫预约", hits, top_k=2)
    assert fallback[0]["id"] == "c1"
    assert fallback[0]["reranked"] is False


@pytest.mark.asyncio
async def test_retrieve_falls_back_to_general_for_unknown_city(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail_vector(*args, **kwargs):
        raise RuntimeError("embedding unavailable")

    monkeypatch.setenv("RERANK_ENABLED", "0")
    monkeypatch.setattr(retriever, "vector_search", fail_vector)
    hits = await retriever.retrieve("预约 避坑 天气", city="不存在的城市XYZ", top_k=3)
    assert hits
    assert all((hit["metadata"] or {}).get("city") == "通用" for hit in hits)


@pytest.mark.asyncio
async def test_retrieve_degrades_gracefully_when_vector_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fail_vector(*args, **kwargs):
        raise RuntimeError("chroma offline")

    monkeypatch.setenv("RERANK_ENABLED", "0")
    monkeypatch.setattr(retriever, "vector_search", fail_vector)
    hits = await retriever.retrieve("故宫 预约", city="北京", top_k=3)
    assert hits
    assert all("bm25" in hit["sources"] for hit in hits)


def test_evaluate_guide_grounding_detects_monday_conflict() -> None:
    itinerary = {
        "city": "北京",
        "days": [{"day": 1, "spots": [{"poi_id": "p1", "name": "故宫博物院", "category": "museum"}]}],
    }
    guides = [{"text": "多数博物馆周一闭馆，故宫需提前 7 天预约。", "metadata": {"city": "北京"}}]
    # 2026-11-30 是周一
    report = evaluate_guide_grounding(itinerary, guides, request={"city": "北京", "dates": "2026-11-30"})
    assert report["matched_guides"] == 1
    assert report["conflict_warnings"]
    assert report["grounding_score"] < 0.8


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


def test_rule_rewrite_query_expands_domain_terms_and_deduplicates() -> None:
    from app.rag.query_rewrite import rule_rewrite_query

    rw = rule_rewrite_query("带娃下雨去北京故宫怎么玩", city="北京")
    assert rw["method"] == "rule"
    assert "亲子" in rw["rewritten"]
    assert "室内备选" in rw["rewritten"]
    assert "实名预约" in rw["rewritten"]

    noop = rule_rewrite_query("普通散步", city="不存在的城市")
    assert noop["method"] == "noop"
    assert noop["rewritten"] == "普通散步"

    # 无 city 过滤的跨城查询不得注入高频全局扩展词，防止 Query Expansion Drift 引发跨城污染
    cross = rule_rewrite_query("布达拉宫 大昭寺 西藏牦牛博物馆", city=None)
    assert cross["method"] == "noop"
    assert "实名预约" not in cross["rewritten"]


@pytest.mark.asyncio
async def test_reranker_cache_hits_and_avoids_duplicate_http_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    hits = [
        {"id": "c1", "text": "普通路线", "score": 0.03},
        {"id": "c2", "text": "故宫实名预约与周一闭馆", "score": 0.02},
    ]
    monkeypatch.setenv("RERANK_ENABLED", "1")
    monkeypatch.setenv("RERANK_API_KEY", "test-key")
    reranker.clear_rerank_cache()

    calls = {"count": 0}

    class CountingResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"results": [{"index": 1, "relevance_score": 0.94}, {"index": 0, "relevance_score": 0.15}]}

    class CountingClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            calls["count"] += 1
            return CountingResp()

    monkeypatch.setattr(reranker.httpx, "AsyncClient", CountingClient)
    first = await reranker.rerank_hits("故宫 预约", hits, top_k=2)
    second = await reranker.rerank_hits("  故宫   预约 ", hits, top_k=2)

    assert calls["count"] == 1
    assert first[0]["id"] == "c2" and first[0]["rerank_cached"] is False
    assert second[0]["id"] == "c2" and second[0]["rerank_cached"] is True
    stats = reranker.rerank_cache_stats()
    assert stats["hits"] == 1 and stats["misses"] == 1


def test_knowledge_base_consistency_gate_passes() -> None:
    from app.rag.knowledge_validation import validate_knowledge_base

    errors = validate_knowledge_base()
    assert errors == [], f"知识库一致性校验失败: {errors}"


def test_rag_eval_separates_cross_city_pollution_metric() -> None:
    import importlib.util

    script_path = Path(__file__).resolve().parents[1] / "scripts" / "evaluate_rag.py"
    spec = importlib.util.spec_from_file_location("evaluate_rag_mod", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    item = {"expected_city": "西安", "relevant_sections": ["预约与闭馆"], "relevant_keywords": ["兵马俑"]}
    sample_hits = [
        {"id": "1", "text": "## 预约与闭馆\n兵马俑需提前预约", "metadata": {"city": "西安", "section": "预约与闭馆"}},
        {"id": "2", "text": "## 预约与闭馆\n故宫需提前预约", "metadata": {"city": "北京", "section": "预约与闭馆"}},
        {"id": "3", "text": "# 西安 攻略\n免责声明", "metadata": {"city": "西安", "section": "西安 攻略"}},
    ]
    metrics = mod.compute_query_metrics(sample_hits, item, top_k=3)
    assert metrics["top1"] == 1.0
    assert abs(metrics["cross_city_pollution"] - 1 / 3) < 1e-3
    assert abs(metrics["boilerplate_rate"] - 1 / 3) < 1e-3
    assert abs(metrics["noise_rate"] - 2 / 3) < 1e-3


@pytest.mark.asyncio
async def test_usage_tracker_captures_rag_rewrite_and_rerank_stages(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.telemetry import track_usage
    from app.rag.query_rewrite import rewrite_query

    hits = [
        {"id": "c1", "text": "路线", "score": 0.03},
        {"id": "c2", "text": "故宫实名预约", "score": 0.02},
    ]
    monkeypatch.setenv("RERANK_ENABLED", "1")
    monkeypatch.setenv("RERANK_API_KEY", "test-key")
    reranker.clear_rerank_cache()

    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": [{"index": 1, "relevance_score": 0.91}, {"index": 0, "relevance_score": 0.1}],
                "usage": {"prompt_tokens": 55, "total_tokens": 55},
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return FakeResp()

    monkeypatch.setattr(reranker.httpx, "AsyncClient", FakeClient)

    with track_usage() as tracker:
        await rewrite_query("带娃去北京故宫", city="北京", use_llm=False)
        await reranker.rerank_hits("故宫预约", hits, top_k=2)
        await reranker.rerank_hits("故宫预约", hits, top_k=2)

    stages = tracker.to_stages_dict()
    assert stages["query_rewrite"]["calls"] == 1
    assert stages["rag_rerank"]["calls"] == 2
    assert stages["rag_rerank"]["cache_hits"] == 1
    assert stages["rag_rerank"]["prompt_tokens"] == 55
    assert tracker.totals() == (55, 0, 55)


def test_dashscope_embedding_batch_cap_and_rerank_endpoints(monkeypatch) -> None:
    from app.config import Settings
    from app.rag import embeddings as emb_mod
    from app.rag import reranker

    bailian = Settings(
        embedding_api_key="test-key",
        embedding_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        embedding_model="text-embedding-v4",
    )
    monkeypatch.setattr(emb_mod, "settings", bailian)
    cli = emb_mod.EmbeddingClient()
    assert cli._effective_batch_size(32) == 10
    assert cli._effective_batch_size(5) == 5

    url_qwen, payload_qwen = reranker._build_rerank_request(
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "qwen3-rerank",
        "故宫预约",
        ["doc1", "doc2"],
    )
    assert url_qwen == "https://dashscope.aliyuncs.com/compatible-api/v1/reranks"
    assert payload_qwen["model"] == "qwen3-rerank"
    assert payload_qwen["documents"] == ["doc1", "doc2"]

    url_gte, payload_gte = reranker._build_rerank_request(
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "gte-rerank-v2",
        "故宫预约",
        ["doc1"],
    )
    assert url_gte == "https://dashscope.aliyuncs.com/api/v1/services/rerank/text-rerank/text-rerank"
    assert payload_gte["input"]["query"] == "故宫预约"

    url_sf, payload_sf = reranker._build_rerank_request(
        "https://api.siliconflow.cn/v1",
        "BAAI/bge-reranker-v2-m3",
        "故宫预约",
        ["doc1"],
    )
    assert url_sf == "https://api.siliconflow.cn/v1/rerank"
    assert payload_sf["top_n"] == 1
