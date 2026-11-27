"""Embedding 客户端：SiliconFlow bge-m3（OpenAI 兼容）或智谱 embedding-3。

注意：DeepSeek 没有 embedding 接口，Chroma 必须另配 embedding 服务商。
"""
from __future__ import annotations

import time

from openai import AsyncOpenAI

from app.config import settings
from app.core.telemetry import record_stage_usage


class EmbeddingClient:
    def __init__(self) -> None:
        if not settings.embedding_api_key:
            raise RuntimeError("EMBEDDING_API_KEY 未配置（DeepSeek 无 embedding 接口）")
        self.model = settings.embedding_model
        self.client = AsyncOpenAI(api_key=settings.embedding_api_key, base_url=settings.embedding_base_url)

    async def embed(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            t0 = time.perf_counter()
            response = await self.client.embeddings.create(model=self.model, input=batch)
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            usage = getattr(response, "usage", None)
            prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0) if usage is not None else 0
            total_tokens = int(getattr(usage, "total_tokens", 0) or prompt_tokens) if usage is not None else prompt_tokens
            record_stage_usage(
                "rag_embedding",
                prompt_tokens=prompt_tokens,
                total_tokens=total_tokens,
                calls=1,
                latency_ms=elapsed_ms,
            )
            vectors.extend(item.embedding for item in response.data)
        return vectors


async def embed_texts(texts: list[str]) -> list[list[float]]:
    return await EmbeddingClient().embed(texts)
