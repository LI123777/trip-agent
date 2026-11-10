# -*- coding: utf-8 -*-
"""把小红书公开笔记摘要导入为攻略 md（非原文复制，附原链接用于溯源）。

数据源：backend/data/xhs_notes.json（人工整理的小红书笔记摘要 + 公开链接）
产出：
- backend/data/guides/xhs_{city}.md
- backend/data/guides/_meta.json（文件名 -> {platform, source_url, title, note}）

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/import_xhs_guides.py
然后：
    python backend/scripts/ingest_guides.py
"""
from __future__ import annotations

import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT / "backend" / "data"
NOTES_PATH = DATA_DIR / "xhs_notes.json"
GUIDES_DIR = DATA_DIR / "guides"
META_PATH = GUIDES_DIR / "_meta.json"


def build_markdown(city: str, entry: dict, notes: list[dict]) -> str:
    lines = [
        f"# {city} 攻略摘要（整理自小红书公开笔记，非原文）",
        "",
        "> 说明：以下为公开笔记要点的摘要/改写，便于 RAG 检索与行程提示；版权归原作者，链接仅供溯源。",
        "",
    ]
    for section in entry.get("sections") or []:
        lines.append(f"## {section['heading']}")
        lines.append("")
        for point in section.get("points") or []:
            lines.append(f"- {point}")
        lines.append("")
    lines.append("## 参考来源（小红书）")
    lines.append("")
    for note in notes:
        lines.append(f"- {note['title']}：{note['url']}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    if not NOTES_PATH.exists():
        print(f"缺少 {NOTES_PATH}")
        return 1
    payload = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
    GUIDES_DIR.mkdir(parents=True, exist_ok=True)
    meta: dict = {}
    if META_PATH.exists():
        try:
            meta = json.loads(META_PATH.read_text(encoding="utf-8"))
        except ValueError:
            meta = {}
    count = 0
    for entry in payload.get("cities") or []:
        city = entry["city"]
        notes = entry.get("notes") or []
        filename = f"xhs_{city}.md"
        (GUIDES_DIR / filename).write_text(build_markdown(city, entry, notes), encoding="utf-8")
        meta[filename] = {
            "platform": "小红书",
            "source_url": notes[0]["url"] if notes else "",
            "title": notes[0]["title"] if notes else "",
            "note": "公开笔记摘要整理，非原文",
        }
        count += 1
        print(f"写入 {filename}（{len(entry.get('sections') or [])} 节，{len(notes)} 条来源链接）")
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n共 {count} 个城市，meta -> {META_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
