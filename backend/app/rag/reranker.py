"""Cross-Encoder Reranker 客户端（SiliconFlow / Jina / BGE 兼容 /rerank 接口，失败无感降级）。"""
from __future__ import annotations

import logging
import os

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


def rerank_enabled() -> bool:
    raw = os.getenv("RERANK_ENABLED", "1" if settings.rerank_enabled else "0").lower()
    if raw in ("0", "false", "no", "off"):
        return False
    api_key = os.getenv("RERANK_API_KEY") or settings.rerank_api_key
    return bool(api_key)


async def rerank_hits(
    query: str,
    hits: list[dict],
    *,
    top_k: int = 5,
    timeout: float = 6.0,
) -> list[dict]:
    """对召回候选做 Cross-Encoder 精排；无 Key / 关闭 / 超时 / 异常时平滑降级返回原序。"""
    if not hits:
        return []
    if len(hits) == 1 or not rerank_enabled():
        return [{**item, "reranked": False} for item in hits[:top_k]]

    api_key = os.getenv("RERANK_API_KEY") or settings.rerank_api_key
    base_url = (os.getenv("RERANK_BASE_URL") or settings.rerank_base_url).rstrip("/")
    model = os.getenv("RERANK_MODEL") or settings.rerank_model
    url = f"{base_url}/rerank"
    payload = {
        "model": model,
        "query": query,
        "documents": [str(item.get("text") or "")[:1000] for item in hits],
        "top_n": min(top_k, len(hits)),
    }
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
        return [{**item, "reranked": False} for item in hits[:top_k]]

    raw_results = body.get("results") or body.get("data") or []
    if not isinstance(raw_results, list) or not raw_results:
        return [{**item, "reranked": False} for item in hits[:top_k]]

    reranked: list[dict] = []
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
        item = {
            **hits[idx],
            "rrf_score": hits[idx].get("score"),
            "rerank_score": score,
            "score": score,
            "reranked": True,
        }
        reranked.append(item)

    if not reranked:
        return [{**item, "reranked": False} for item in hits[:top_k]]
    reranked.sort(key=lambda item: item["score"], reverse=True)
    return reranked[:top_k]
