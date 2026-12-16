"""RAG 查询改写：版本化确定性规则扩展 + 可选 LLM 改写（超时/无 Key 无感降级）。"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from app.config import DATA_DIR, settings
from app.core.telemetry import record_stage_usage

logger = logging.getLogger(__name__)
RULES_PATH = DATA_DIR / "guides" / "retrieval_rules.json"
MAX_ADDED_TERMS = 6

_RULES_CACHE: dict[str, tuple[tuple[int, int], dict]] = {}


def clear_rules_cache() -> None:
    """清空检索规则内存缓存，供测试或规则热重载后强制刷新。"""
    _RULES_CACHE.clear()


def load_retrieval_rules(path: Path | None = None) -> dict:
    """加载版本化检索扩展规则（按 mtime/size 缓存；缺失或损坏时安全回退空规则）。"""
    target = Path(path or RULES_PATH)
    if not target.exists():
        return {"version": "empty", "global_rules": [], "cities": {}}
    stat = target.stat()
    sig = (stat.st_mtime_ns, stat.st_size)
    key = str(target.resolve())
    cached = _RULES_CACHE.get(key)
    if cached is not None and cached[0] == sig:
        return cached[1]
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("retrieval_rules root must be JSON object")
    except (OSError, ValueError) as exc:
        logger.warning("failed to load retrieval rules %s: %s", target, exc)
        return {"version": "fallback", "global_rules": [], "cities": {}}
    _RULES_CACHE[key] = (sig, data)
    return data


def _iter_valid_rules(items: object) -> list[dict[str, list[str]]]:
    """防御式校验并清洗规则条目，过滤非字符串/空触发词或空扩展词等非法配置。"""
    if not isinstance(items, list):
        return []
    valid: list[dict[str, list[str]]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        triggers = item.get("triggers")
        keywords = item.get("keywords")
        if (
            isinstance(triggers, list)
            and isinstance(keywords, list)
            and triggers
            and keywords
            and all(isinstance(t, str) and t.strip() for t in triggers)
            and all(isinstance(k, str) and k.strip() for k in keywords)
        ):
            valid.append(
                {
                    "triggers": [t.strip() for t in triggers],
                    "keywords": [k.strip() for k in keywords],
                }
            )
    return valid


def rule_rewrite_query(
    query: str,
    city: str | None = None,
    *,
    rules_path: Path | None = None,
) -> dict:
    """零延迟确定性规则改写：识别旅行口语意图并补充攻略核心检索词（不破坏原词）。"""
    raw = " ".join(str(query or "").split())
    if not raw:
        return {"original": "", "rewritten": "", "method": "noop", "added_terms": []}

    config = load_retrieval_rules(rules_path)
    cities_cfg = config.get("cities") if isinstance(config.get("cities"), dict) else {}
    candidate_rules: list[dict[str, list[str]]] = []

    if city:
        # 仅在已做城市隔离过滤时启用全局意图扩展词，避免无 city 跨城检索时高频词引发查询漂移（Query Drift）
        candidate_rules.extend(_iter_valid_rules(config.get("global_rules")))
        if city in cities_cfg:
            candidate_rules.extend(_iter_valid_rules((cities_cfg.get(city) or {}).get("rules")))
    else:
        # 跨城无显式 city 过滤时，仅在 query 明确提到某城名时追加该城专属词
        for cfg_city, cfg_body in cities_cfg.items():
            if isinstance(cfg_city, str) and cfg_city in raw:
                candidate_rules.extend(_iter_valid_rules((cfg_body or {}).get("rules")))

    lowered = raw.lower()
    added: list[str] = []
    for rule in candidate_rules:
        if any(trigger.lower() in lowered for trigger in rule["triggers"]):
            for kw in rule["keywords"]:
                if kw.lower() not in lowered and kw not in added:
                    added.append(kw)
                    if len(added) >= MAX_ADDED_TERMS:
                        break
        if len(added) >= MAX_ADDED_TERMS:
            break

    if not added:
        return {"original": raw, "rewritten": raw, "method": "noop", "added_terms": []}
    rewritten = f"{raw} {' '.join(added)}"
    return {"original": raw, "rewritten": rewritten, "method": "rule", "added_terms": added}


def llm_rewrite_enabled() -> bool:
    """检查是否开启 RAG_LLM_REWRITE 且配置了可用的 LLM Key。"""
    raw = os.getenv("RAG_LLM_REWRITE", "1" if settings.rag_llm_rewrite else "0").lower()
    if raw not in ("1", "true", "yes", "on"):
        return False
    return bool(os.getenv("LLM_API_KEY") or settings.llm_api_key)


async def rewrite_query(
    query: str,
    city: str | None = None,
    *,
    use_llm: bool | None = None,
    rules_path: Path | None = None,
) -> dict:
    """统一查询改写入口：默认走确定性规则改写；开启 RAG_LLM_REWRITE 时优先尝试 LLM，失败平滑回退。"""
    started = time.perf_counter()
    rule_result = rule_rewrite_query(query, city=city, rules_path=rules_path)
    want_llm = llm_rewrite_enabled() if use_llm is None else (use_llm and bool(settings.llm_api_key))
    if not want_llm or not rule_result["original"]:
        if rule_result["original"]:
            record_stage_usage(
                "query_rewrite",
                calls=1,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        return rule_result

    try:
        from app.llm.client import LLMClient

        client = LLMClient()
        system_prompt = (
            "你是旅行攻略 RAG 检索改写器。将用户口语需求改写成 4-8 个空格分隔的中文检索关键词"
            "（保留原城市与核心实体，只输出关键词，不输出解释或标点）。"
        )
        user_prompt = f"城市：{city or '未指定'}\n需求：{rule_result['original']}"
        resp = await client.chat(
            system=system_prompt,
            user=user_prompt,
            temperature=0.0,
            thinking="disabled",
        )
        record_stage_usage(
            "query_rewrite",
            prompt_tokens=int(resp.prompt_tokens or 0),
            completion_tokens=int(resp.completion_tokens or 0),
            calls=1,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        text = " ".join(str(resp.content or "").strip().split())
        if text and len(text) <= 120:
            return {
                "original": rule_result["original"],
                "rewritten": text,
                "method": "llm",
                "added_terms": [tok for tok in text.split() if tok not in rule_result["original"]],
            }
    except Exception as exc:  # noqa: BLE001
        logger.warning("llm query rewrite failed, fallback to rule rewrite: %s", exc)
        record_stage_usage(
            "query_rewrite",
            calls=1,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
    return rule_result
