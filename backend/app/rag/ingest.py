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
_CHUNKS_CACHE: dict[str, tuple[tuple, list[dict]]] = {}


BOILERPLATE_SECTIONS = ("参考来源", "参考链接", "免责声明")


def _extract_section_title(section: str) -> str:
    first_line = section.splitlines()[0].strip() if section else ""
    if first_line.startswith("##"):
        return first_line.lstrip("#").strip()
    if first_line.startswith("#"):
        return first_line.lstrip("#").strip()
    return ""


def _is_boilerplate_section(section: str, has_h2_sections: bool) -> bool:
    stripped = section.strip()
    if not stripped:
        return True
    first_line = stripped.splitlines()[0].strip()
    # 纯文档头（# 标题 + > 说明，无 ## 正文小节）
    if has_h2_sections and not first_line.startswith("## "):
        return True
    title = _extract_section_title(stripped)
    if any(marker in title for marker in BOILERPLATE_SECTIONS):
        return True
    return False


def chunk_markdown(
    text: str,
    city: str,
    source: str,
    extra_metadata: dict | None = None,
    *,
    filter_boilerplate: bool = True,
) -> list[dict]:
    """优先按 `## ` 小节切块（过滤纯头/参考来源噪声块并保留 section 元数据），过长再按长度二次切。"""
    sections = [part.strip() for part in re.split(r"\n(?=## )", text.strip()) if part.strip()]
    has_h2 = any(part.startswith("## ") for part in sections)
    chunks: list[tuple[str, str]] = []
    for section in sections:
        if filter_boilerplate and _is_boilerplate_section(section, has_h2):
            continue
        title = _extract_section_title(section)
        if len(section) <= CHUNK_SIZE * 2:
            chunks.append((section, title))
            continue
        buffer = ""
        for paragraph in [part.strip() for part in section.split("\n\n") if part.strip()]:
            if len(buffer) + len(paragraph) > CHUNK_SIZE and buffer:
                chunks.append((buffer, title))
                buffer = buffer[-CHUNK_OVERLAP:]
            buffer = f"{buffer}\n{paragraph}" if buffer else paragraph
        if buffer:
            chunks.append((buffer, title))
    extra = dict(extra_metadata or {})
    return [
        {
            "id": f"{city}:{source}:{index}",
            "text": chunk_text,
            "metadata": {"city": city, "source": source, "chunk_id": index, "section": section_title, **extra},
        }
        for index, (chunk_text, section_title) in enumerate(chunks)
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


def _dir_signature(directory: Path) -> tuple:
    entries: list[tuple[str, int, int]] = []
    for path in sorted(directory.glob("*.md")):
        stat = path.stat()
        entries.append((path.name, stat.st_mtime_ns, stat.st_size))
    meta_file = directory / "_meta.json"
    if meta_file.exists():
        stat = meta_file.stat()
        entries.append(("_meta.json", stat.st_mtime_ns, stat.st_size))
    return tuple(entries)


def clear_chunks_cache() -> None:
    _CHUNKS_CACHE.clear()


def load_guide_chunks(guides_dir: Path | None = None, *, filter_boilerplate: bool = True) -> list[dict]:
    """读取 data/guides/*.md，返回所有 chunk（带按文件签名失效的内存缓存）。"""
    directory = Path(guides_dir or GUIDES_DIR)
    if not directory.exists():
        return []
    cache_key = f"{directory.resolve()}|filter={int(filter_boilerplate)}"
    signature = _dir_signature(directory)
    cached = _CHUNKS_CACHE.get(cache_key)
    if cached is not None and cached[0] == signature:
        return cached[1]
    meta_path = directory / "_meta.json"
    meta: dict = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError:
            meta = {}
    chunks: list[dict] = []
    for path in sorted(directory.glob("*.md")):
        city = city_of_stem(path.stem)
        text = path.read_text(encoding="utf-8")
        extra = meta.get(path.name) or {}
        chunks.extend(
            chunk_markdown(
                text,
                city=city,
                source=path.name,
                extra_metadata=extra,
                filter_boilerplate=filter_boilerplate,
            )
        )
    _CHUNKS_CACHE[cache_key] = (signature, chunks)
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
