# -*- coding: utf-8 -*-
"""评测 Runner：并发、缓存（cache_key 含 model/prompt/thinking/seed）、manifest、断言与统计。

支持配置：
- g0     单次生成，不给 POI 列表（弱基线）
- g0plus 单次生成，注入候选 POI（强基线）
- g1     工具层（poi_search + weather + 交通矩阵）+ 断言只报告，带 JSONL trace

用法（conda activate trip-agent 后）：
    cd D:\agent_program\trip-agent\backend
    python -m app.eval.runner --configs g0 g0plus g1 --split all --concurrency 6 --requests data/requests/eval_set.jsonl
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.checks.independent import strict_time_feasible
from app.checks.itinerary import run_all as run_checks
from app.checks.soft_constraints import evaluate_soft_constraints
from app.config import FIXTURES_DIR, RESULTS_DIR, settings
from app.llm.client import LLMClient
from app.orchestrator.langgraph_agent import run_langgraph_agent
from app.orchestrator.loop import run_agent as run_agent_loop
from app.orchestrator.tool_agent import run_tool_agent
from app.optimizer.cpsat_scheduler import schedule as cpsat_schedule
from app.tools.poi_search import compact, load_city_pois, select_candidates
from app.tools.travel_time import travel_matrix
from app.tools.weather import get_weather
from app.trace import TraceWriter
from app.utils.json_parse import parse_json_loose

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

CONFIG_PROMPT_VERSION = {
    "g0": "g0-v1",
    "g0plus": "g0plus-v1",
    "g1": "g1-v3",
    "g2": "g2-v2-rag",
    "g2_norag": "g2-v2-norag",
    "g2c": "g2c-v2",
    "g3": "g3-cpsat-v2",
    "agent": "agent-v1",
    "hybrid": "hybrid-v1",
    "langgraph": "langgraph-v1",
}
ALL_CONFIGS = ("g0", "g0plus", "g1", "g2", "g2_norag", "g2c", "g3", "agent", "hybrid", "langgraph")
THINKING = "disabled"
TEMPERATURE = 0.1
MAX_CANDIDATES = 15
MAX_G1_CANDIDATES = 15


def prices_for(model: str) -> tuple[float, float]:
    """按模型返回 (输入元/百万 tokens, 输出元/百万 tokens) 的粗略价格。

    - DeepSeek-V4.1-Flash-1017 / deepseek-flash：空闲时段约 1 / 4 元（高峰约 2 倍）
    - GLM-4-Flash：免费（智谱官方定价）
    - 其它 GLM：按 0.5 / 1.0 粗估
    """
    name = (model or "").lower()
    if "glm-4-flash" in name:
        return 0.0, 0.0
    if name.startswith("glm"):
        return 0.5, 1.0
    if "deepseek" in name:
        return 1.0, 4.0
    return 1.0, 4.0

SCHEMA_HINT = (
    '输出 JSON：{"city": "...", "days": [{"day": 1, "spots": ['
    '{"poi_id": "...", "name": "...", "start": "09:00", "end": "11:00"}]}]}。'
    "每天 2-4 个景点，start/end 用 HH:MM，景点不重复。"
)
SYSTEM_G0 = "你是行程规划助手。只输出 JSON，不要输出解释。\n" + SCHEMA_HINT
SYSTEM_G0PLUS = (
    "你是行程规划助手。只输出 JSON，不要输出解释。\n"
    + SCHEMA_HINT
    + "\npoi_id 必须从用户给出的候选 POI 列表中选择，禁止编造。"
)
SYSTEM_G1 = (
    "你是行程规划助手。只输出 JSON，不要输出解释。\n"
    + SCHEMA_HINT
    + "\npoi_id 必须从候选 POI 列表中选择。你还会看到候选间交通时间与天气；"
    "每天安排 2-3 个景点，并利用交通时间避免一天内超时或绕路，景点不重复。"
)


def cache_key(*, model: str, prompt_version: str, messages: list[dict], thinking: str, seed: int | None = None) -> str:
    """计算评测响应的 SHA-256 缓存键（绑定模型/提示词版本/消息体/thinking 开关/seed，防换模型串缓存）。"""
    payload = json.dumps(
        {"model": model, "prompt_version": prompt_version, "messages": messages, "thinking": thinking, "seed": seed},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_requests(path: str | Path, split: str = "all") -> list[dict]:
    """从 JSONL 评测集加载请求样本，并按 split（all / dev / test）过滤。"""
    items = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    if split != "all":
        items = [item for item in items if item.get("split") == split]
    return items


class _CachedChat:
    """给 orchestrator 用的可缓存单次 LLM 调用（按 prompt_version 分桶）。"""

    def __init__(self, llm: LLMClient, cache_dir: Path, temperature: float = TEMPERATURE) -> None:
        self.llm = llm
        self.cache_dir = Path(cache_dir)
        self.temperature = temperature

    async def __call__(self, system: str, user: str, prompt_version: str) -> dict:
        """执行带本地文件缓存的单轮 JSON 对话：命中 fixtures 直接复放，未命中时调用 LLM 并落盘。"""
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        key = cache_key(model=self.llm.model, prompt_version=prompt_version, messages=messages, thinking=THINKING)
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            cached = json.loads(path.read_text(encoding="utf-8"))
            return {
                "content": cached["content"],
                "prompt_tokens": cached.get("prompt_tokens", 0),
                "completion_tokens": cached.get("completion_tokens", 0),
                "latency_ms": int(cached.get("latency_ms", 0)),
                "cache_hit": True,
            }
        started = time.time()
        result = await self.llm.chat(
            system=system,
            user=user,
            json_mode=True,
            temperature=self.temperature,
            thinking=THINKING,
        )
        latency_ms = int((time.time() - started) * 1000)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {
                    "content": result.content,
                    "prompt_tokens": result.prompt_tokens,
                    "completion_tokens": result.completion_tokens,
                    "latency_ms": latency_ms,
                    "model": self.llm.model,
                    "prompt_version": prompt_version,
                    "thinking": THINKING,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return {
            "content": result.content,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "latency_ms": latency_ms,
            "cache_hit": False,
        }


class _CachedToolChat:
    """给 agent / hybrid function calling 评测用的可缓存工具调用客户端（按 model/mode/messages/tools 分桶）。"""

    def __init__(self, llm: LLMClient, cache_dir: Path, prompt_version: str, temperature: float = TEMPERATURE) -> None:
        self.llm = llm
        self.cache_dir = Path(cache_dir)
        self.prompt_version = prompt_version
        self.temperature = temperature
        self.cache_hits = 0
        self.total_calls = 0

    async def __call__(self, messages: list[dict], tools: list[dict]) -> dict:
        """执行带本地文件缓存的多轮工具调用（按工具清单分桶并保留 DeepSeek reasoning_content）。"""
        self.total_calls += 1
        tool_names = [t.get("function", {}).get("name", "") for t in tools]
        key = cache_key(
            model=self.llm.model,
            prompt_version=f"{self.prompt_version}:tools={','.join(tool_names)}",
            messages=messages,
            thinking=THINKING,
        )
        path = self.cache_dir / f"{key}.json"
        if path.exists():
            cached = json.loads(path.read_text(encoding="utf-8"))
            self.cache_hits += 1
            hit = {
                "content": cached.get("content", ""),
                "tool_calls": cached.get("tool_calls") or [],
                "prompt_tokens": cached.get("prompt_tokens", 0),
                "completion_tokens": cached.get("completion_tokens", 0),
                "latency_ms": int(cached.get("latency_ms", 0)),
                "cache_hit": True,
            }
            if cached.get("reasoning_content") is not None:
                hit["reasoning_content"] = cached["reasoning_content"]
            return hit
        call_kwargs: dict = {"messages": messages, "tools": tools, "temperature": self.temperature}
        if isinstance(self.llm, LLMClient):
            call_kwargs["thinking"] = THINKING
        result = await self.llm.chat_tools(**call_kwargs)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "content": result.get("content", ""),
            "tool_calls": result.get("tool_calls") or [],
            "prompt_tokens": result.get("prompt_tokens", 0),
            "completion_tokens": result.get("completion_tokens", 0),
            "latency_ms": result.get("latency_ms", 0),
            "model": self.llm.model,
            "prompt_version": self.prompt_version,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if result.get("reasoning_content") is not None:
            record["reasoning_content"] = result["reasoning_content"]
        path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        return {**result, "cache_hit": False}


def weather_summary(result) -> str:
    """将和风天气工具返回的前 3 天预报压缩为单行文本，供 G1 基线拼入提示词。"""
    if not getattr(result, "ok", False):
        return "天气不可用（忽略）"
    days = (result.data or {}).get("days") or []
    parts = [
        f"{str(day.get('date', ''))[:10]} {day.get('condition', '')} {day.get('temp_min')}~{day.get('temp_max')}℃"
        for day in days[:3]
    ]
    return "；".join(part for part in parts if part.strip())


def build_messages(config: str, request: dict, pois: list[dict], context: dict | None = None) -> tuple[str, str]:
    """按基线配置（g0 / g0plus / g1）组装 (system, user) 提示词对。"""
    user_request = json.dumps(request, ensure_ascii=False)
    if config == "g0":
        return SYSTEM_G0, f"用户需求：{user_request}"
    if config == "g0plus":
        candidates = [compact(poi) for poi in select_candidates(pois, request, limit=MAX_CANDIDATES)]
        return SYSTEM_G0PLUS, (
            f"用户需求：{user_request}\n"
            f"候选 POI（只能从中选择 poi_id）：{json.dumps(candidates, ensure_ascii=False)}"
        )
    context = context or {}
    candidates = context.get("candidates") or [compact(poi) for poi in select_candidates(pois, request, limit=MAX_G1_CANDIDATES)]
    return SYSTEM_G1, (
        f"用户需求：{user_request}\n"
        f"候选 POI（只能从中选择 poi_id）：{json.dumps(candidates, ensure_ascii=False)}\n"
        f"候选间交通时间（分钟）：{json.dumps(context.get('travel', {}), ensure_ascii=False)}\n"
        "请保证每天行程时间可行、景点不重复。"
    )


async def prepare_g1_context(request: dict, pois: list[dict], trace: TraceWriter) -> dict:
    """为 G1 工具增强基线顺序准备候选 POI、天气摘要与点间交通矩阵，并记录 JSONL 轨迹。"""
    city = request.get("city", "")
    step = 1

    started = time.time()
    candidates = select_candidates(pois, request, limit=MAX_G1_CANDIDATES)
    trace.write(
        step=step,
        node="tool",
        tool="poi_search",
        ok=bool(candidates),
        detail={"n": len(candidates)},
        latency_ms=int((time.time() - started) * 1000),
    )
    step += 1

    started = time.time()
    weather_result = await get_weather(city)
    trace.write(
        step=step,
        node="tool",
        tool="weather",
        ok=bool(getattr(weather_result, "ok", False)),
        error_type=str((getattr(weather_result, "error", None) or {}).get("type", "")),
        detail={"source": "qweather"},
        latency_ms=int((time.time() - started) * 1000),
    )
    step += 1

    started = time.time()
    travel = travel_matrix(candidates)
    trace.write(
        step=step,
        node="tool",
        tool="travel_matrix",
        ok=bool(travel),
        detail={"candidates": len(candidates), "pairs": len(travel)},
        latency_ms=int((time.time() - started) * 1000),
    )

    return {
        "candidates": [compact(poi) for poi in candidates],
        "weather_text": weather_summary(weather_result),
        "travel": travel,
        "trace_path": str(trace.path),
        "tool_count": 3,
    }


def classify(parse_ok: bool, checks: list[dict]) -> str:
    """按 JSON 解析与 8 类硬校验结果归类单条评测状态（silent_fail / success / partial）。"""
    if not parse_ok:
        return "silent_fail"
    if checks and all(item["ok"] for item in checks):
        return "success"
    return "partial"


async def run_one(
    llm: LLMClient,
    config: str,
    item: dict,
    pois_by_city: dict[str, list[dict]],
    cache_dir: Path,
    semaphore: asyncio.Semaphore,
) -> dict:
    """按 config 分发单条评测样本（g3 / g2 / agent / hybrid / langgraph / g0-g1）并返回标准化指标行。"""
    request = item["request"]
    city = request.get("city")
    pois = pois_by_city.get(city, [])

    if config in ("g2", "g2c", "g2_norag"):
        return await _run_loop_one(llm, config, item, pois, cache_dir, semaphore)
    if config == "g3":
        return _run_g3_one(item, pois)
    if config in ("agent", "hybrid", "langgraph"):
        return await _run_tool_agent_one(llm, config, item, pois, cache_dir, semaphore)

    context: dict | None = None
    trace: TraceWriter | None = None
    if config == "g1":
        trace = TraceWriter(run_id=f"g1-{item['id']}-{int(time.time() * 1000)}")

    async with semaphore:
        if config == "g1" and trace is not None:
            context = await prepare_g1_context(request, pois, trace)

        system, user = build_messages(config, request, pois, context)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        prompt_version = CONFIG_PROMPT_VERSION[config]
        key = cache_key(model=llm.model, prompt_version=prompt_version, messages=messages, thinking=THINKING)
        cache_path = cache_dir / f"{key}.json"

        started = time.time()
        cache_hit = False
        if cache_path.exists():
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            content = cached["content"]
            prompt_tokens = cached.get("prompt_tokens", 0)
            completion_tokens = cached.get("completion_tokens", 0)
            cache_hit = True
            latency_ms = int(cached.get("latency_ms", 0)) or int((time.time() - started) * 1000)
        else:
            try:
                result = await llm.chat(
                    system=system,
                    user=user,
                    temperature=TEMPERATURE,
                    json_mode=True,
                    thinking=THINKING,
                )
                content = result.content
                prompt_tokens = result.prompt_tokens
                completion_tokens = result.completion_tokens
                latency_ms = int((time.time() - started) * 1000)
                cache_dir.mkdir(parents=True, exist_ok=True)
                cache_path.write_text(
                    json.dumps(
                        {
                            "content": content,
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                            "latency_ms": latency_ms,
                            "model": llm.model,
                            "prompt_version": prompt_version,
                            "thinking": THINKING,
                            "created_at": datetime.now(timezone.utc).isoformat(),
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
            except Exception as exc:  # noqa: BLE001
                if trace is not None:
                    trace.write(step=4, node="llm", tool="deepseek", ok=False, error_type="llm_error",
                                detail={"error": f"{type(exc).__name__}: {exc}"})
                return {
                    "id": item["id"],
                    "split": item.get("split"),
                    "config": config,
                    "prompt_version": prompt_version,
                    "model": llm.model,
                    "thinking": THINKING,
                    "cache_key": key,
                    "cache_hit": False,
                    "latency_ms": int((time.time() - started) * 1000),
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "cost_cny": 0.0,
                    "parse_ok": False,
                    "status": "error",
                    "checks": [],
                    "violations": [],
                    "itinerary": None,
                    "error": f"{type(exc).__name__}: {exc}",
                    "trace_path": str(trace.path) if trace else None,
                }

    parse_ok = True
    itinerary = None
    try:
        payload = parse_json_loose(content)
        if isinstance(payload, dict):
            itinerary = payload
        else:
            parse_ok = False
    except ValueError:
        parse_ok = False

    checks: list[dict] = []
    soft_eval: dict = {"applicable": 0, "satisfied": 0, "rate": None, "checks": []}
    if parse_ok and itinerary is not None:
        poi_map = {poi["id"]: poi for poi in pois}
        checks = run_checks(itinerary, request, poi_map)
        soft_eval = evaluate_soft_constraints(itinerary, request, poi_map)

    violations = [item_ for item_ in checks if not item_["ok"]]
    input_price, output_price = prices_for(llm.model)
    cost = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
    status = classify(parse_ok, checks)

    if trace is not None:
        trace.write(
            step=4,
            node="llm",
            tool="deepseek",
            ok=parse_ok,
            error_type="" if parse_ok else "invalid_json",
            detail={"cache_hit": cache_hit},
            latency_ms=latency_ms,
            tokens={"prompt": prompt_tokens, "completion": completion_tokens},
        )
        trace.write(
            step=5,
            node="check",
            tool="assertions",
            ok=status == "success",
            detail={"checks": checks, "status": status},
            latency_ms=0,
        )

    row = {
        "id": item["id"],
        "split": item.get("split"),
        "config": config,
        "prompt_version": prompt_version,
        "model": llm.model,
        "thinking": THINKING,
        "cache_key": key,
        "cache_hit": cache_hit,
        "latency_ms": latency_ms,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_cny": round(cost, 6),
        "parse_ok": parse_ok,
        "status": status,
        "checks": [{"check": c["check"], "ok": c["ok"], "error_type": c.get("error_type", "")} for c in checks],
        "soft_eval": soft_eval,
        "violations": violations,
        "itinerary": itinerary,
        "raw": None if parse_ok else content[:2000],
        "error": "",
        "trace_path": str(trace.path) if trace else None,
    }
    if context is not None:
        row["tool_context"] = {
            "candidates": len(context.get("candidates") or []),
            "weather": context.get("weather_text", ""),
            "travel_pairs": len(context.get("travel") or {}),
        }
    return row


def _run_g3_one(item: dict, pois: list[dict]) -> dict:
    """G3：CP-SAT 确定性排程（不调用 LLM），可行性优先。"""
    request = item["request"]
    candidates = select_candidates(pois, request, limit=MAX_CANDIDATES)
    poi_map = {poi["id"]: poi for poi in pois}
    result = cpsat_schedule(request, candidates, poi_map)
    itinerary = result["itinerary"]
    checks = run_checks(itinerary, request, poi_map) if itinerary else []
    soft_eval = evaluate_soft_constraints(itinerary, request, poi_map) if itinerary else {"applicable": 0, "satisfied": 0, "rate": None, "checks": []}
    strict = strict_time_feasible(itinerary, poi_map) if itinerary else {"ok": False, "error_type": "no_itinerary"}
    all_ok = bool(checks) and all(check["ok"] for check in checks)
    return {
        "id": item["id"],
        "split": item.get("split"),
        "config": "g3",
        "prompt_version": CONFIG_PROMPT_VERSION["g3"],
        "model": "cpsat",
        "thinking": "disabled",
        "cache_key": "",
        "cache_hit": False,
        "latency_ms": result["solve_ms"],
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cost_cny": 0.0,
        "parse_ok": itinerary is not None,
        "status": "success" if all_ok else ("honest_fail" if itinerary is None else "partial"),
        "checks": [{"check": c["check"], "ok": c["ok"], "error_type": c.get("error_type", "")} for c in checks],
        "soft_eval": soft_eval,
        "violations": [c for c in checks if not c["ok"]],
        "itinerary": itinerary,
        "raw": None,
        "error": "" if result["status"] == "ok" else result["status"],
        "solver": {
            "status": result["status"],
            "objective": result["objective"],
            "fallback": result["fallback"],
            "diagnosis": result.get("diagnosis"),
        },
        "strict_time_ok": bool(strict.get("ok")),
    }


async def _run_tool_agent_one(
    llm: LLMClient,
    config: str,
    item: dict,
    pois: list[dict],
    cache_dir: Path,
    semaphore: asyncio.Semaphore,
) -> dict:
    """agent（纯 ReAct）、hybrid（原生神经符号）与 langgraph（LangGraph StateGraph 神经符号）统一口径评测。"""
    request = item["request"]
    poi_map = {poi["id"]: poi for poi in pois}
    prompt_version = CONFIG_PROMPT_VERSION[config]
    cached_chat = _CachedToolChat(llm, cache_dir, prompt_version=prompt_version)
    async with semaphore:
        started = time.time()
        if config == "langgraph":
            result = await run_langgraph_agent(
                request,
                pois,
                mode="hybrid",
                chat_fn=cached_chat,
                mcp_servers={},
                thread_id=f"eval-{item['id']}",
            )
        else:
            result = await run_tool_agent(
                request,
                pois,
                mode=config,
                chat_fn=cached_chat,
                mcp_servers={},
            )
        wall_ms = int((time.time() - started) * 1000)
    latency_ms = max(wall_ms, int((result.get("usage") or {}).get("latency_ms", 0)))
    usage = result.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens", 0))
    completion_tokens = int(usage.get("completion_tokens", 0))
    input_price, output_price = prices_for(llm.model)
    cost = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
    itinerary = result.get("itinerary")
    checks = result.get("checks") or (run_checks(itinerary, request, poi_map) if itinerary else [])
    soft_eval = evaluate_soft_constraints(itinerary, request, poi_map) if itinerary else {"applicable": 0, "satisfied": 0, "rate": None, "checks": []}
    trace = result.get("trace") or []
    tool_steps = [step for step in trace if step.get("node") == "tool"]
    tool_ok_count = sum(1 for step in tool_steps if step.get("ok"))
    solver_calls = sum(1 for step in tool_steps if step.get("tool") == "optimize_schedule")
    return {
        "id": item["id"],
        "split": item.get("split"),
        "config": config,
        "prompt_version": prompt_version,
        "model": llm.model,
        "thinking": THINKING,
        "cache_key": "",
        "cache_hit": bool(cached_chat.total_calls and cached_chat.cache_hits == cached_chat.total_calls),
        "latency_ms": latency_ms,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_cny": round(cost, 6),
        "parse_ok": itinerary is not None,
        "status": result.get("status", "error"),
        "checks": [{"check": c["check"], "ok": c["ok"], "error_type": c.get("error_type", "")} for c in checks],
        "soft_eval": soft_eval,
        "violations": [c for c in checks if not c.get("ok")],
        "itinerary": itinerary,
        "raw": None,
        "error": str(result.get("error") or ""),
        "llm_calls": int(usage.get("calls", 0)),
        "tool_calls": len(tool_steps),
        "tool_ok_rate": round(tool_ok_count / len(tool_steps), 4) if tool_steps else 0.0,
        "solver_calls": solver_calls,
    }


async def _run_loop_one(
    llm: LLMClient,
    config: str,
    item: dict,
    pois: list[dict],
    cache_dir: Path,
    semaphore: asyncio.Semaphore,
) -> dict:
    """G2 / G2_norag / G2c：Agent 循环（planner -> check -> critic -> replan），带 trace 与缓存。"""
    request = item["request"]
    poi_map = {poi["id"]: poi for poi in pois}
    trace = TraceWriter(run_id=f"{config}-{item['id']}-{int(time.time() * 1000)}")
    chat = _CachedChat(llm, cache_dir)
    loop_config = "g2" if config == "g2_norag" else config
    use_rag = config != "g2_norag"
    async with semaphore:
        started = time.time()
        result = await run_agent_loop(request, pois, config=loop_config, chat_fn=chat, trace=trace, use_rag=use_rag)
        wall_ms = int((time.time() - started) * 1000)
    latency_ms = max(wall_ms, int(result["usage"].get("latency_ms", 0)))
    usage = result["usage"]
    prompt_tokens = int(usage.get("prompt_tokens", 0))
    completion_tokens = int(usage.get("completion_tokens", 0))
    input_price, output_price = prices_for(llm.model)
    cost = (prompt_tokens / 1_000_000) * input_price + (completion_tokens / 1_000_000) * output_price
    checks = result["checks"]
    soft_eval = evaluate_soft_constraints(result["itinerary"], request, poi_map) if result["itinerary"] else {"applicable": 0, "satisfied": 0, "rate": None, "checks": []}
    return {
        "id": item["id"],
        "split": item.get("split"),
        "config": config,
        "prompt_version": CONFIG_PROMPT_VERSION[config],
        "model": llm.model,
        "thinking": THINKING,
        "cache_key": "",
        "cache_hit": bool(usage.get("calls") and usage.get("cache_hits") == usage.get("calls")),
        "latency_ms": latency_ms,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_cny": round(cost, 6),
        "parse_ok": result["itinerary"] is not None,
        "status": result["status"],
        "checks": [{"check": c["check"], "ok": c["ok"], "error_type": c.get("error_type", "")} for c in checks],
        "soft_eval": soft_eval,
        "violations": result["hard_violations"],
        "soft_violations": result["soft_violations"],
        "itinerary": result["itinerary"],
        "raw": None,
        "error": "",
        "attempts": result["attempts"],
        "llm_calls": int(usage.get("calls", 0)),
        "repeated": result["repeated"],
        "trace_path": str(trace.path),
        "guide_hits": result.get("guide_hits", 0),
        "tool_context": {"candidates": result["candidates"], "guide_hits": result.get("guide_hits", 0)},
    }


async def run_config(
    config: str,
    items: list[dict],
    *,
    concurrency: int,
    cache_dir: Path,
) -> list[dict]:
    """在指定并发度下跑完单一引擎配置的全部评测样本，按配置与样本 ID 稳定排序返回。"""
    llm = None if config == "g3" else LLMClient()
    cities = sorted({item["request"].get("city") for item in items if item["request"].get("city")}) or ["北京", "成都"]
    pois_by_city = {city: load_city_pois(city) for city in cities}
    semaphore = asyncio.Semaphore(concurrency)
    tasks = [run_one(llm, config, item, pois_by_city, cache_dir, semaphore) for item in items]  # type: ignore[arg-type]
    results = []
    for future in asyncio.as_completed(tasks):
        row = await future
        results.append(row)
        flag = "PASS" if row["status"] == "success" else row["status"].upper()
        print(f"  [{config}] {row['id']} ({row['split']}) -> {flag} | {row['latency_ms']}ms")
    results.sort(key=lambda row: (row["config"], row["id"]))
    return results


@dataclass
class EvalRunner:
    """向后兼容的轻量包装（供 app/cli.py 调用）。"""

    split: str = "dev"
    concurrency: int = 4
    verify_cache: bool = False

    async def run(self, requests_path: str, configs: list[str] | None = None) -> list[dict]:
        """按顺序运行多组评测配置并合并返回所有样本行。"""
        items = load_requests(requests_path, split=self.split)
        rows: list[dict] = []
        for config in configs or ["g0", "g0plus"]:
            rows.extend(await run_config(config, items, concurrency=self.concurrency, cache_dir=Path(FIXTURES_DIR)))
        return rows


def _current_git_sha() -> str:
    """读取当前仓库短提交哈希用于评测 manifest 溯源，无 git 环境时返回 unknown。"""
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(Path(__file__).resolve().parents[3]),
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def write_manifest(path: Path, rows: list[dict], meta: dict) -> None:
    """将本次评测的 git_sha、模型名、温度、定价假设与提示词版本写入 manifest JSON 便于审计复现。"""
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_sha": _current_git_sha(),
        "budget_scope": "full_cost",
        "model": settings.model_name,
        "thinking": THINKING,
        "temperature": TEMPERATURE,
        "prompt_versions": CONFIG_PROMPT_VERSION,
        "price_assumption": {
            "model": settings.model_name,
            "input_per_m_cny": prices_for(settings.model_name)[0],
            "output_per_m_cny": prices_for(settings.model_name)[1],
        },
        "n_rows": len(rows),
        "configs": sorted({row["config"] for row in rows}),
        **meta,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


async def main_async(args: argparse.Namespace) -> int:
    """评测 CLI 异步主流程：加载请求、并发跑各引擎配置、落盘 JSONL/Manifest 并生成 Markdown 汇总表。"""
    requests_path = Path(args.requests)
    items = load_requests(requests_path, split=args.split)
    if args.limit:
        items = items[: args.limit]
    print(f"加载评测请求: {len(items)} 条（split={args.split}）")

    cache_dir = Path(args.cache_dir)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    all_rows: list[dict] = []
    for config in args.configs:
        print(f"\n=== 配置 {config}（prompt={CONFIG_PROMPT_VERSION.get(config)}）===")
        started = time.time()
        rows = await run_config(config, items, concurrency=args.concurrency, cache_dir=cache_dir)
        all_rows.extend(rows)
        print(f"  完成 {len(rows)} 条，耗时 {time.time() - started:.1f}s")

    out_path = Path(args.out)
    out_path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in all_rows) + "\n", encoding="utf-8")
    manifest_path = Path(args.manifest_out)
    write_manifest(manifest_path, all_rows, {"split": args.split, "requests": str(requests_path)})

    from app.eval.report import summarize, write_summary

    summary = summarize(all_rows)
    summary_path = Path(args.summary_out)
    write_summary(summary, summary_path, meta={"model": settings.model_name, "thinking": THINKING, "budget_scope": "full_cost"})
    print(f"\n结果写入: {out_path}")
    print(f"摘要写入: {summary_path}")
    for config, data in summary["configs"].items():
        soft_str = f"{data['soft_rate']:.2f}" if data.get("soft_rate") is not None else "—"
        print(
            f"  {config}: success={data['success']}/{data['n']} "
            f"({data['success_rate']:.3f}, 95%CI {data['wilson_ci'][0]:.3f}~{data['wilson_ci'][1]:.3f}) "
            f"| soft={soft_str} | partial={data['partial']} | avg_cost=¥{data['avg_cost_cny']:.4f}"
        )
    return 0


def main() -> int:
    """评测命令行入口：解析 --configs / --split / --concurrency 等参数并启动评测。"""
    parser = argparse.ArgumentParser(prog="app.eval.runner")
    parser.add_argument("--configs", nargs="+", default=["g0", "g0plus", "g1", "g2", "g2c", "g3"],
                        choices=list(ALL_CONFIGS))
    parser.add_argument("--split", default="all", choices=["all", "dev", "test"])
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--requests", default=str(Path("backend/data/requests/eval_set_fullcost.jsonl")))
    parser.add_argument("--out", default=str(RESULTS_DIR / "baseline.jsonl"))
    parser.add_argument("--summary-out", default=str(RESULTS_DIR / "summary_baseline.md"))
    parser.add_argument("--manifest-out", default=str(RESULTS_DIR / "manifest_baseline.json"))
    parser.add_argument("--cache-dir", default=str(FIXTURES_DIR))
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
