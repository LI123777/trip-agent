# -*- coding: utf-8 -*-
"""跨平台后台启动器：把子进程完全脱离父进程，并写日志、返回 PID。

Windows 一键启动脚本用它启动 uvicorn / Vite，避免 PowerShell 因输出重定向
等待子进程而卡住，同时保留 backend.log / frontend.log。
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cwd", default=os.getcwd())
    parser.add_argument("--stdout", default="")
    parser.add_argument("--stderr", default="")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("missing command", file=sys.stderr)
        return 2

    cwd = os.path.abspath(args.cwd)
    stdout = open(args.stdout, "ab") if args.stdout else subprocess.DEVNULL
    stderr = open(args.stderr, "ab") if args.stderr else subprocess.DEVNULL
    kwargs: dict = {
        "cwd": cwd,
        "stdin": subprocess.DEVNULL,
        "stdout": stdout,
        "stderr": stderr,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NO_WINDOW
        )
    else:
        kwargs["start_new_session"] = True

    process = subprocess.Popen(command, **kwargs)
    print(process.pid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
