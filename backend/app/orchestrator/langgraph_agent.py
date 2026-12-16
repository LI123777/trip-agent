"""基于 LangGraph StateGraph 的神经符号协同编排引擎（支持 Checkpointer 会话状态快照与 SSE 实时推送）。

图拓扑：
    START -> discover_mcp -> trim_context -> planner_llm
                                 ▲              │
                                 │  (nudge)     ├── [llm_error] ──────────────┐
                                 │              ├── [max_steps] ──► max_steps_guard
                                 │              ▼ [tool_calls]                │
                                 │        execute_tools                       │
                                 │          │   ├── [submitted_ok] ───────────┤
                                 │          │   ├── [max_steps] ──► max_steps_guard
                                 └──────────┘ (hard-check fail / continue)    │
                                                                              ▼
                                                                          finalize -> END

设计要点：
- 状态 Schema（TripAgentState）全部使用可序列化数据结构，trace 字段采用 operator.add reducer 跨节点/跨轮累积；
- 运行时非序列化对象（AgentToolbox / chat_fn / on_event / MCPConnectionPool）通过 RunnableConfig.configurable["runtime"] 注入；
- 默认挂载 LangGraph MemorySaver Checkpointer，以 session_id 作为 thread_id 保留每步状态快照与跨轮历史；
- 复用 tool_agent.py 的 AgentToolbox、读写并发/串行工具调度、CP-SAT 求解器与 8 类硬校验门禁，与原生引擎 100% 契约兼容。
"""
from __future__ import annotations

import asyncio
import json
import operator
import time
import uuid
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.integrations.mcp_pool import MCPConnectionPool, configured_agent_mcp_servers, mcp_pool
from app.llm.client import load_prompt
from app.orchestrator.context import MAX_CONTEXT_CHARS, trim_agent_messages
from app.orchestrator.tool_agent import (
    MAX_STEPS,
    OPTIMIZE_SCHEDULE_TOOL,
    TOOL_RESULT_LIMIT,
    TOOLS,
    AgentToolbox,
    ChatFn,
    EventCallback,
    _build_user_message,
    _emit,
    _extract_json,
    _tool_detail,
    _trace_step,
    default_tool_chat,
)


class TripAgentState(TypedDict, total=False):
    """LangGraph 编排状态（所有字段均支持 Checkpointer 序列化）。"""

    mode: str
    step: int
    max_steps: int
    max_context_chars: int
    messages: list[dict[str, Any]]
    active_tools: list[dict[str, Any]]
    pending_calls: list[dict[str, Any]]
    usage: dict[str, int]
    trace: Annotated[list[dict[str, Any]], operator.add]
    best_itinerary: dict[str, Any] | None
    best_checks: list[dict[str, Any]]
    submitted_itinerary: dict[str, Any] | None
    submitted_checks: list[dict[str, Any]]
    summary_note: str
    status: str
    error: str
    turn_count: int


@dataclass
class _GraphRuntime:
    """不可序列化的单次执行运行时依赖，通过 configurable 透传给各图节点。"""

    chat: ChatFn
    toolbox: AgentToolbox
    pool: MCPConnectionPool
    servers_cfg: dict[str, str | list[str]]
    on_event: EventCallback | None


def _get_runtime(config: RunnableConfig) -> _GraphRuntime:
    """从 RunnableConfig.configurable 中提取本次运行的非序列化依赖（chat_fn / toolbox / SSE 回调），保证 State 纯可序列化。"""
    configurable = (config or {}).get("configurable") or {}
    runtime = configurable.get("runtime")
    if not isinstance(runtime, _GraphRuntime):
        raise RuntimeError("LangGraph TripAgent 缺少 configurable.runtime 注入")
    return runtime


async def _node_discover_mcp(state: TripAgentState, config: RunnableConfig) -> dict[str, Any]:
    """节点 1：动态发现已配置的外部 MCP 工具并注入 active_tools 与路由表。"""
    runtime = _get_runtime(config)
    mode = str(state.get("mode") or "hybrid")
    active_tools = list(TOOLS)
    if mode == "hybrid":
        active_tools = [*TOOLS[:-1], OPTIMIZE_SCHEDULE_TOOL, TOOLS[-1]]

    trace_items: list[dict[str, Any]] = []
    if runtime.servers_cfg:
        started_mcp = time.time()
        mcp_tool_schemas, mcp_routing = await asyncio.to_thread(
            runtime.pool.discover_openai_tools,
            runtime.servers_cfg,
            timeout=settings.mcp_timeout_sec,
        )
        if mcp_tool_schemas:
            runtime.toolbox.mcp_routing.update(mcp_routing)
            active_tools = [*active_tools, *mcp_tool_schemas]
            step_evt = _trace_step(
                0,
                "mcp_discover",
                tool="mcp_pool",
                ok=True,
                detail={"tools": [item["function"]["name"] for item in mcp_tool_schemas], "graph": "langgraph"},
                latency_ms=int((time.time() - started_mcp) * 1000),
            )
            trace_items.append(step_evt)
            await _emit(runtime.on_event, {"event": "step", "data": step_evt})

    return {
        "active_tools": active_tools,
        "trace": trace_items,
    }


async def _node_trim_context(state: TripAgentState, config: RunnableConfig) -> dict[str, Any]:
    """节点 2：上下文预算控制，超限时折叠早期大型 tool observation。"""
    runtime = _get_runtime(config)
    next_step = int(state.get("step") or 0) + 1
    max_chars = int(state.get("max_context_chars") or MAX_CONTEXT_CHARS)
    messages = list(state.get("messages") or [])

    trimmed_messages, trim_stats = trim_agent_messages(messages, max_chars=max_chars)
    trace_items: list[dict[str, Any]] = []
    if trim_stats.get("trimmed"):
        trim_step = _trace_step(next_step, "context_trim", tool="context", ok=True, detail=trim_stats)
        trace_items.append(trim_step)
        await _emit(runtime.on_event, {"event": "step", "data": trim_step})

    return {
        "step": next_step,
        "messages": trimmed_messages,
        "pending_calls": [],
        "trace": trace_items,
    }


async def _node_planner_llm(state: TripAgentState, config: RunnableConfig) -> dict[str, Any]:
    """节点 3：调用 LLM 规划下一步工具调用，处理 DeepSeek reasoning_content 与无工具调用兜底。"""
    runtime = _get_runtime(config)
    step = int(state.get("step") or 1)
    mode = str(state.get("mode") or "hybrid")
    messages = list(state.get("messages") or [])
    active_tools = list(state.get("active_tools") or [])
    usage = dict(state.get("usage") or {"prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "calls": 0, "cache_hits": 0})

    try:
        response = await runtime.chat(messages, active_tools)
    except Exception as exc:  # noqa: BLE001
        err_step = _trace_step(step, "error", error_type="llm_error", ok=False, detail={"error": str(exc)})
        await _emit(runtime.on_event, {"event": "step", "data": err_step})
        return {
            "status": "error",
            "error": f"agent llm failed: {exc}",
            "pending_calls": [],
            "trace": [err_step],
        }

    usage["prompt_tokens"] = usage.get("prompt_tokens", 0) + int(response.get("prompt_tokens", 0) or 0)
    usage["completion_tokens"] = usage.get("completion_tokens", 0) + int(response.get("completion_tokens", 0) or 0)
    usage["latency_ms"] = usage.get("latency_ms", 0) + int(response.get("latency_ms", 0) or 0)
    usage["calls"] = usage.get("calls", 0) + 1
    if response.get("cache_hit"):
        usage["cache_hits"] = usage.get("cache_hits", 0) + 1

    calls = list(response.get("tool_calls") or [])
    plan_step = _trace_step(
        step,
        "plan",
        tool="llm",
        ok=True,
        detail={"tool_calls": [call.get("name") for call in calls], "mode": mode, "graph": "langgraph"},
        latency_ms=int(response.get("latency_ms", 0) or 0),
        tokens={
            "prompt": int(response.get("prompt_tokens", 0) or 0),
            "completion": int(response.get("completion_tokens", 0) or 0),
        },
    )
    await _emit(runtime.on_event, {"event": "step", "data": plan_step})

    if not calls:
        itinerary = _extract_json(str(response.get("content") or ""))
        if itinerary is not None:
            calls = [
                {
                    "id": f"fallback-{step}",
                    "name": "submit_itinerary",
                    "arguments": json.dumps({"itinerary": itinerary}, ensure_ascii=False),
                }
            ]
        elif mode == "hybrid" and runtime.toolbox.last_solved_itinerary is not None:
            calls = [
                {
                    "id": f"fallback-solved-{step}",
                    "name": "submit_itinerary",
                    "arguments": json.dumps({"use_solved": True}, ensure_ascii=False),
                }
            ]
        else:
            messages.append({"role": "assistant", "content": response.get("content") or ""})
            messages.append({"role": "user", "content": "不要只输出文字；请调用工具，完成后必须调用 submit_itinerary。"})
            return {
                "messages": messages,
                "usage": usage,
                "pending_calls": [],
                "trace": [plan_step],
            }

    tool_calls_payload: list[dict[str, Any]] = []
    normalized_calls: list[dict[str, Any]] = []
    for idx, call in enumerate(calls):
        arguments = call.get("arguments") or "{}"
        try:
            parsed_args = json.loads(arguments) if isinstance(arguments, str) else (arguments or {})
        except json.JSONDecodeError:
            parsed_args = {}
        if call.get("name") == "submit_itinerary" and parsed_args.get("itinerary") is None and parsed_args.get("days"):
            parsed_args = {"itinerary": parsed_args}
        call_id = str(call.get("id") or f"call-{step}-{idx}")
        call_name = str(call.get("name") or "")
        tool_calls_payload.append(
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": call_name,
                    "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False),
                },
            }
        )
        normalized_calls.append({"id": call_id, "name": call_name, "args": parsed_args})

    # OpenAI 协议要求 assistant(tool_calls) 在 tool 结果之前；DeepSeek thinking 模式还要求回传 reasoning_content
    assistant_msg: dict[str, Any] = {
        "role": "assistant",
        "content": response.get("content") or "",
        "tool_calls": tool_calls_payload,
    }
    if response.get("reasoning_content") is not None:
        assistant_msg["reasoning_content"] = response["reasoning_content"]
    messages.append(assistant_msg)

    return {
        "messages": messages,
        "usage": usage,
        "pending_calls": normalized_calls,
        "trace": [plan_step],
    }


def _route_after_planner(state: TripAgentState) -> Literal["execute_tools", "trim_context", "max_steps_guard", "finalize"]:
    """条件边 1：LLM 出错直接终止；有工具调用进入工具执行节点；纯文本追问则检查步数后回环。"""
    if state.get("status") == "error":
        return "finalize"
    if state.get("pending_calls"):
        return "execute_tools"
    if int(state.get("step") or 0) >= int(state.get("max_steps") or MAX_STEPS):
        return "max_steps_guard"
    return "trim_context"


async def _node_execute_tools(state: TripAgentState, config: RunnableConfig) -> dict[str, Any]:
    """节点 4：读写分离调度工具（只读 asyncio.gather 并发，optimize_schedule / submit_itinerary 顺序串行）+ 8 类硬校验门禁。"""
    runtime = _get_runtime(config)
    step = int(state.get("step") or 1)
    messages = list(state.get("messages") or [])
    pending_calls = list(state.get("pending_calls") or [])
    best_itinerary = state.get("best_itinerary")
    best_checks = list(state.get("best_checks") or [])

    async def _run_one(name: str, args: dict[str, Any]) -> tuple[dict[str, Any], int]:
        started = time.time()
        outcome = await runtime.toolbox.call(name, args)
        return outcome, int((time.time() - started) * 1000)

    results_by_idx: dict[int, tuple[dict[str, Any], int]] = {}
    sequential_tools = {"optimize_schedule", "submit_itinerary"}
    readonly_indices = [idx for idx, item in enumerate(pending_calls) if item["name"] not in sequential_tools]
    solver_indices = [idx for idx, item in enumerate(pending_calls) if item["name"] == "optimize_schedule"]
    submit_indices = [idx for idx, item in enumerate(pending_calls) if item["name"] == "submit_itinerary"]

    if readonly_indices:
        readonly_outputs = await asyncio.gather(
            *(_run_one(pending_calls[idx]["name"], pending_calls[idx]["args"]) for idx in readonly_indices)
        )
        for idx, outcome in zip(readonly_indices, readonly_outputs):
            results_by_idx[idx] = outcome

    for idx in solver_indices + submit_indices:
        item = pending_calls[idx]
        results_by_idx[idx] = await _run_one(item["name"], item["args"])

    trace_items: list[dict[str, Any]] = []
    submitted_success: dict[str, Any] | None = None
    for idx, item in enumerate(pending_calls):
        call_id = item["id"]
        tool_name = item["name"]
        parsed_args = item["args"]
        result, latency = results_by_idx[idx]

        if tool_name == "submit_itinerary" and result.get("itinerary"):
            best_itinerary = result["itinerary"]
            best_checks = list(result.get("checks") or [])
        elif runtime.toolbox.last_itinerary is not None:
            best_itinerary = runtime.toolbox.last_itinerary
            best_checks = list(runtime.toolbox.last_checks)

        tool_step = _trace_step(
            step,
            "tool",
            tool=tool_name,
            ok=bool(result.get("ok")),
            detail=_tool_detail(tool_name, parsed_args, result),
            latency_ms=latency,
            error_type=str(result.get("stage") or ("mcp_degraded" if result.get("degraded") else ""))
            if not result.get("ok")
            else "",
        )
        trace_items.append(tool_step)
        await _emit(runtime.on_event, {"event": "step", "data": tool_step})

        messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": json.dumps(result, ensure_ascii=False)[:TOOL_RESULT_LIMIT],
            }
        )
        if tool_name == "submit_itinerary" and result.get("ok") and submitted_success is None:
            submitted_success = result

    update: dict[str, Any] = {
        "messages": messages,
        "pending_calls": [],
        "best_itinerary": best_itinerary,
        "best_checks": best_checks,
        "summary_note": runtime.toolbox.summary_note,
        "trace": trace_items,
    }
    if submitted_success is not None:
        update["submitted_itinerary"] = submitted_success["itinerary"]
        update["submitted_checks"] = list(submitted_success.get("checks") or [])
        update["status"] = "success"
    return update


def _route_after_tools(state: TripAgentState) -> Literal["finalize", "max_steps_guard", "trim_context"]:
    """条件边 2（8 类硬校验门禁）：提交校验全部通过 -> finalize；超最大步数 -> max_steps_guard；否则携带违例/冲突诊断回环修复。"""
    if state.get("submitted_itinerary") is not None and state.get("status") == "success":
        return "finalize"
    if int(state.get("step") or 0) >= int(state.get("max_steps") or MAX_STEPS):
        return "max_steps_guard"
    return "trim_context"


async def _node_max_steps_guard(state: TripAgentState, config: RunnableConfig) -> dict[str, Any]:
    """节点 5：递归步数兜底节点，保留历史最佳行程并打标 partial / error。"""
    runtime = _get_runtime(config)
    max_steps = int(state.get("max_steps") or MAX_STEPS)
    max_step_evt = _trace_step(
        max_steps + 1,
        "max_steps",
        tool="submit_itinerary",
        ok=False,
        error_type="max_steps",
        detail={"message": "达到最大步数仍未提交有效行程", "graph": "langgraph"},
    )
    await _emit(runtime.on_event, {"event": "step", "data": max_step_evt})
    has_best = state.get("best_itinerary") is not None
    return {
        "status": "partial" if has_best else "error",
        "error": "达到最大步数仍未提交有效行程",
        "trace": [max_step_evt],
    }


async def _node_finalize(state: TripAgentState, config: RunnableConfig) -> dict[str, Any]:
    """节点 6：归拢终态字段并递增会话轮次。"""
    status = state.get("status") or ""
    if not status:
        status = "success" if state.get("submitted_itinerary") else ("partial" if state.get("best_itinerary") else "error")
    elif status == "error" and state.get("best_itinerary") is not None and not state.get("submitted_itinerary"):
        status = "partial"
    return {
        "status": status,
        "turn_count": int(state.get("turn_count") or 0) + 1,
    }


_DEFAULT_CHECKPOINTER = MemorySaver()
_DEFAULT_COMPILED_GRAPH = None


def build_trip_langgraph(*, checkpointer: BaseCheckpointSaver | None = None):
    """构建并编译神经符号协同规划 LangGraph StateGraph。"""
    builder = StateGraph(TripAgentState)
    builder.add_node("discover_mcp", _node_discover_mcp)
    builder.add_node("trim_context", _node_trim_context)
    builder.add_node("planner_llm", _node_planner_llm)
    builder.add_node("execute_tools", _node_execute_tools)
    builder.add_node("max_steps_guard", _node_max_steps_guard)
    builder.add_node("finalize", _node_finalize)

    builder.add_edge(START, "discover_mcp")
    builder.add_edge("discover_mcp", "trim_context")
    builder.add_edge("trim_context", "planner_llm")
    builder.add_conditional_edges(
        "planner_llm",
        _route_after_planner,
        {
            "execute_tools": "execute_tools",
            "trim_context": "trim_context",
            "max_steps_guard": "max_steps_guard",
            "finalize": "finalize",
        },
    )
    builder.add_conditional_edges(
        "execute_tools",
        _route_after_tools,
        {
            "finalize": "finalize",
            "max_steps_guard": "max_steps_guard",
            "trim_context": "trim_context",
        },
    )
    builder.add_edge("max_steps_guard", "finalize")
    builder.add_edge("finalize", END)

    return builder.compile(checkpointer=checkpointer if checkpointer is not None else _DEFAULT_CHECKPOINTER)


def get_compiled_trip_graph():
    """获取复用默认 MemorySaver 的已编译单例 StateGraph。"""
    global _DEFAULT_COMPILED_GRAPH
    if _DEFAULT_COMPILED_GRAPH is None:
        _DEFAULT_COMPILED_GRAPH = build_trip_langgraph(checkpointer=_DEFAULT_CHECKPOINTER)
    return _DEFAULT_COMPILED_GRAPH


def get_langgraph_mermaid() -> str:
    """导出 LangGraph 真实编译拓扑的 Mermaid 流程图定义。"""
    return get_compiled_trip_graph().get_graph().draw_mermaid()


async def get_thread_checkpoints(
    thread_id: str,
    *,
    checkpointer: BaseCheckpointSaver | None = None,
) -> list[dict[str, Any]]:
    """读取指定 thread_id 在 Checkpointer 中的历史快照列表（新到旧）。"""
    graph = get_compiled_trip_graph() if checkpointer is None else build_trip_langgraph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": thread_id}}
    snapshots: list[dict[str, Any]] = []
    async for snapshot in graph.aget_state_history(config):
        values = snapshot.values or {}
        snapshots.append(
            {
                "checkpoint_id": (snapshot.config.get("configurable") or {}).get("checkpoint_id", ""),
                "next": list(snapshot.next or ()),
                "step": int(values.get("step") or 0),
                "turn_count": int(values.get("turn_count") or 0),
                "status": str(values.get("status") or ""),
                "trace_len": len(values.get("trace") or []),
            }
        )
    return snapshots


async def run_langgraph_agent(
    request: dict,
    pois: list[dict],
    *,
    mode: str = "hybrid",
    max_steps: int = MAX_STEPS,
    chat_fn: ChatFn | None = None,
    current_itinerary: dict | None = None,
    instruction: str = "",
    revision_history: list[dict] | None = None,
    locked_days: dict[int, list[dict]] | None = None,
    on_event: EventCallback | None = None,
    mcp_servers: dict[str, str | list[str]] | None = None,
    mcp_pool_override: MCPConnectionPool | None = None,
    max_context_chars: int = MAX_CONTEXT_CHARS,
    thread_id: str | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
) -> dict[str, Any]:
    """使用 LangGraph StateGraph 运行神经符号协同 Agent（与 run_tool_agent 返回结构兼容）。"""
    request = request.model_dump() if hasattr(request, "model_dump") else dict(request)
    chat = chat_fn or default_tool_chat()
    pool = mcp_pool_override or mcp_pool
    servers_cfg = configured_agent_mcp_servers() if mcp_servers is None else mcp_servers

    toolbox = AgentToolbox(
        request,
        pois,
        current_itinerary=current_itinerary,
        locked_days=locked_days,
        mcp_routing={},
        pool=pool,
    )
    runtime = _GraphRuntime(
        chat=chat,
        toolbox=toolbox,
        pool=pool,
        servers_cfg=servers_cfg,
        on_event=on_event,
    )

    system = load_prompt("hybrid_planner" if mode == "hybrid" else "agent_planner")
    initial_messages: list[dict[str, Any]] = [
        {"role": "system", "content": system},
        {
            "role": "user",
            "content": _build_user_message(
                request,
                current_itinerary,
                instruction,
                mode=mode,
                revision_history=revision_history,
                locked_days=locked_days,
            ),
        },
    ]

    graph = get_compiled_trip_graph() if checkpointer is None else build_trip_langgraph(checkpointer=checkpointer)
    resolved_thread_id = str(thread_id or f"lg-{uuid.uuid4().hex[:12]}")
    invoke_config: dict[str, Any] = {
        "configurable": {
            "thread_id": resolved_thread_id,
            "runtime": runtime,
        },
        "recursion_limit": max(30, max_steps * 4 + 10),
    }

    # 若同一 thread_id 跨轮修订，记录本轮前 trace 偏移量以便返回本轮独立 trace，同时在 Checkpointer 中保留完整线程轨迹
    prev_state = await graph.aget_state({"configurable": {"thread_id": resolved_thread_id}})
    prev_values = (prev_state.values or {}) if prev_state else {}
    prev_trace_len = len(prev_values.get("trace") or [])
    prev_turns = int(prev_values.get("turn_count") or 0)

    initial_state: TripAgentState = {
        "mode": mode,
        "step": 0,
        "max_steps": max_steps,
        "max_context_chars": max_context_chars,
        "messages": initial_messages,
        "active_tools": [],
        "pending_calls": [],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "calls": 0, "cache_hits": 0},
        "trace": [],
        "best_itinerary": None,
        "best_checks": [],
        "submitted_itinerary": None,
        "submitted_checks": [],
        "summary_note": "",
        "status": "",
        "error": "",
        "turn_count": prev_turns,
    }

    final_state = await graph.ainvoke(initial_state, config=invoke_config)
    latest_snapshot = await graph.aget_state({"configurable": {"thread_id": resolved_thread_id}})
    checkpoint_id = (
        (latest_snapshot.config.get("configurable") or {}).get("checkpoint_id", "")
        if latest_snapshot is not None
        else ""
    )

    run_trace = list(final_state.get("trace") or [])[prev_trace_len:]
    itinerary = final_state.get("submitted_itinerary") or final_state.get("best_itinerary")
    checks = (
        list(final_state.get("submitted_checks") or [])
        if final_state.get("submitted_itinerary") is not None
        else list(final_state.get("best_checks") or [])
    )
    status = str(final_state.get("status") or ("success" if final_state.get("submitted_itinerary") else "error"))

    result: dict[str, Any] = {
        "itinerary": itinerary,
        "checks": checks,
        "status": status,
        "usage": dict(final_state.get("usage") or {}),
        "trace": run_trace,
        "summary_note": str(final_state.get("summary_note") or toolbox.summary_note),
        "tool_calls": sum(1 for item in run_trace if item.get("node") == "tool"),
        "graph_engine": "langgraph",
        "thread_id": resolved_thread_id,
        "checkpoint_id": checkpoint_id,
        "turn_count": int(final_state.get("turn_count") or 1),
    }
    if final_state.get("error"):
        result["error"] = str(final_state["error"])
    return result
