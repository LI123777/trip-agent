"""V1 多模态受理：截图 -> 结构化 request（evidence/confidence/澄清）。"""
from __future__ import annotations

import base64
import json
from pathlib import Path

from app.llm.client import LLMClient, load_prompt
from app.models.schemas import Constraint, TravelRequest
from app.utils.json_parse import parse_json_loose

PROMPT_VERSION = "vision-intake-v1"
MIN_CONFIDENCE = 0.7
REQUIRED_FIELDS = ("city", "days", "budget_cny")
MIME_BY_SUFFIX = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def image_data_url(path: str | Path) -> str:
    file_path = Path(path)
    mime = MIME_BY_SUFFIX.get(file_path.suffix.lower(), "image/png")
    encoded = base64.b64encode(file_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _field(payload: dict, name: str) -> dict:
    item = payload.get(name)
    if not isinstance(item, dict):
        return {"value": None, "evidence": "", "confidence": 0.0}
    try:
        confidence = float(item.get("confidence") or 0.0)
    except (TypeError, ValueError):
        confidence = 0.0
    return {
        "value": item.get("value"),
        "evidence": str(item.get("evidence") or ""),
        "confidence": max(0.0, min(1.0, confidence)),
    }


def parse_extraction(content: str) -> tuple[dict, dict, dict]:
    """解析视觉模型输出，返回 (extraction, evidence, meta)。"""
    payload = parse_json_loose(content)
    if not isinstance(payload, dict):
        raise ValueError("vision output is not an object")
    extraction = {
        "city": _field(payload, "city"),
        "days": _field(payload, "days"),
        "budget_cny": _field(payload, "budget_cny"),
        "dates": _field(payload, "dates"),
        "group": _field(payload, "group"),
    }
    extraction["interests"] = [
        {
            "value": str(item.get("value") or ""),
            "evidence": str(item.get("evidence") or ""),
            "confidence": float(item.get("confidence") or 0.0),
        }
        for item in (payload.get("interests") or [])
        if isinstance(item, dict) and item.get("value")
    ]
    extraction["constraints"] = [
        {
            "value": str(item.get("value") or ""),
            "evidence": str(item.get("evidence") or ""),
            "confidence": float(item.get("confidence") or 0.0),
        }
        for item in (payload.get("constraints") or [])
        if isinstance(item, dict) and item.get("value")
    ]
    missing = [str(item) for item in (payload.get("missing") or []) if str(item).strip()]
    required_missing = [name for name in REQUIRED_FIELDS if extraction[name]["value"] is None]
    for name in required_missing:
        if name not in missing:
            missing.append(name)
    # 只有必填字段缺失/低置信度才触发澄清；dates/group 等可选字段缺失不算
    required_low = [
        name for name in REQUIRED_FIELDS
        if extraction[name]["value"] is not None and extraction[name]["confidence"] < MIN_CONFIDENCE
    ]
    low_confidence = [
        name
        for name, field in extraction.items()
        if isinstance(field, dict) and field.get("value") is not None and field.get("confidence", 0) < MIN_CONFIDENCE
    ]
    need_clarification = bool(required_missing) or bool(required_low)
    evidence = {
        name: field["evidence"]
        for name, field in extraction.items()
        if isinstance(field, dict) and field.get("evidence")
    }
    meta = {
        "need_clarification": need_clarification,
        "missing": missing,
        "required_missing": required_missing,
        "low_confidence": low_confidence,
        "prompt_version": PROMPT_VERSION,
    }
    return extraction, evidence, meta


def build_request(extraction: dict) -> TravelRequest | None:
    """把抽取结果转成 TravelRequest；城市/天数缺失时返回 None（不猜）。"""
    city = extraction["city"]["value"]
    days = extraction["days"]["value"]
    if not city or not days:
        return None
    budget = extraction["budget_cny"]["value"]
    interests = [item["value"] for item in extraction["interests"]]
    constraints = [Constraint(text=item["value"], kind="soft") for item in extraction["constraints"]]
    return TravelRequest(
        city=str(city),
        days=int(days),
        budget_cny=int(budget) if budget not in (None, "") else None,
        interests=interests,
        constraints=constraints,
        dates=str(extraction["dates"]["value"]) if extraction["dates"]["value"] else None,
        group=str(extraction["group"]["value"]) if extraction["group"]["value"] else None,
    )


async def extract_from_images(image_paths: list[str | Path], *, vision_chat=None) -> dict:
    """调用视觉模型抽取；vision_chat 可注入（测试用）。返回 request/evidence/meta/raw。"""
    if not image_paths:
        raise ValueError("no image provided")
    if vision_chat is None:
        client = LLMClient()
        async def vision_chat(system: str, text: str, data_urls: list[str]):  # noqa: F811
            result = await client.chat_with_images(
                system=system, text=text, image_data_urls=data_urls, json_mode=True, temperature=0.1
            )
            return result

    data_urls = [image_data_url(path) for path in image_paths]
    system = load_prompt("vision_intake")
    result = await vision_chat(system, "请从截图中抽取旅行需求，只输出 JSON。", data_urls)
    content = result.content if hasattr(result, "content") else str(result)
    extraction, evidence, meta = parse_extraction(content)
    request = build_request(extraction)
    return {
        "request": request.model_dump() if request else None,
        "evidence": evidence,
        "meta": meta,
        "extraction": extraction,
        "raw": content[:2000],
    }


async def extract_request(image_paths: list[str]) -> tuple[TravelRequest | None, dict, dict]:
    """兼容旧接口：返回 (request, evidence, meta)。"""
    payload = await extract_from_images(image_paths)
    request = TravelRequest(**payload["request"]) if payload.get("request") else None
    return request, payload["evidence"], payload["meta"]
