# -*- coding: utf-8 -*-
"""CLI：离线校验 RAG 攻略语料、元数据、检索扩展规则与评测集断言一致性。"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from app.rag.ingest import load_guide_chunks  # noqa: E402
from app.rag.knowledge_validation import validate_knowledge_base  # noqa: E402


def main() -> int:
    errors = validate_knowledge_base()
    chunks = load_guide_chunks(filter_boilerplate=True)
    cities = {str((c.get("metadata") or {}).get("city") or "") for c in chunks}
    if errors:
        print(f"[FAIL] 知识库一致性校验发现 {len(errors)} 个问题：")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(f"[PASS] 知识库一致性校验通过：{len(chunks)} 个去噪正文块，覆盖 {len(cities)} 个城市/通用分类，0 处漂移。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
