# -*- coding: utf-8 -*-
"""轻量 MCP stdio 客户端：启动 command，走 JSON-RPC 2.0（newline-delimited）。

只实现我们需要的子集：initialize / notifications/initialized / tools/list / tools/call。
用于把行程费用查询接到外部 MCP server（12306/携程/自建 demo server 等）。
"""
from __future__ import annotations

import json
import os
import queue
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]


class MCPError(RuntimeError):
    pass


class MCPClient:
    def __init__(self, command: str | list[str], *, timeout: float = 6.0, cwd: str | None = None) -> None:
        self.command = parse_command(command) if isinstance(command, str) else list(command)
        self.timeout = timeout
        self.cwd = cwd or str(BACKEND_DIR)
        self._process: subprocess.Popen | None = None
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._next_id = 1
        self._lock = threading.Lock()

    # ---------- 生命周期 ----------
    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process is not None else None

    def is_alive(self) -> bool:
        """检查底层 MCP 子进程是否仍在运行。"""
        return self._process is not None and self._process.poll() is None

    def open(self) -> "MCPClient":
        """拉起 MCP stdio 子进程、启动读写守护线程并完成 JSON-RPC initialize 握手。"""
        if self.is_alive():
            return self
        self.close()
        self._queue = queue.Queue()
        env = dict(os.environ)
        env.setdefault("PYTHONPATH", str(BACKEND_DIR))
        env.setdefault("PYTHONIOENCODING", "utf-8")
        cmd = list(self.command)
        if os.name == "nt" and cmd and not os.path.exists(cmd[0]):
            resolved = shutil.which(cmd[0])
            if resolved:
                cmd[0] = resolved
        self._process = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=self.cwd,
            env=env,
            bufsize=1,
        )
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        result = self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "trip-agent", "version": "0.1.0"},
            },
        )
        if not result:
            self.close()
            raise MCPError("initialize failed")
        self._notify("notifications/initialized", {})
        return self

    def __enter__(self) -> "MCPClient":
        return self.open()

    def close(self) -> None:
        """优雅终止 MCP 子进程（超时则强制 kill）并释放进程句柄。"""
        if self._process is None:
            return
        try:
            self._process.terminate()
            self._process.wait(timeout=2)
        except Exception:  # noqa: BLE001
            try:
                self._process.kill()
            except Exception:  # noqa: BLE001
                pass
        finally:
            self._process = None

    def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
        self.close()

    # ---------- 读写 ----------
    def _read_stdout(self) -> None:
        """后台守护线程：持续按行读取子进程 stdout 并投递到响应队列，EOF 时写入 None 哨兵。"""
        assert self._process and self._process.stdout
        for line in self._process.stdout:
            self._queue.put(line)
        self._queue.put(None)

    def _read_stderr(self) -> None:
        """后台守护线程：消费子进程 stderr 日志，避免缓冲区写满导致子进程阻塞。"""
        assert self._process and self._process.stderr
        for line in self._process.stderr:
            print(f"[mcp stderr] {line.rstrip()}", file=sys.stderr, flush=True)

    def _send(self, payload: dict) -> None:
        """将 JSON-RPC 消息按行序列化写入子进程 stdin 并立即刷新。"""
        assert self._process and self._process.stdin
        self._process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._process.stdin.flush()

    def _read_response(self, request_id: int, deadline: float) -> dict | None:
        """在截止时间前从响应队列筛选与 request_id 匹配的 JSON-RPC 回复，忽略非 JSON 噪声行。"""
        while time.time() < deadline:
            try:
                line = self._queue.get(timeout=max(0.05, deadline - time.time()))
            except queue.Empty:
                break
            if line is None:
                break
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("id") == request_id:
                return message
        return None

    def _request(self, method: str, params: dict | None = None) -> dict | None:
        """加锁发送带递增 id 的 JSON-RPC 请求并阻塞等待响应；若返回 error 字段则抛出 MCPError。"""
        with self._lock:
            request_id = self._next_id
            self._next_id += 1
            payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}
            self._send(payload)
            response = self._read_response(request_id, time.time() + self.timeout)
        if response is None:
            return None
        if "error" in response:
            raise MCPError(f"{method} error: {response['error']}")
        return response.get("result")

    def _notify(self, method: str, params: dict | None = None) -> None:
        """发送无需回复的 JSON-RPC 单向通知（如 notifications/initialized）。"""
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    # ---------- 工具 ----------
    def list_tools(self) -> list[dict]:
        """向 MCP Server 请求 tools/list，返回工具元数据与 JSON Schema 定义列表。"""
        result = self._request("tools/list", {})
        return (result or {}).get("tools") or []

    def call_tool(self, name: str, arguments: dict) -> dict:
        """调用指定 MCP 工具并将文本 JSON 或 structuredContent 统一规范化为 dict 返回。"""
        result = self._request("tools/call", {"name": name, "arguments": arguments})
        if result is None:
            raise MCPError(f"tool {name} timeout")
        if result.get("isError"):
            raise MCPError(f"tool {name} error: {result}")
        content = result.get("content") or []
        if isinstance(content, list) and content:
            text = content[0].get("text") if isinstance(content[0], dict) else None
            if isinstance(text, str):
                try:
                    parsed = json.loads(text)
                    return parsed if isinstance(parsed, dict) else {"result": parsed}
                except ValueError:
                    return {"text": text}
        structured = result.get("structuredContent")
        if isinstance(structured, dict):
            return structured
        return result


def parse_command(raw: str) -> list[str]:
    """解析 env 里的命令字符串；Windows 下保留路径反斜杠。"""
    if os.name == "nt":
        return [token.strip('"') for token in shlex.split(raw, posix=False)]
    return shlex.split(raw)
