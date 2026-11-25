"""检索：向量 top-k + 城市过滤 + BM25-lite 混合 + 去重。

- 有 embedding key + Chroma 时：向量召回；
- 否则（或向量失败）：对 guides 做轻量词法检索（中文按字/二元组匹配）作为降级；
- 两路结果合并去重后按分数排序。
"""
from __future__ import annotations

import asyncio
import logging
import re

from app.config import settings
from app.rag.embeddings import embed_texts
from app.rag.ingest import load_guide_chunks
from app.rag.vector_store import ChromaStore

VECTOR_WEIGHT = 0.6
LEXICAL_WEIGHT = 0.4
logger = logging.getLogger(__name__)
_TOKEN_CACHE: dict[tuple[str, int], set[str]] = {}


def _tokenize(text: str) -> set[str]:
    lowered = text.lower()
    tokens = set(re.findall(r"[a-z0-9]+", lowered))
    cjk = [char for char in lowered if "\u4e00" <= char <= "\u9fff"]
    tokens.update(cjk)
    tokens.update(cjk[index] + cjk[index + 1] for index in range(len(cjk) - 1))
    return tokens


def _chunk_tokens(chunk: dict) -> set[str]:
    text = chunk["text"]
    key = (str(chunk.get("id") or ""), len(text))
    tokens = _TOKEN_CACHE.get(key)
    if tokens is None:
        tokens = _tokenize(text)
        _TOKEN_CACHE[key] = tokens
    return tokens


def lexical_search(query: str, city: str | None = None, top_k: int = 8) -> list[dict]:
    query_tokens = _tokenize(query)
    if not query_tokens:
        return []
    scored = []
    for chunk in load_guide_chunks():
        metadata = chunk.get("metadata") or {}
        if city and metadata.get("city") != city:
            continue
        chunk_tokens = _chunk_tokens(chunk)
        overlap = len(query_tokens & chunk_tokens)
        if overlap == 0:
            continue
        score = overlap / len(query_tokens)
        scored.append(
            {
                "id": chunk["id"],
                "text": chunk["text"],
                "metadata": metadata,
                "score": round(score, 4),
                "source": "lexical",
            }
        )
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:top_k]


async def vector_search(query: str, city: str | None = None, top_k: int = 8) -> list[dict]:
    if not settings.embedding_api_key:
        return []
    embedding = (await embed_texts([query]))[0]
    store = ChromaStore()
    where = {"city": city} if city else None
    result = await asyncio.to_thread(store.query, embedding=embedding, where=where, top_k=top_k)
    ids = (result.get("ids") or [[]])[0]
    documents = (result.get("documents") or [[]])[0]
    metadatas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]
    hits = []
    for index, chunk_id in enumerate(ids):
        distance = distances[index] if index < len(distances) else 1.0
        hits.append(
            {
                "id": chunk_id,
                "text": documents[index] if index < len(documents) else "",
                "metadata": metadatas[index] if index < len(metadatas) else {},
                "score": round(max(0.0, 1.0 - float(distance)), 4),
                "source": "vector",
            }
        )
    return hits


async def retrieve(query: str, city: str | None = None, top_k: int = 5) -> list[dict]:
    vector_hits: list[dict] = []
    try:
        vector_hits = await vector_search(query=query, city=city, top_k=top_k * 2)
    except Exception as exc:  # noqa: BLE001  向量不可用时降级
        logger.warning("vector search failed, fallback to lexical: %s", exc)
        vector_hits = []
    lexical_hits = await asyncio.to_thread(lexical_search, query=query, city=city, top_k=top_k * 2)

    merged: dict[str, dict] = {}
    for hit in vector_hits:
        merged[hit["id"]] = {**hit, "score": VECTOR_WEIGHT * hit["score"], "sources": ["vector"]}
    for hit in lexical_hits:
        existing = merged.get(hit["id"])
        if existing:
            existing["score"] = round(existing["score"] + LEXICAL_WEIGHT * hit["score"], 4)
            existing["sources"].append("lexical")
        else:
            merged[hit["id"]] = {**hit, "score": round(LEXICAL_WEIGHT * hit["score"], 4), "sources": ["lexical"]}

    hits = sorted(merged.values(), key=lambda item: item["score"], reverse=True)
    if not hits and city and city != "通用":
        # 新城市没有专属攻略时，回退到通用建议（仍带攻略提示，不至于空卡片）
        return await retrieve(query, city="通用", top_k=top_k)
    return hits[:top_k]
