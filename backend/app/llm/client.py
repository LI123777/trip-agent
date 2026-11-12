"""LLM 客户端：OpenAI 兼容（默认智谱 GLM，可切 DeepSeek）+ JSON 模式 + 重试。"""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass

from openai import AsyncOpenAI

from app.config import settings


@dataclass
class LLMResult:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMClient:
    def __init__(self, model: str | None = None) -> None:
        if not settings.llm_api_key:
            raise RuntimeError("LLM_API_KEY 未配置（.env）")
        self.model = model or settings.model_name
        self.base_url = settings.llm_base_url
        self.client = AsyncOpenAI(
            api_key=settings.llm_api_key,
            base_url=self.base_url,
        )

    async def chat(
        self,
        *,
        system: str,
        user: str,
        temperature: float = 0.2,
        json_mode: bool = False,
        thinking: str | None = None,
        max_retries: int = 2,
    ) -> LLMResult:
        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                payload: dict = {
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": temperature,
                }
                # thinking 是 DeepSeek 特有参数；GLM 等其它服务不传
                if "deepseek" in self.base_url.lower() and (thinking or settings.thinking_mode):
                    payload["extra_body"] = {"thinking": {"type": thinking or settings.thinking_mode}}
                if json_mode:
                    payload["response_format"] = {"type": "json_object"}
                response = await self.client.chat.completions.create(**payload)
                usage = response.usage
                return LLMResult(
                    content=response.choices[0].message.content or "",
                    prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                    completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
                )
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                await asyncio.sleep(1.5 ** attempt)
        raise RuntimeError(f"LLM 调用失败（已重试 {max_retries} 次）：{last_error}")

    async def chat_json(self, *, system: str, user: str, **kwargs) -> tuple[dict, LLMResult]:
        result = await self.chat(system=system, user=user, json_mode=True, **kwargs)
        return json.loads(result.content), result

    async def chat_tools(
        self,
        *,
        messages: list[dict],
        tools: list[dict],
        temperature: float = 0.1,
        max_retries: int = 2,
    ) -> dict:
        """原生 function calling（OpenAI 兼容）。返回 content/tool_calls/usage。"""
        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                started = time.time()
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    tools=tools,
                    tool_choice="auto",
                    temperature=temperature,
                )
                message = response.choices[0].message
                calls = []
                for call in message.tool_calls or []:
                    calls.append(
                        {
                            "id": call.id,
                            "name": call.function.name,
                            "arguments": call.function.arguments or "{}",
                        }
                    )
                usage = response.usage
                return {
                    "content": message.content or "",
                    "tool_calls": calls,
                    "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
                    "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
                    "latency_ms": int((time.time() - started) * 1000),
                }
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                await asyncio.sleep(1.5 ** attempt)
        raise RuntimeError(f"LLM tool calling 失败（已重试 {max_retries} 次）：{last_error}")

    async def chat_with_images(
        self,
        *,
        system: str,
        text: str,
        image_data_urls: list[str],
        json_mode: bool = False,
        temperature: float = 0.2,
        max_retries: int = 2,
    ) -> LLMResult:
        """多图输入（base64 data URL），用于截图 -> 结构化请求。

        图片只能放在 user message 的 content 数组里；模型默认用 settings.vision_model
        （GLM 用 glm-4v-flash，DeepSeek 原生视觉则留空走主模型）。
        """
        if not self.image_client_ready():
            raise RuntimeError("VISION_MODEL 未配置（截图 intake 需要视觉模型）")
        content: list[dict] = [{"type": "text", "text": text}]
        for url in image_data_urls:
            content.append({"type": "image_url", "image_url": {"url": url}})
        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                payload: dict = {
                    "model": settings.vision_model or self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": content},
                    ],
                    "temperature": temperature,
                }
                if json_mode:
                    payload["response_format"] = {"type": "json_object"}
                response = await self.client.chat.completions.create(**payload)
                usage = response.usage
                return LLMResult(
                    content=response.choices[0].message.content or "",
                    prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
                    completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
                )
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                await asyncio.sleep(1.5 ** attempt)
        raise RuntimeError(f"视觉模型调用失败（已重试 {max_retries} 次）：{last_error}")

    def image_client_ready(self) -> bool:
        return bool(settings.vision_model)


def load_prompt(name: str) -> str:
    """读取 app/llm/prompts/<name>.md。"""
    path = settings.prompts_dir / f"{name}.md" if hasattr(settings, "prompts_dir") else None
    if path is None:
        from app.config import PROMPTS_DIR

        path = PROMPTS_DIR / f"{name}.md"
    return path.read_text(encoding="utf-8")
