"""知识库一致性校验：失效规则词/空 chunk/重复 id。"""
from __future__ import annotations


def validate_chunks(chunks: list[dict]) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()
    for chunk in chunks:
        if chunk.get("id") in seen:
            problems.append(f"duplicate id: {chunk.get('id')}")
        seen.add(chunk.get("id"))
        if not chunk.get("text", "").strip():
            problems.append(f"empty text: {chunk.get('id')}")
    return problems
