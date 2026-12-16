"""LLM 客户端：OpenAI 兼容（默认 DeepSeek-V4.1-Flash-1017，支持原生视觉与思考模式）+ JSON 模式 + 重试。"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from openai import AsyncOpenAI

from app.config import settings
from app.utils.json_parse import parse_json_loose

NATIVE_VISION_HINTS = ("deepseek-v4", "deepseek-flash", "-vl", "4v", "vision", "omni")


def supports_native_vision(model_name: str) -> bool:
    """判断主模型是否原生支持多模态视觉输入（如 deepseek-v4.1-flash-1017 / deepseek-flash）。"""
    lower = (model_name or "").lower()
    return any(hint in lower for hint in NATIVE_VISION_HINTS)


@dataclass
class LLMResult:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMClient:
    def __init__(self, model: str | None = None) -> None:
        if not settings.llm_api_key:
            raise RuntimeError("LLM_API_KEY / DEEPSEEK_API_KEY 未配置（.env）")
        self.model = model or settings.model_name
        self.base_url = settings.llm_base_url
        self.client = AsyncOpenAI(
            api_key=settings.llm_api_key,
            base_url=self.base_url,
        )

    def _thinking_extra_body(self, thinking: str | None = None) -> dict | None:
        """按服务商生成思考模式开关：阿里云百炼用 enable_thinking，DeepSeek 官方用 thinking.type。"""
        base = self.base_url.lower()
        mode = (thinking if thinking is not None else settings.thinking_mode or "").strip().lower()
        if mode not in ("enabled", "disabled"):
            return None
        if "dashscope" in base or "aliyuncs.com" in base:
            return {"enable_thinking": mode == "enabled"}
        if "deepseek" in base:
            return {"thinking": {"type": mode}}
        return None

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
        """执行单轮文本/JSON 对话：自动附带服务商思考模式参数并按指数退避重试瞬时故障。"""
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
                extra_body = self._thinking_extra_body(thinking)
                if extra_body:
                    payload["extra_body"] = extra_body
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
        """以 JSON 模式调用对话接口并宽松解析返回对象，确保输出为 dict 类型。"""
        result = await self.chat(system=system, user=user, json_mode=True, **kwargs)
        parsed = parse_json_loose(result.content)
        if not isinstance(parsed, dict):
            raise ValueError("LLM JSON 输出不是对象")
        return parsed, result

    async def chat_tools(
        self,
        *,
        messages: list[dict],
        tools: list[dict],
        temperature: float = 0.1,
        thinking: str | None = None,
        max_retries: int = 2,
    ) -> dict:
        """原生 function calling（OpenAI 兼容）；支持 DeepSeek thinking 开关与 reasoning_content 回传。"""
        last_error: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                started = time.time()
                payload: dict = {
                    "model": self.model,
                    "messages": messages,
                    "tools": tools,
                    "tool_choice": "auto",
                    "temperature": temperature,
                }
                extra_body = self._thinking_extra_body(thinking)
                if extra_body:
                    payload["extra_body"] = extra_body
                response = await self.client.chat.completions.create(**payload)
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
                output: dict = {
                    "content": message.content or "",
                    "tool_calls": calls,
                    "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
                    "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
                    "latency_ms": int((time.time() - started) * 1000),
                }
                reasoning_content = getattr(message, "reasoning_content", None)
                if reasoning_content is not None:
                    output["reasoning_content"] = reasoning_content
                return output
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
        thinking: str | None = None,
        max_retries: int = 2,
    ) -> LLMResult:
        """多图输入（base64 data URL），用于截图 -> 结构化请求。

        DeepSeek-V4.1-Flash-1017 原生支持视觉，VISION_MODEL 留空时自动复用主模型；
        使用非原生视觉主模型（如 GLM-4-Flash）时需在 .env 单独配置 VISION_MODEL。
        """
        if not self.image_client_ready():
            raise RuntimeError("VISION_MODEL 未配置，且当前主模型不支持原生视觉")
        content: list[dict] = [{"type": "text", "text": text}]
        for url in image_data_urls:
            content.append({"type": "image_url", "image_url": {"url": url}})
        last_error: Exception | None = None
        target_model = settings.vision_model or self.model
        for attempt in range(max_retries + 1):
            try:
                payload: dict = {
                    "model": target_model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": content},
                    ],
                    "temperature": temperature,
                }
                extra_body = self._thinking_extra_body(thinking)
                if extra_body:
                    payload["extra_body"] = extra_body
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
        """判断当前环境是否具备视觉理解能力（已配独立视觉模型，或主模型原生支持多模态）。"""
        return bool(settings.vision_model or supports_native_vision(self.model))


def load_prompt(name: str) -> str:
    """读取 app/llm/prompts/<name>.md。"""
    path = settings.prompts_dir / f"{name}.md" if hasattr(settings, "prompts_dir") else None
    if path is None:
        from app.config import PROMPTS_DIR

        path = PROMPTS_DIR / f"{name}.md"
    return path.read_text(encoding="utf-8")
