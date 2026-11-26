"""RAG 知识库离线一致性门禁：校验攻略文档、元数据、检索规则与评测集断言无漂移。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import DATA_DIR
from app.rag.ingest import GUIDES_DIR, city_of_stem, load_guide_chunks
from app.rag.query_rewrite import RULES_PATH

DEFAULT_EVAL_SET = DATA_DIR / "requests" / "rag_eval_set.jsonl"


def _validate_rule_list(rules: Any, label: str, text_pool: str, errors: list[str]) -> None:
    if not isinstance(rules, list) or not rules:
        errors.append(f"{label} 必须是非空规则列表")
        return
    for idx, rule in enumerate(rules, start=1):
        if not isinstance(rule, dict):
            errors.append(f"{label}[{idx}] 必须是对象")
            continue
        triggers = rule.get("triggers")
        keywords = rule.get("keywords")
        if not isinstance(triggers, list) or not triggers or not all(isinstance(t, str) and t.strip() for t in triggers):
            errors.append(f"{label}[{idx}].triggers 必须是非空字符串列表")
        if not isinstance(keywords, list) or not keywords or not all(isinstance(k, str) and k.strip() for k in keywords):
            errors.append(f"{label}[{idx}].keywords 必须是非空字符串列表")
            continue
        for kw in keywords:
            if kw.strip() not in text_pool:
                errors.append(f"{label}[{idx}] 扩展词未命中攻略正文：{kw}")


def validate_knowledge_base(
    *,
    guides_dir: Path | None = None,
    rules_path: Path | None = None,
    eval_set_path: Path | None = None,
) -> list[str]:
    """执行离线全量知识库一致性校验，返回错误消息列表（空列表表示全部通过）。"""
    errors: list[str] = []
    gdir = Path(guides_dir or GUIDES_DIR)
    rpath = Path(rules_path or RULES_PATH)
    epath = Path(eval_set_path or DEFAULT_EVAL_SET)

    if not gdir.exists():
        return [f"攻略目录不存在：{gdir}"]

    md_files = sorted(gdir.glob("*.md"))
    if not md_files:
        return [f"攻略目录无任何 .md 文件：{gdir}"]

    # 1) 攻略文件与 _meta.json 一致性
    md_names = {p.name for p in md_files}
    meta_file = gdir / "_meta.json"
    if meta_file.exists():
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            if not isinstance(meta, dict):
                errors.append("_meta.json 根节点必须是对象")
            else:
                for name in sorted(set(meta.keys()) - md_names):
                    errors.append(f"_meta.json 指向不存在的攻略文件：{name}")
        except ValueError as exc:
            errors.append(f"_meta.json 解析失败：{exc}")

    # 2) 去噪切块与城市文本聚合
    chunks = load_guide_chunks(gdir, filter_boilerplate=True)
    chunks_by_source: dict[str, list[dict]] = {}
    text_by_city: dict[str, str] = {}
    sections_by_city: dict[str, set[str]] = {}
    for chunk in chunks:
        meta = chunk.get("metadata") or {}
        city = str(meta.get("city") or "").strip()
        source = str(meta.get("source") or "").strip()
        if not city:
            errors.append(f"Chunk 缺少 city 元数据：{chunk.get('id')}")
            continue
        chunks_by_source.setdefault(source, []).append(chunk)
        text_by_city[city] = f"{text_by_city.get(city, '')}\n{chunk.get('text', '')}"
        sec = str(meta.get("section") or "").strip()
        if sec:
            sections_by_city.setdefault(city, set()).add(sec)

    for path in md_files:
        if not chunks_by_source.get(path.name):
            errors.append(f"攻略文件去噪后无有效正文 chunk：{path.name}")
        expected_city = city_of_stem(path.stem)
        if expected_city not in text_by_city:
            errors.append(f"攻略文件未产出对应城市正文：{path.name} -> {expected_city}")

    all_text = "\n".join(text_by_city.values())

    # 3) 检索改写规则一致性
    if rpath.exists():
        try:
            rules_cfg = json.loads(rpath.read_text(encoding="utf-8"))
        except ValueError as exc:
            errors.append(f"retrieval_rules.json 解析失败：{exc}")
            rules_cfg = None
        if isinstance(rules_cfg, dict):
            _validate_rule_list(rules_cfg.get("global_rules"), "global_rules", all_text, errors)
            cities_cfg = rules_cfg.get("cities")
            if not isinstance(cities_cfg, dict):
                errors.append("retrieval_rules.json.cities 必须是对象")
            else:
                for city, body in cities_cfg.items():
                    if city not in text_by_city:
                        errors.append(f"retrieval_rules.json 引用了无攻略城市：{city}")
                        continue
                    if not isinstance(body, dict):
                        errors.append(f"retrieval_rules.json.cities.{city} 必须是对象")
                        continue
                    _validate_rule_list(body.get("rules"), f"cities.{city}", text_by_city[city], errors)

    # 4) RAG 评测集断言一致性
    if epath.exists():
        lines = [line for line in epath.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not lines:
            errors.append(f"评测集为空：{epath}")
        for idx, line in enumerate(lines, start=1):
            try:
                item = json.loads(line)
            except ValueError as exc:
                errors.append(f"评测集第 {idx} 行 JSON 非法：{exc}")
                continue
            qid = str(item.get("id") or f"line-{idx}")
            expected_city = str(item.get("expected_city") or "").strip()
            if expected_city not in text_by_city:
                errors.append(f"评测样本 {qid} 引用了不存在的 expected_city：{expected_city}")
                continue
            city_text = text_by_city[expected_city]
            city_sections = sections_by_city.get(expected_city, set())
            rel_sections = item.get("relevant_sections") or []
            if rel_sections and not any(
                any(sec in real_sec for real_sec in city_sections) for sec in rel_sections
            ):
                errors.append(f"评测样本 {qid} 的 relevant_sections 在 {expected_city} 攻略中无匹配：{rel_sections}")
            for kw in item.get("relevant_keywords") or []:
                if kw not in city_text:
                    errors.append(f"评测样本 {qid} 的关键词未命中 {expected_city} 攻略：{kw}")

    return errors
