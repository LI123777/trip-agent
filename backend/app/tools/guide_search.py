"""攻略检索工具：包一层 RAG retriever（D9 实现）。"""
from __future__ import annotations

from app.tools.base import ToolResult, error


async def guide_search(query: str, city: str | None = None, top_k: int = 5) -> ToolResult:
    from app.rag.retriever import retrieve

    try:
        hits = await retrieve(query=query, city=city, top_k=top_k)
    except NotImplementedError:
        raise
    except Exception as exc:  # noqa: BLE001
        return error("upstream", str(exc))
    if not hits:
        return error("empty", "no guide hit")
    return ToolResult(ok=True, data=hits)
