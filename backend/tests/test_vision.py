"""V1 多模态 intake 测试（fake 视觉模型，不联网）。"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.intake.vision import build_request, extract_from_images, parse_extraction

VISION_TEST_DIR = Path(__file__).resolve().parents[1] / "results" / "_vision_test"

PAYLOAD = {
    "city": {"value": "北京", "evidence": "去北京玩", "confidence": 0.95},
    "days": {"value": 3, "evidence": "三天", "confidence": 0.9},
    "budget_cny": {"value": 2500, "evidence": "预算2500", "confidence": 0.9},
    "dates": {"value": "2026-11-15", "evidence": "11月15日", "confidence": 0.8},
    "interests": [{"value": "历史", "evidence": "想看故宫", "confidence": 0.9}],
    "constraints": [{"value": "不早起", "evidence": "不要早起", "confidence": 0.85}],
    "group": {"value": None, "evidence": "", "confidence": 0.0},
    "missing": [],
    "need_clarification": False,
}


def test_parse_extraction_ok() -> None:
    extraction, evidence, meta = parse_extraction(json.dumps(PAYLOAD, ensure_ascii=False))
    assert extraction["city"]["value"] == "北京"
    assert extraction["days"]["value"] == 3
    assert extraction["interests"][0]["value"] == "历史"
    assert evidence["city"] == "去北京玩"
    assert meta["need_clarification"] is False
    assert meta["missing"] == []


def test_parse_extraction_missing_city_needs_clarification() -> None:
    payload = {**PAYLOAD, "city": {"value": None, "evidence": "", "confidence": 0.0}, "missing": []}
    extraction, _, meta = parse_extraction(json.dumps(payload, ensure_ascii=False))
    assert "city" in meta["missing"]
    assert meta["need_clarification"] is True
    assert build_request(extraction) is None


def test_build_request_from_extraction() -> None:
    extraction, _, _ = parse_extraction(json.dumps(PAYLOAD, ensure_ascii=False))
    request = build_request(extraction)
    assert request is not None
    assert request.city == "北京"
    assert request.days == 3
    assert request.budget_cny == 2500
    assert request.interests == ["历史"]
    assert request.constraints[0].text == "不早起"


@pytest.mark.asyncio
async def test_extract_from_images_with_fake_vision() -> None:
    VISION_TEST_DIR.mkdir(parents=True, exist_ok=True)
    image = VISION_TEST_DIR / "request.png"
    image.write_bytes(b"fake-png-bytes")
    try:
        async def fake_vision(system: str, text: str, data_urls: list[str]):
            assert data_urls and data_urls[0].startswith("data:image/png;base64,")
            assert "抽取" in text
            return SimpleNamespace(content=json.dumps(PAYLOAD, ensure_ascii=False))

        result = await extract_from_images([image], vision_chat=fake_vision)
        assert result["request"]["city"] == "北京"
        assert result["meta"]["need_clarification"] is False
    finally:
        image.unlink(missing_ok=True)


@pytest.mark.asyncio
async def test_extract_from_images_requires_image() -> None:
    with pytest.raises(ValueError):
        await extract_from_images([])

def test_optional_missing_does_not_trigger_clarification() -> None:
    payload = {**PAYLOAD, "missing": ["dates", "group"]}
    _, _, meta = parse_extraction(json.dumps(payload, ensure_ascii=False))
    assert meta["need_clarification"] is False
    assert "dates" in meta["missing"]
    assert meta["required_missing"] == []
