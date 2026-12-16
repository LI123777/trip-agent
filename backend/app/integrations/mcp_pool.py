# -*- coding: utf-8 -*-
"""MCP 长连接池、熔断器与动态工具发现桥接。

解决的问题：
1. 避免每次调用都 spawn/kill 子进程（省去 Python/Node 冷启动与 JSON-RPC 握手开销）；
2. 子进程异常退出时自动重连一次；
3. 连续失败达到阈值后触发熔断（fast-fail），防止外部故障拖垮主链路；
4. 通过 tools/list 动态发现 MCP 工具并转换为 OpenAI function calling schema 挂载到 Agent。
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field

from app.integrations.mcp_client import MCPClient, MCPError, parse_command


def _safe_identifier(raw: str) -> str:
    """将服务名或工具名清洗为仅含字母数字下划线的合法 OpenAI tool 标识符片段。"""
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", str(raw or "mcp")).strip("_")
    return cleaned or "mcp"


@dataclass
class CircuitBreaker:
    failure_threshold: int = 3
    recovery_timeout_sec: float = 60.0
    consecutive_failures: int = 0
    opened_at: float | None = None
    total_calls: int = 0
    total_failures: int = 0

    @property
    def state(self) -> str:
        """返回熔断器当前三态：closed（正常）/ open（冷却快失败）/ half_open（冷却到期允许试探）。"""
        if self.opened_at is None:
            return "closed"
        if time.time() - self.opened_at >= self.recovery_timeout_sec:
            return "half_open"
        return "open"

    def allow_request(self) -> bool:
        """判断当前是否放行请求（仅熔断 open 期内直接拒绝）。"""
        return self.state != "open"

    def record_success(self) -> None:
        """记录成功调用并重置连续失败计数与熔断时间戳（恢复 closed）。"""
        self.total_calls += 1
        self.consecutive_failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        """记录失败调用；连续失败达到阈值时开启熔断进入冷却期。"""
        self.total_calls += 1
        self.total_failures += 1
        self.consecutive_failures += 1
        if self.consecutive_failures >= self.failure_threshold:
            self.opened_at = time.time()


@dataclass
class _ServerSlot:
    name: str
    command: tuple[str, ...]
    timeout: float
    client: MCPClient | None = None
    tools_cache: list[dict] | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)


class MCPConnectionPool:
    def __init__(self, *, failure_threshold: int = 3, recovery_timeout_sec: float = 60.0) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_timeout_sec = recovery_timeout_sec
        self._guard = threading.Lock()
        self._slots: dict[tuple[str, ...], _ServerSlot] = {}

    def _normalize_command(self, command: str | list[str] | tuple[str, ...]) -> tuple[str, ...]:
        """将命令字符串或参数列表规范化为可哈希元组，用作连接池槽位缓存键。"""
        if isinstance(command, str):
            return tuple(parse_command(command))
        return tuple(str(part) for part in command)

    def _get_slot(self, command: str | list[str] | tuple[str, ...], *, name: str = "", timeout: float = 6.0) -> _ServerSlot:
        """线程安全获取或创建指定命令对应的常驻服务槽位（含独立互斥锁与熔断器）。"""
        key = self._normalize_command(command)
        with self._guard:
            slot = self._slots.get(key)
            if slot is None:
                slot = _ServerSlot(
                    name=_safe_identifier(name or f"srv_{len(self._slots) + 1}"),
                    command=key,
                    timeout=timeout,
                    breaker=CircuitBreaker(
                        failure_threshold=self.failure_threshold,
                        recovery_timeout_sec=self.recovery_timeout_sec,
                    ),
                )
                self._slots[key] = slot
            elif name:
                slot.name = _safe_identifier(name)
            return slot

    def _ensure_client(self, slot: _ServerSlot) -> MCPClient:
        """确保槽位内存在存活的 MCPClient；若原进程已退出则清理并重建握手。"""
        if slot.client is not None and slot.client.is_alive():
            return slot.client
        if slot.client is not None:
            slot.client.close()
        client = MCPClient(list(slot.command), timeout=slot.timeout)
        client.open()
        slot.client = client
        return client

    def _run_with_reconnect(self, slot: _ServerSlot, fn):
        """在槽位锁与熔断保护下执行 MCP 操作：首次失败自动关闭并重连试一次，二次失败计入熔断。"""
        with slot.lock:
            if not slot.breaker.allow_request():
                raise MCPError(f"MCP server '{slot.name}' circuit breaker is open")
            last_error: Exception | None = None
            for attempt in range(2):
                try:
                    client = self._ensure_client(slot)
                    result = fn(client)
                    slot.breaker.record_success()
                    return result
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    if slot.client is not None:
                        slot.client.close()
                        slot.client = None
                    slot.tools_cache = None
                    if attempt == 1:
                        slot.breaker.record_failure()
                        raise MCPError(f"MCP '{slot.name}' call failed: {last_error}") from exc
            raise MCPError(f"MCP '{slot.name}' call failed: {last_error}")

    def list_tools(
        self,
        command: str | list[str] | tuple[str, ...],
        *,
        server_name: str = "",
        timeout: float = 6.0,
        refresh: bool = False,
    ) -> list[dict]:
        """获取指定 MCP Server 的工具清单，进程存活期间优先命中槽位内存缓存。"""
        slot = self._get_slot(command, name=server_name, timeout=timeout)
        if not refresh and slot.tools_cache is not None and slot.client is not None and slot.client.is_alive():
            return list(slot.tools_cache)
        tools = self._run_with_reconnect(slot, lambda client: client.list_tools())
        slot.tools_cache = list(tools)
        return list(tools)

    def call_tool(
        self,
        command: str | list[str] | tuple[str, ...],
        tool_name: str,
        arguments: dict,
        *,
        server_name: str = "",
        timeout: float = 6.0,
    ) -> dict:
        """通过连接池复用常驻进程调用指定 MCP 工具（自带断线重连与熔断保护）。"""
        slot = self._get_slot(command, name=server_name, timeout=timeout)
        return self._run_with_reconnect(slot, lambda client: client.call_tool(tool_name, arguments))

    def discover_openai_tools(
        self,
        servers: dict[str, str | list[str]],
        *,
        timeout: float = 6.0,
    ) -> tuple[list[dict], dict[str, tuple[str, str, tuple[str, ...]]]]:
        """遍历已配置 MCP server，动态发现工具并转换为 OpenAI tools schema 与路由表。"""
        schemas: list[dict] = []
        routing: dict[str, tuple[str, str, tuple[str, ...]]] = {}
        for raw_name, command in servers.items():
            server_name = _safe_identifier(raw_name)
            cmd_tuple = self._normalize_command(command)
            if not cmd_tuple:
                continue
            try:
                tools = self.list_tools(cmd_tuple, server_name=server_name, timeout=timeout)
            except Exception:  # noqa: BLE001  单个 MCP 不可用不影响主流程
                continue
            for tool in tools:
                orig_name = str(tool.get("name") or "").strip()
                if not orig_name:
                    continue
                namespaced = f"mcp__{server_name}__{_safe_identifier(orig_name)}"
                params = tool.get("inputSchema")
                if not isinstance(params, dict):
                    params = {"type": "object", "properties": {}}
                schemas.append(
                    {
                        "type": "function",
                        "function": {
                            "name": namespaced,
                            "description": f"[MCP:{server_name}] {tool.get('description') or orig_name}",
                            "parameters": params,
                        },
                    }
                )
                routing[namespaced] = (server_name, orig_name, cmd_tuple)
        return schemas, routing

    def status(self) -> dict:
        """汇总所有已登记 MCP 槽位的存活状态、PID、熔断状态与累计调用统计（供监控端点展示）。"""
        with self._guard:
            slots = list(self._slots.values())
        servers_info = []
        for slot in slots:
            servers_info.append(
                {
                    "name": slot.name,
                    "alive": bool(slot.client and slot.client.is_alive()),
                    "pid": slot.client.pid if slot.client else None,
                    "circuit_state": slot.breaker.state,
                    "consecutive_failures": slot.breaker.consecutive_failures,
                    "total_calls": slot.breaker.total_calls,
                    "total_failures": slot.breaker.total_failures,
                    "tools": [tool.get("name") for tool in (slot.tools_cache or [])],
                }
            )
        return {"connected_servers": sum(1 for item in servers_info if item["alive"]), "servers": servers_info}

    def close_all(self) -> None:
        """关闭连接池内全部常驻 MCP 子进程并清空槽位缓存（应用退出或测试清理时调用）。"""
        with self._guard:
            slots = list(self._slots.values())
            self._slots.clear()
        for slot in slots:
            with slot.lock:
                if slot.client is not None:
                    slot.client.close()
                    slot.client = None
                slot.tools_cache = None


mcp_pool = MCPConnectionPool()


def configured_agent_mcp_servers() -> dict[str, list[str]]:
    """读取可供 Agent 动态挂载的 MCP servers 配置。

    - AGENT_MCP_SERVERS: JSON 对象（{"amap": "npx ...", "demo": "python -m ..."}）或单条命令字符串；
    - AGENT_ENABLE_DEMO_MCP=1: 自动挂载内置 mcp_demo_server 便于离线/面试演示。
    """
    servers: dict[str, list[str]] = {}
    raw = os.getenv("AGENT_MCP_SERVERS", "").strip()
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                for name, cmd in parsed.items():
                    cmd_list = parse_command(cmd) if isinstance(cmd, str) else [str(item) for item in (cmd or [])]
                    if cmd_list:
                        servers[_safe_identifier(name)] = cmd_list
            elif isinstance(parsed, list):
                for idx, cmd in enumerate(parsed, start=1):
                    cmd_list = parse_command(cmd) if isinstance(cmd, str) else [str(item) for item in (cmd or [])]
                    if cmd_list:
                        servers[f"ext_{idx}"] = cmd_list
        except ValueError:
            cmd_list = parse_command(raw)
            if cmd_list:
                servers["ext_1"] = cmd_list

    enable_live = os.getenv("AGENT_ENABLE_LIVE_MCP", "0").lower() in ("1", "true", "yes", "on")
    if enable_live and "travel_live" not in servers:
        servers["travel_live"] = [sys.executable, "-m", "app.integrations.mcp_travel_server"]

    railway_cmd = os.getenv("RAILWAY_MCP_CMD", "").strip()
    if enable_live and railway_cmd and "railway" not in servers:
        cmd_list = parse_command(railway_cmd)
        if cmd_list:
            servers["railway"] = cmd_list

    enable_demo = os.getenv("AGENT_ENABLE_DEMO_MCP", "0").lower() in ("1", "true", "yes", "on")
    if enable_demo and "demo" not in servers:
        servers["demo"] = [sys.executable, "-m", "app.integrations.mcp_demo_server"]
    return servers
