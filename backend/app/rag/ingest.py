"""攻略 md -> chunk -> Chroma。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from app.config import DATA_DIR
from app.rag.embeddings import embed_texts
from app.rag.vector_store import ChromaStore

CHUNK_SIZE = 320
CHUNK_OVERLAP = 40
GUIDES_DIR = DATA_DIR / "guides"
CITY_BY_STEM = {"beijing": "北京", "chengdu": "成都", "general": "通用"}
META_PATH = GUIDES_DIR / "_meta.json"


def chunk_markdown(text: str, city: str, source: str, extra_metadata: dict | None = None) -> list[dict]:
    """优先按 `## ` 小节切块（攻略每节一个景点/主题），过长再按长度二次切。"""
    sections = [part.strip() for part in re.split(r"\n(?=## )", text.strip()) if part.strip()]
    chunks: list[str] = []
    for section in sections:
        if len(section) <= CHUNK_SIZE * 2:
            chunks.append(section)
            continue
        buffer = ""
        for paragraph in [part.strip() for part in section.split("\n\n") if part.strip()]:
            if len(buffer) + len(paragraph) > CHUNK_SIZE and buffer:
                chunks.append(buffer)
                buffer = buffer[-CHUNK_OVERLAP:]
            buffer = f"{buffer}\n{paragraph}" if buffer else paragraph
        if buffer:
            chunks.append(buffer)
    extra = dict(extra_metadata or {})
    return [
        {
            "id": f"{city}:{source}:{index}",
            "text": chunk,
            "metadata": {"city": city, "source": source, "chunk_id": index, **extra},
        }
        for index, chunk in enumerate(chunks)
    ]


def load_meta() -> dict:
    if not META_PATH.exists():
        return {}
    try:
        return json.loads(META_PATH.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def city_of_stem(stem: str) -> str:
    if stem.startswith("xhs_"):
        return stem[4:]
    if stem.startswith("local_"):
        return stem[6:]
    return CITY_BY_STEM.get(stem, stem)


def load_guide_chunks(guides_dir: Path | None = None) -> list[dict]:
    """读取 data/guides/*.md，返回所有 chunk（不做 embedding）。"""
    directory = Path(guides_dir or GUIDES_DIR)
    if not directory.exists():
        return []
    meta = load_meta()
    chunks: list[dict] = []
    for path in sorted(directory.glob("*.md")):
        city = city_of_stem(path.stem)
        text = path.read_text(encoding="utf-8")
        extra = meta.get(path.name) or {}
        chunks.extend(chunk_markdown(text, city=city, source=path.name, extra_metadata=extra))
    return chunks


async def ingest_guides(guides_dir: Path | None = None) -> int:
    """读 data/guides/*.md -> chunk -> embed -> Chroma。返回写入 chunk 数。"""
    chunks = load_guide_chunks(guides_dir)
    if not chunks:
        return 0
    embeddings = await embed_texts([chunk["text"] for chunk in chunks])
    ChromaStore().upsert(
        ids=[chunk["id"] for chunk in chunks],
        embeddings=embeddings,
        documents=[chunk["text"] for chunk in chunks],
        metadatas=[chunk["metadata"] for chunk in chunks],
    )
    return len(chunks)
