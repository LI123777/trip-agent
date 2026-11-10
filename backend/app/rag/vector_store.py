"""Chroma 持久化向量库。"""
from __future__ import annotations

from pathlib import Path

from app.config import settings

COLLECTION = "guides"


class ChromaStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = str(path or settings.chroma_dir)
        self._client = None
        self._collection = None

    def _ensure(self):
        if self._client is None:
            import chromadb

            self._client = chromadb.PersistentClient(path=self.path)
            self._collection = self._client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
        return self._collection

    def reset(self) -> None:
        """删除整个 collection（重建索引用；避免直接删目录在 Windows 上被进程锁住）。"""
        try:
            import chromadb

            client = chromadb.PersistentClient(path=self.path)
            try:
                client.delete_collection(COLLECTION)
            except Exception:  # noqa: BLE001  集合不存在时忽略
                pass
        finally:
            self._client = None
            self._collection = None

    def upsert(self, ids: list[str], embeddings: list[list[float]], documents: list[str], metadatas: list[dict]) -> None:
        self._ensure().upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)

    def query(self, embedding: list[float], where: dict | None = None, top_k: int = 8) -> dict:
        return self._ensure().query(query_embeddings=[embedding], n_results=top_k, where=where)
