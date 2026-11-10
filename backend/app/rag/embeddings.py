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

    async def embed(self, texts: list[str]) -> list[list[float]]:
        response = await self.client.embeddings.create(model=self.model, input=texts)
        return [item.embedding for item in response.data]


async def embed_texts(texts: list[str]) -> list[list[float]]:
    return await EmbeddingClient().embed(texts)
