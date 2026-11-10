# -*- coding: utf-8 -*-
"""连通性自检：DeepSeek（JSON/视觉）、高德 POI、和风天气、Embedding、Redis。

用法（在 conda 环境 trip-agent 中）：
    conda activate trip-agent
    cd D:\agent_program\trip-agent
    python scripts/check_services.py
"""
from __future__ import annotations

import asyncio
import base64
import io
import os
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
BACKEND = PROJECT / "backend"
ENV_FILE = PROJECT / ".env"

sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ENV_FILE, override=True)

RESULTS: list[tuple[str, bool, str]] = []


def report(name: str, ok: bool, detail: str) -> None:
    RESULTS.append((name, ok, detail))
    print(("PASS" if ok else "FAIL"), "|", name, "|", detail)


def skip(name: str, reason: str) -> None:
    RESULTS.append((name, True, "SKIP: " + reason))
    print("SKIP", "|", name, "|", reason)


async def check_llm_json() -> None:
    from app.llm.client import LLMClient

    started = time.time()
    try:
        data, result = await LLMClient().chat_json(
            system="你是测试助手，只输出 JSON。",
            user='返回 JSON：{"ok": true, "city": "北京", "days": 3}',
        )
        report(
            "llm_json",
            data.get("ok") is True,
            f"{data} | {time.time() - started:.2f}s | tokens in={result.prompt_tokens} out={result.completion_tokens}",
        )
    except Exception as exc:  # noqa: BLE001
        report("llm_json", False, f"{type(exc).__name__}: {exc}")


async def check_llm_vision() -> None:
    vision_model = os.getenv("VISION_MODEL", "")
    if not vision_model:
        skip("llm_vision", "VISION_MODEL 未配置（截图 intake 阶段再启用）")
        return
    started = time.time()
    try:
        from PIL import Image, ImageDraw
        from openai import AsyncOpenAI

        image = Image.new("RGB", (720, 260), "white")
        draw = ImageDraw.Draw(image)
        draw.text((24, 40), "Trip request:", fill="black")
        draw.text((24, 100), "Beijing, 3 days, budget 2500 CNY", fill="black")
        draw.text((24, 160), "constraint: no early start", fill="black")
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        data_url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()

        client = AsyncOpenAI(
            api_key=os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY", ""),
            base_url=os.getenv("LLM_BASE_URL") or os.getenv("DEEPSEEK_BASE_URL", "https://open.bigmodel.cn/api/paas/v4"),
        )
        response = await client.chat.completions.create(
            model=vision_model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": '读取图片里的旅行需求，只输出 JSON：{"city": "...", "days": 3, "budget_cny": 2500, "constraint": "..."}',
                        },
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
            temperature=0.2,
        )
        content = (response.choices[0].message.content or "").replace("\n", " ")
        ok = ("Beijing" in content or "北京" in content) and "2500" in content and "3" in content
        report("llm_vision", ok, f"{time.time() - started:.2f}s | {content[:180]}")
    except Exception as exc:  # noqa: BLE001
        report("llm_vision", False, f"{type(exc).__name__}: {exc}")


async def check_amap() -> None:
    try:
        import requests

        started = time.time()
        response = requests.get(
            "https://restapi.amap.com/v5/place/text",
            params={"key": os.getenv("AMAP_API_KEY", ""), "keywords": "故宫", "page_size": 3},
            timeout=10,
        )
        body = response.json()
        pois = body.get("pois") or []
        names = [poi.get("name") for poi in pois[:3]]
        report(
            "amap_poi",
            body.get("status") == "1" and bool(pois),
            f"api status={body.get('status')} pois={len(pois)} names={names} {time.time() - started:.2f}s",
        )
    except Exception as exc:  # noqa: BLE001
        report("amap_poi", False, f"{type(exc).__name__}: {exc}")


async def check_qweather() -> None:
    try:
        from app.tools.weather import get_weather

        started = time.time()
        result = await get_weather("北京")
        if not result.ok:
            report("qweather", False, str(result.error))
            return
        days = result.data.get("days") or []
        first = days[0] if days else {}
        report(
            "qweather",
            bool(days),
            f"days={len(days)} first={first.get('condition')} "
            f"{first.get('temp_min')}~{first.get('temp_max')}C "
            f"attributions={result.data.get('attributions')} {time.time() - started:.2f}s",
        )
    except Exception as exc:  # noqa: BLE001
        report("qweather", False, f"{type(exc).__name__}: {exc}")


async def check_embedding() -> None:
    try:
        from openai import AsyncOpenAI

        started = time.time()
        client = AsyncOpenAI(
            api_key=os.getenv("EMBEDDING_API_KEY", ""),
            base_url=os.getenv("EMBEDDING_BASE_URL", "https://api.siliconflow.cn/v1"),
        )
        response = await client.embeddings.create(
            model=os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3"),
            input=["北京三日游，预算 2500"],
        )
        report("embedding", len(response.data[0].embedding) > 0, f"dim={len(response.data[0].embedding)} {time.time() - started:.2f}s")
    except Exception as exc:  # noqa: BLE001
        report("embedding", False, f"{type(exc).__name__}: {exc}")


async def check_redis() -> None:
    try:
        import redis.asyncio as redis

        client = redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))
        try:
            await asyncio.wait_for(client.ping(), timeout=3)
            report("redis", True, "PONG")
        except Exception as exc:  # noqa: BLE001
            report("redis", False, f"不可用（{type(exc).__name__}）— 缓存会自动降级，不影响主流程")
        finally:
            await client.aclose()
    except Exception as exc:  # noqa: BLE001
        report("redis", False, f"{type(exc).__name__}: {exc}")


async def main() -> None:
    from app.config import settings

    print("=" * 72)
    print("model =", settings.model_name, "| thinking =", settings.thinking_mode)
    print("=" * 72)
    for check in (check_llm_json, check_llm_vision, check_amap, check_qweather, check_embedding, check_redis):
        await check()

    print("=" * 72)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print(f"结果: {passed}/{len(RESULTS)} 通过")
    for name, ok, _ in RESULTS:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")


if __name__ == "__main__":
    asyncio.run(main())
