"""Chroma 持久化向量库（线程安全按路径复用 PersistentClient，避免并发初始化 Rust 绑定竞争）。"""
from __future__ import annotations

import threading
from pathlib import Path

from app.config import settings

COLLECTION = "guides"

_CLIENT_LOCK = threading.Lock()
_CLIENTS: dict[str, object] = {}


class ChromaStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = str(Path(path or settings.chroma_dir).resolve())
        self._collection = None

    def _ensure(self):
        """懒加载并复用同路径 Chroma PersistentClient（以模块锁串行化初始化，避免并发 Rust 绑定竞争）。"""
        if self._collection is not None:
            return self._collection
        with _CLIENT_LOCK:
            client = _CLIENTS.get(self.path)
            if client is None:
                import chromadb

                client = chromadb.PersistentClient(path=self.path)
                _CLIENTS[self.path] = client
            self._collection = client.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
        return self._collection

    def reset(self) -> None:
        """删除整个 collection（重建索引用；避免直接删目录在 Windows 上被进程锁住）。"""
        with _CLIENT_LOCK:
            client = _CLIENTS.get(self.path)
            if client is None:
                import chromadb

                client = chromadb.PersistentClient(path=self.path)
                _CLIENTS[self.path] = client
            try:
                client.delete_collection(COLLECTION)
            except Exception:  # noqa: BLE001  集合不存在时忽略
                pass
            self._collection = None

    def upsert(self, ids: list[str], embeddings: list[list[float]], documents: list[str], metadatas: list[dict]) -> None:
        """幂等写入或更新攻略分块的向量、正文与城市元数据。"""
        self._ensure().upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)

    def query(self, embedding: list[float], where: dict | None = None, top_k: int = 8) -> dict:
        """按余弦距离检索最相近的 Top-K 攻略块，支持按 city 等元数据做硬隔离过滤。"""
        return self._ensure().query(query_embeddings=[embedding], n_results=top_k, where=where)
