"""Planner：用户请求 + 候选 POI（+ RAG 攻略提示）-> 行程 JSON（初始生成/带 feedback 重规划共用）。"""
from __future__ import annotations

import json

from app.llm.client import load_prompt
from app.tools.poi_search import compact
from app.utils.json_parse import parse_json_loose

PROMPT_VERSION = "planner-v2-rag"
MAX_CANDIDATES = 15
MAX_GUIDE_HINTS = 3


def _compact_guide_hints(guide_hints: list[dict] | None) -> list[dict]:
    hints = []
    for hit in (guide_hints or [])[:MAX_GUIDE_HINTS]:
        text = str(hit.get("text") or "").strip().replace("\n", " ")
        if not text:
            continue
        hints.append(
            {
                "text": text[:240],
                "source": (hit.get("metadata") or {}).get("source") or hit.get("source") or "",
                "score": hit.get("score"),
            }
        )
    return hints


def build_messages(
    request: dict,
    candidates: list[dict],
    feedback: list[str] | None = None,
    system_extra: str = "",
    guide_hints: list[dict] | None = None,
) -> tuple[str, str]:
    system = load_prompt("planner")
    if system_extra:
        system = system + "\n\n" + system_extra
    hints = _compact_guide_hints(guide_hints)
    if hints:
        system += (
            "\n\n参考攻略提示（来自 RAG 检索，可用于预约/闭馆/时间安排建议）：\n"
            "注意：攻略只是提示，poi_id 仍必须来自候选列表，不得违反硬约束。"
        )
    payload = {
        "request": request,
        "candidates": [compact(poi) for poi in candidates],
        "feedback": feedback or [],
    }
    if hints:
        payload["guide_hints"] = hints
    return system, json.dumps(payload, ensure_ascii=False)


def parse_itinerary(content: str) -> tuple[dict | None, str]:
    try:
        payload = parse_json_loose(content)
    except ValueError as exc:  # noqa: BLE001
        return None, f"invalid_json: {exc}"
    if not isinstance(payload, dict):
        return None, "schema: not an object"
    if not isinstance(payload.get("days"), list) or not payload["days"]:
        return None, "schema: missing days"
    return payload, ""


async def compose(
    request: dict,
    candidates: list[dict],
    *,
    chat_fn,
    feedback: list[str] | None = None,
    system_extra: str = "",
    prompt_version: str = PROMPT_VERSION,
    guide_hints: list[dict] | None = None,
) -> tuple[dict | None, str, dict]:
    """调用 LLM 生成行程；返回 (itinerary, error, llm_usage)。"""
    system, user = build_messages(request, candidates, feedback, system_extra, guide_hints)
    result = await chat_fn(system, user, prompt_version)
    itinerary, error = parse_itinerary(result["content"])
    return itinerary, error, result
