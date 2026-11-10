# -*- coding: utf-8 -*-
"""构建攻略 RAG 索引：data/guides/*.md -> Chroma。

用法：
    cd D:\agent_program\trip-agent\backend
    python scripts/ingest_guides.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from app.config import settings  # noqa: E402
from app.rag.ingest import ingest_guides  # noqa: E402
from app.rag.vector_store import ChromaStore  # noqa: E402


async def main() -> int:
    # 用 Chroma API 删 collection（比直接删目录稳，Windows 下目录可能被进程锁住）
    ChromaStore().reset()
    count = await ingest_guides()
    print(f"已写入 {count} 个攻略 chunk 到 Chroma")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

