"""Cross-Encoder Reranker 客户端（双级缓存 Redis + 内存 LRU，超时/无 Key 无感降级）。"""
from __future__ import annotations

from collections import OrderedDict
import hashlib
import logging
import os
import time

import httpx

from app.config import settings
from app.core.telemetry import record_stage_usage
from app.services.stats_service import cache_service

logger = logging.getLogger(__name__)

RERANK_CACHE_TTL_SEC = 6 * 3600
RERANK_MEM_CACHE_MAX = 256

_MEM_CACHE: OrderedDict[str, list[dict]] = OrderedDict()
_CACHE_STATS = {"hits": 0, "misses": 0, "mem_hits": 0, "redis_hits": 0}


def rerank_enabled() -> bool:
    """判断是否启用精排开关且已配置 RERANK_API_KEY。"""
    raw = os.getenv("RERANK_ENABLED", "1" if settings.rerank_enabled else "0").lower()
    if raw in ("0", "false", "no", "off"):
        return False
    api_key = os.getenv("RERANK_API_KEY") or settings.rerank_api_key
    return bool(api_key)


def rerank_cache_key(query: str, hits: list[dict], model: str) -> str:
    """稳定 SHA-256 缓存键（绑定模型名 + 标准化 query + 候选 ID 序列）。"""
    normalized = " ".join(str(query or "").strip().lower().split())
    candidate_ids = [str(item.get("id") or idx) for idx, item in enumerate(hits)]
    raw = f"{model}|{normalized}|{'|'.join(candidate_ids)}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]
    return f"trip:rerank:{digest}"


def clear_rerank_cache() -> None:
    """清空内存缓存与统计计数（供测试与冷启动对比使用）。"""
    _MEM_CACHE.clear()
    for key in _CACHE_STATS:
        _CACHE_STATS[key] = 0


def rerank_cache_stats() -> dict[str, int | float]:
    """返回精排双级缓存（L1 内存 / L2 Redis）的命中次数、未命中次数与命中率快照。"""
    total = _CACHE_STATS["hits"] + _CACHE_STATS["misses"]
    hit_rate = round(_CACHE_STATS["hits"] / total, 4) if total else 0.0
    return {**_CACHE_STATS, "total": total, "hit_rate": hit_rate}


def _mem_get(key: str) -> list[dict] | None:
    """读取 L1 进程内 LRU 精排缓存并将命中键移至最近使用端。"""
    cached = _MEM_CACHE.get(key)
    if cached is not None:
        _MEM_CACHE.move_to_end(key)
    return cached


def _mem_set(key: str, value: list[dict]) -> None:
    """写入 L1 进程内 LRU 精排缓存，超容量上限时淘汰最久未用项。"""
    _MEM_CACHE[key] = value
    _MEM_CACHE.move_to_end(key)
    while len(_MEM_CACHE) > RERANK_MEM_CACHE_MAX:
        _MEM_CACHE.popitem(last=False)


def _apply_cached_scores(
    hits: list[dict],
    scored_entries: list[dict],
    *,
    top_k: int,
) -> list[dict]:
    """将全量缓存的精排分重新映射回当前候选列表并按分降序切片，使同一缓存可复用于不同 top_k。"""
    by_id = {str(item.get("id") or idx): item for idx, item in enumerate(hits)}
    out: list[dict] = []
    for entry in scored_entries:
        cid = str(entry.get("id") or "")
        orig = by_id.get(cid)
        if orig is None:
            continue
        score = round(float(entry.get("score", orig.get("score", 0.0))), 4)
        out.append(
            {
                **orig,
                "rrf_score": orig.get("score"),
                "rerank_score": score,
                "score": score,
                "reranked": True,
                "rerank_cached": True,
            }
        )
    out.sort(key=lambda item: item["score"], reverse=True)
    return out[:top_k]


def _build_rerank_request(base_url: str, model: str, query: str, documents: list[str]) -> tuple[str, dict]:
    """按服务商构造 Rerank URL 与请求体（兼容百炼 qwen3-rerank / gte-rerank 与 SiliconFlow /rerank）。"""
    clean_base = base_url.rstrip("/")
    lower = clean_base.lower()
    if "dashscope" in lower or "aliyuncs.com" in lower:
        if model.lower().startswith("gte-rerank"):
            root = clean_base.split("/compatible-")[0].split("/api/")[0]
            url = f"{root}/api/v1/services/rerank/text-rerank/text-rerank"
            payload = {
                "model": model,
                "input": {"query": query, "documents": documents},
                "parameters": {"top_n": len(documents), "return_documents": False},
            }
            return url, payload
        if clean_base.endswith("/reranks"):
            url = clean_base
        elif "/compatible-mode/v1" in lower:
            url = clean_base[: lower.index("/compatible-mode/v1")] + "/compatible-api/v1/reranks"
        elif "/compatible-api/v1" in lower:
            url = f"{clean_base}/reranks"
        else:
            url = f"{clean_base}/compatible-api/v1/reranks"
        payload = {
            "model": model,
            "query": query,
            "documents": documents,
            "top_n": len(documents),
            "return_documents": False,
        }
        return url, payload
    return f"{clean_base}/rerank", {
        "model": model,
        "query": query,
        "documents": documents,
        "top_n": len(documents),
    }


def _extract_official_rerank_tokens(body: dict) -> tuple[int, int]:
    """仅提取接口官方返回的 usage token，无字段则返回 (0, 0) 不估算。"""
    usage = body.get("usage") or (body.get("meta") or {}).get("tokens") or {}
    if not isinstance(usage, dict):
        return 0, 0
    prompt = int(usage.get("prompt_tokens") or usage.get("input_tokens") or usage.get("search_units") or 0)
    total = int(usage.get("total_tokens") or prompt)
    return prompt, total


async def rerank_hits(
    query: str,
    hits: list[dict],
    *,
    top_k: int = 5,
    timeout: float = 6.0,
    use_cache: bool = True,
) -> list[dict]:
    """对召回候选做 Cross-Encoder 精排；支持 Redis+LRU 双级缓存，异常时平滑降级返回原序。"""
    if not hits:
        return []
    if len(hits) == 1 or not rerank_enabled():
        return [{**item, "reranked": False, "rerank_cached": False} for item in hits[:top_k]]

    started = time.perf_counter()
    api_key = os.getenv("RERANK_API_KEY") or settings.rerank_api_key
    base_url = (os.getenv("RERANK_BASE_URL") or settings.rerank_base_url).rstrip("/")
    model = os.getenv("RERANK_MODEL") or settings.rerank_model
    cache_key = rerank_cache_key(query, hits, model)

    if use_cache:
        mem_entries = _mem_get(cache_key)
        if mem_entries is not None:
            restored = _apply_cached_scores(hits, mem_entries, top_k=top_k)
            if restored:
                _CACHE_STATS["hits"] += 1
                _CACHE_STATS["mem_hits"] += 1
                record_stage_usage(
                    "rag_rerank",
                    calls=1,
                    cache_hits=1,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                )
                return restored
        try:
            redis_entries = await cache_service.get_json(cache_key)
        except Exception:  # noqa: BLE001
            redis_entries = None
        if isinstance(redis_entries, list) and redis_entries:
            restored = _apply_cached_scores(hits, redis_entries, top_k=top_k)
            if restored:
                _mem_set(cache_key, redis_entries)
                _CACHE_STATS["hits"] += 1
                _CACHE_STATS["redis_hits"] += 1
                record_stage_usage(
                    "rag_rerank",
                    calls=1,
                    cache_hits=1,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                )
                return restored
        _CACHE_STATS["misses"] += 1

    docs = [str(item.get("text") or "")[:1000] for item in hits]
    url, payload = _build_rerank_request(base_url, model, query, docs)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            body = response.json()
    except Exception as exc:  # noqa: BLE001  精排失败不影响主检索链路
        logger.warning("rerank failed, fallback to RRF order: %s", exc)
        record_stage_usage("rag_rerank", calls=1, latency_ms=int((time.perf_counter() - started) * 1000))
        return [{**item, "reranked": False, "rerank_cached": False} for item in hits[:top_k]]

    prompt_tok, total_tok = _extract_official_rerank_tokens(body if isinstance(body, dict) else {})
    record_stage_usage(
        "rag_rerank",
        prompt_tokens=prompt_tok,
        total_tokens=total_tok,
        calls=1,
        latency_ms=int((time.perf_counter() - started) * 1000),
    )

    raw_results = body.get("results") or (body.get("output") or {}).get("results") or body.get("data") or []
    if not isinstance(raw_results, list) or not raw_results:
        return [{**item, "reranked": False, "rerank_cached": False} for item in hits[:top_k]]

    reranked: list[dict] = []
    cache_entries: list[dict] = []
    seen_indices: set[int] = set()
    for entry in raw_results:
        if not isinstance(entry, dict):
            continue
        idx = entry.get("index")
        if not isinstance(idx, int) or not (0 <= idx < len(hits)) or idx in seen_indices:
            continue
        seen_indices.add(idx)
        raw_score = entry.get("relevance_score")
        if raw_score is None:
            raw_score = entry.get("score", hits[idx].get("score", 0.0))
        score = round(float(raw_score), 4)
        cid = str(hits[idx].get("id") or idx)
        cache_entries.append({"id": cid, "score": score})
        item = {
            **hits[idx],
            "rrf_score": hits[idx].get("score"),
            "rerank_score": score,
            "score": score,
            "reranked": True,
            "rerank_cached": False,
        }
        reranked.append(item)

    if not reranked:
        return [{**item, "reranked": False, "rerank_cached": False} for item in hits[:top_k]]

    reranked.sort(key=lambda item: item["score"], reverse=True)
    if use_cache and cache_entries:
        cache_entries.sort(key=lambda entry: entry["score"], reverse=True)
        _mem_set(cache_key, cache_entries)
        try:
            await cache_service.set_json(cache_key, cache_entries, ttl_seconds=RERANK_CACHE_TTL_SEC)
        except Exception:  # noqa: BLE001
            pass

    return reranked[:top_k]
