"""Embedding 客户端：默认阿里云百炼千问 text-embedding-v4（OpenAI 兼容，单批上限 10 条），兼容 SiliconFlow bge-m3。

注意：DeepSeek 没有 embedding 接口，Chroma 需配置支持 embedding 的服务商（如阿里云百炼 / SiliconFlow）。
"""
from __future__ import annotations

import time

from openai import AsyncOpenAI

from app.config import settings
from app.core.telemetry import record_stage_usage

DASHSCOPE_MAX_BATCH_SIZE = 10


class EmbeddingClient:
    def __init__(self) -> None:
        if not settings.embedding_api_key:
            raise RuntimeError("EMBEDDING_API_KEY 未配置（DeepSeek 无 embedding 接口）")
        self.model = settings.embedding_model
        self.base_url = settings.embedding_base_url
        self.client = AsyncOpenAI(api_key=settings.embedding_api_key, base_url=self.base_url)

    def _effective_batch_size(self, requested: int) -> int:
        """按服务商约束裁剪单批大小：阿里云百炼 text-embedding-v* 单批硬上限为 10 条，避免 HTTP 400。"""
        base = (self.base_url or "").lower()
        model = (self.model or "").lower()
        if "dashscope" in base or "aliyuncs.com" in base or model.startswith("text-embedding-v"):
            return max(1, min(requested, DASHSCOPE_MAX_BATCH_SIZE))
        return max(1, requested)

    async def embed(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        """分批生成文本向量并逐批上报 rag_embedding Token 与耗时指标到遥测上下文。"""
        vectors: list[list[float]] = []
        step = self._effective_batch_size(batch_size)
        for start in range(0, len(texts), step):
            batch = texts[start : start + step]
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
    """便捷入口：使用默认 EmbeddingClient 批量计算文本向量。"""
    return await EmbeddingClient().embed(texts)
