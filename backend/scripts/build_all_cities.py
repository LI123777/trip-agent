# -*- coding: utf-8 -*-
"""一键构建多城市数据：抓 POI -> 补美食/艺术/夜景 -> 标注 -> 交通矩阵 -> 城市覆盖自检。

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/build_all_cities.py
日志：backend/data/build_all_cities.log
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
LOG_PATH = BACKEND / "data" / "build_all_cities.log"
STEPS = [
    ("抓取基础 POI", BACKEND / "scripts" / "fetch_pois.py"),
    ("补充美食/艺术/夜景", BACKEND / "scripts" / "fetch_extra_pois.py"),
    ("标注元数据", BACKEND / "scripts" / "label_poi_metadata.py"),
    ("补充景点图片", BACKEND / "scripts" / "fetch_poi_photos.py"),
    ("补齐缺失图片", BACKEND / "scripts" / "fetch_missing_poi_photos.py"),
    ("构建交通矩阵", BACKEND / "scripts" / "build_travel_matrix.py"),
    ("抓取酒店名录", BACKEND / "scripts" / "fetch_hotels.py"),
    ("城市覆盖自检", BACKEND / "scripts" / "city_coverage.py"),
]


def main() -> int:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as log:
        def write(text: str) -> None:
            print(text, flush=True)
            log.write(text + "\n")
            log.flush()

        write(f"===== build_all_cities start {time.strftime('%Y-%m-%d %H:%M:%S')} =====")
        for index, (name, script) in enumerate(STEPS, start=1):
            write(f"\n[{index}/{len(STEPS)}] {name}: {script.name}")
            started = time.time()
            process = subprocess.run(
                [sys.executable, str(script)],
                cwd=str(BACKEND),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            output = process.stdout or ""
            log.write(output)
            log.flush()
            tail = "\n".join(output.splitlines()[-6:])
            write(tail)
            write(f"[{index}/{len(STEPS)}] {name} exit={process.returncode} 耗时={time.time() - started:.1f}s")
            if process.returncode != 0:
                write("构建失败，停止。")
                return process.returncode
        write(f"\n===== build_all_cities done {time.strftime('%Y-%m-%d %H:%M:%S')} =====")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
