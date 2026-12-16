"""检索管线：Okapi BM25 内存倒排索引 + Chroma 向量召回 + RRF 排名融合 + Cross-Encoder Rerank。

- 默认 `mode="hybrid_rerank"`：向量 Top-2k + Okapi BM25 Top-2k -> RRF(k=60) 融合 -> Cross-Encoder 精排 Top-k；
- 无 Embedding Key / Chroma 时平滑降级 BM25；无 Rerank Key 或超时时平滑降级 RRF；
- 支持显式 `mode`（legacy_lexical / bm25 / vector / hybrid_rrf / hybrid_rerank）供检索消融评测使用。
"""
from __future__ import annotations

import asyncio
from collections import Counter
import logging
import math
import re

from app.config import settings
from app.rag.embeddings import embed_texts
from app.rag.ingest import load_guide_chunks
from app.rag.query_rewrite import rewrite_query
from app.rag.reranker import rerank_hits
from app.rag.vector_store import ChromaStore

RRF_K = 60
BM25_K1 = 1.5
BM25_B = 0.75
logger = logging.getLogger(__name__)


def _tokenize_list(text: str) -> list[str]:
    """保留词频的分词：英文数字词 + 中文单字 + 中文二元组。"""
    lowered = text.lower()
    tokens = re.findall(r"[a-z0-9]+", lowered)
    cjk = [char for char in lowered if "\u4e00" <= char <= "\u9fff"]
    tokens.extend(cjk)
    tokens.extend(cjk[index] + cjk[index + 1] for index in range(len(cjk) - 1))
    return tokens


def _tokenize(text: str) -> set[str]:
    """返回去重后的中英混合分词集合（供旧版词重叠基线计算交集）。"""
    return set(_tokenize_list(text))


class _BM25Index:
    """纯 Python 精确 Okapi BM25 内存索引（k1=1.5, b=0.75）。"""

    def __init__(self, chunks: list[dict], *, k1: float = BM25_K1, b: float = BM25_B) -> None:
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.doc_count = len(chunks)
        self.doc_tfs: list[Counter[str]] = []
        self.doc_lens: list[int] = []
        df: Counter[str] = Counter()

        for chunk in chunks:
            tokens = _tokenize_list(chunk["text"])
            tf = Counter(tokens)
            self.doc_tfs.append(tf)
            self.doc_lens.append(len(tokens))
            for term in tf:
                df[term] += 1

        self.avgdl = (sum(self.doc_lens) / self.doc_count) if self.doc_count else 1.0
        self.idf: dict[str, float] = {
            term: math.log((self.doc_count - freq + 0.5) / (freq + 0.5) + 1.0)
            for term, freq in df.items()
        }

    def search(self, query: str, *, city: str | None = None, top_k: int = 8) -> list[dict]:
        """执行 Okapi BM25 词法打分：先按 city 元数据硬过滤，再累加词项 Lucene-IDF 得分取 Top-K。"""
        query_terms = _tokenize_list(query)
        if not query_terms or self.doc_count == 0:
            return []
        query_tf = Counter(query_terms)
        scored: list[dict] = []
        for idx, chunk in enumerate(self.chunks):
            metadata = chunk.get("metadata") or {}
            if city and metadata.get("city") != city:
                continue
            tf = self.doc_tfs[idx]
            dl = self.doc_lens[idx]
            score = 0.0
            for term, q_count in query_tf.items():
                freq = tf.get(term, 0)
                if freq <= 0:
                    continue
                idf = self.idf.get(term, 0.0)
                denom = freq + self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
                score += q_count * idf * (freq * (self.k1 + 1.0)) / denom
            if score <= 0:
                continue
            scored.append(
                {
                    "id": chunk["id"],
                    "text": chunk["text"],
                    "metadata": metadata,
                    "score": round(score, 4),
                    "bm25_score": round(score, 4),
                    "source": "bm25",
                }
            )
        scored.sort(key=lambda item: item["score"], reverse=True)
        return scored[:top_k]


_BM25_CACHE: tuple[int, int, _BM25Index] | None = None


def _get_bm25_index(chunks: list[dict]) -> _BM25Index:
    """按语料列表对象标识与长度缓存 BM25 内存倒排索引，避免每次检索重复分词建索引。"""
    global _BM25_CACHE
    cache_key = (id(chunks), len(chunks))
    if _BM25_CACHE is not None and _BM25_CACHE[0] == cache_key[0] and _BM25_CACHE[1] == cache_key[1]:
        return _BM25_CACHE[2]
    index = _BM25Index(chunks)
    _BM25_CACHE = (cache_key[0], cache_key[1], index)
    return index


def bm25_search(query: str, city: str | None = None, top_k: int = 8, *, chunks: list[dict] | None = None) -> list[dict]:
    """Okapi BM25 词法召回（带内存倒排索引缓存）。"""
    corpus = load_guide_chunks(filter_boilerplate=True) if chunks is None else chunks
    return _get_bm25_index(corpus).search(query, city=city, top_k=top_k)


def legacy_lexical_search(query: str, city: str | None = None, top_k: int = 8) -> list[dict]:
    """旧版无权重词重叠检索（保留作第 3 周消融基线，含未过滤噪声块）。"""
    query_tokens = _tokenize(query)
    if not query_tokens:
        return []
    scored = []
    for chunk in load_guide_chunks(filter_boilerplate=False):
        metadata = chunk.get("metadata") or {}
        if city and metadata.get("city") != city:
            continue
        chunk_tokens = _tokenize(chunk["text"])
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
                "source": "legacy_lexical",
            }
        )
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:top_k]


def rrf_fuse(
    ranked_lists: list[tuple[str, list[dict], float]],
    *,
    k: int = RRF_K,
) -> list[dict]:
    """Reciprocal Rank Fusion：消除向量余弦分与 BM25 无界分的尺度失配。"""
    merged: dict[str, dict] = {}
    for source_name, hits, weight in ranked_lists:
        for rank, hit in enumerate(hits, start=1):
            contribution = weight / (k + rank)
            chunk_id = hit["id"]
            existing = merged.get(chunk_id)
            if existing is None:
                entry = {
                    **hit,
                    "score": contribution,
                    "sources": [source_name],
                }
                if source_name == "vector":
                    entry["vector_score"] = hit.get("score")
                elif source_name in ("bm25", "lexical"):
                    entry["bm25_score"] = hit.get("score")
                merged[chunk_id] = entry
            else:
                existing["score"] += contribution
                if source_name not in existing["sources"]:
                    existing["sources"].append(source_name)
                if source_name == "vector":
                    existing["vector_score"] = hit.get("score")
                elif source_name in ("bm25", "lexical"):
                    existing["bm25_score"] = hit.get("score")

    fused = sorted(merged.values(), key=lambda item: item["score"], reverse=True)
    for item in fused:
        item["score"] = round(float(item["score"]), 6)
    return fused


async def vector_search(query: str, city: str | None = None, top_k: int = 8) -> list[dict]:
    """执行语义向量召回：计算查询向量并在线程池查 ChromaStore，将余弦距离转为 [0, 1] 相似度分。"""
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


async def retrieve(
    query: str,
    city: str | None = None,
    top_k: int = 5,
    *,
    mode: str = "hybrid_rerank",
    use_rerank: bool = True,
    use_rewrite: bool = True,
    use_rerank_cache: bool = True,
) -> list[dict]:
    """统一检索入口，支持查询改写、消融模式切换、Rerank 双级缓存与无专属城市攻略自动回退通用指南。"""
    recall_k = max(top_k * 2, 8)
    hits: list[dict] = []

    effective_query = query
    if use_rewrite and mode != "legacy_lexical":
        rw = await rewrite_query(query, city=city)
        effective_query = rw.get("rewritten") or query

    if mode == "legacy_lexical":
        hits = await asyncio.to_thread(legacy_lexical_search, query=query, city=city, top_k=top_k)
        hits = [{**item, "sources": ["legacy_lexical"]} for item in hits]
    elif mode == "bm25":
        hits = await asyncio.to_thread(bm25_search, query=effective_query, city=city, top_k=top_k)
        hits = [{**item, "sources": ["bm25"]} for item in hits]
    elif mode == "vector":
        try:
            hits = await vector_search(query=effective_query, city=city, top_k=top_k)
        except Exception as exc:  # noqa: BLE001
            logger.warning("vector search failed in vector mode: %s", exc)
            hits = []
        hits = [{**item, "sources": ["vector"]} for item in hits]
    else:
        vector_hits: list[dict] = []
        try:
            vector_hits = await vector_search(query=effective_query, city=city, top_k=recall_k)
        except Exception as exc:  # noqa: BLE001  向量不可用时平滑降级
            logger.warning("vector search failed, fallback to bm25: %s", exc)
            vector_hits = []
        bm25_hits = await asyncio.to_thread(bm25_search, query=effective_query, city=city, top_k=recall_k)
        hits = rrf_fuse(
            [
                ("vector", vector_hits, 1.2),
                ("bm25", bm25_hits, 1.0),
            ],
            k=RRF_K,
        )
        if mode == "hybrid_rerank" and use_rerank and hits:
            hits = await rerank_hits(effective_query, hits[:recall_k], top_k=top_k, use_cache=use_rerank_cache)
        else:
            hits = hits[:top_k]

    if not hits and city and city != "通用":
        return await retrieve(
            query,
            city="通用",
            top_k=top_k,
            mode=mode,
            use_rerank=use_rerank,
            use_rewrite=use_rewrite,
            use_rerank_cache=use_rerank_cache,
        )
    return hits[:top_k]
