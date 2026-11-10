# -*- coding: utf-8 -*-
"""预计算各城交通时间矩阵（haversine × 道路系数 ÷ 市区速度）。

产出：
- backend/data/matrices/{adcode}.json  每个城市一份（键 "poi_id->poi_id": 分钟）
- backend/data/matrices/_summary.md    统计

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/build_travel_matrix.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
BACKEND = PROJECT / "backend"
DATA_DIR = BACKEND / "data"
POI_DIR = DATA_DIR / "poi"
MATRICES_DIR = DATA_DIR / "matrices"
CITIES_FILE = DATA_DIR / "cities.json"

sys.path.insert(0, str(BACKEND))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from app.utils.time_grid import CITY_SPEED_KMH, ROAD_FACTOR, haversine_km, travel_minutes  # noqa: E402


def load_adcode_city() -> dict[str, str]:
    if not CITIES_FILE.exists():
        return {}
    payload = json.loads(CITIES_FILE.read_text(encoding="utf-8"))
    return {entry["adcode"]: entry["city"] for entry in (payload.get("cities") or [])}


def main() -> int:
    if not POI_DIR.exists():
        print(f"POI 目录不存在：{POI_DIR}（先跑 fetch_pois.py）")
        return 1
    MATRICES_DIR.mkdir(parents=True, exist_ok=True)
    adcode_to_city = load_adcode_city()
    summary_lines = ["# 交通矩阵统计", "", f"生成时间: {datetime.now(timezone.utc).isoformat()}", ""]
    total_edges = 0
    city_count = 0

    for path in sorted(POI_DIR.glob("*.json")):
        adcode = path.stem
        city = adcode_to_city.get(adcode, adcode)
        pois = json.loads(path.read_text(encoding="utf-8"))
        if len(pois) < 2:
            print(f"[skip] {city}: POI 不足 2 条")
            continue
        matrix: dict[str, int] = {}
        minutes_list: list[int] = []
        for source in pois:
            for target in pois:
                if source["id"] == target["id"]:
                    continue
                distance = haversine_km(source["lat"], source["lon"], target["lat"], target["lon"])
                minutes = travel_minutes(distance)
                matrix[f"{source['id']}->{target['id']}"] = minutes
                minutes_list.append(minutes)
        (MATRICES_DIR / f"{adcode}.json").write_text(json.dumps(matrix, ensure_ascii=False), encoding="utf-8")
        total_edges += len(matrix)
        city_count += 1
        minutes_list.sort()
        average = sum(minutes_list) / len(minutes_list)
        median = minutes_list[len(minutes_list) // 2]
        summary_lines.append(
            f"- {city} ({adcode}): {len(pois)} POI, {len(matrix)} 边, 平均 {average:.1f} 分钟, 中位 {median}, 范围 {minutes_list[0]}~{minutes_list[-1]}"
        )
        print(f"[{city}] {len(pois)} POI -> {len(matrix)} 条有向边")

    summary_lines += [
        "",
        f"- 城市数: {city_count}",
        f"- 总有向边: {total_edges}",
        f"- 参数: haversine × {ROAD_FACTOR} 道路系数 ÷ {CITY_SPEED_KMH} km/h",
    ]
    (MATRICES_DIR / "_summary.md").write_text("\n".join(summary_lines), encoding="utf-8")
    print(f"\n矩阵目录: {MATRICES_DIR}（{city_count} 城，{total_edges} 条边）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
