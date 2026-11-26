"""Embedding 客户端：SiliconFlow bge-m3（OpenAI 兼容）或智谱 embedding-3。

注意：DeepSeek 没有 embedding 接口，Chroma 必须另配 embedding 服务商。
"""
from __future__ import annotations

from openai import AsyncOpenAI

from app.config import settings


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
            response = await self.client.embeddings.create(model=self.model, input=batch)
            vectors.extend(item.embedding for item in response.data)
        return vectors


async def embed_texts(texts: list[str]) -> list[list[float]]:
    return await EmbeddingClient().embed(texts)
