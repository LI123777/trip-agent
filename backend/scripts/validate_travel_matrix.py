# -*- coding: utf-8 -*-
"""用 OSRM 公共 demo 抽样校验交通矩阵误差（MAE）。

注意：POI 坐标来自高德（GCJ-02），OSRM 使用 WGS-84，两者有约 50–700m 偏移，
因此校验结果只用于量级参考，不代表精确路径时间。

产出 backend/data/travel_matrix_validation.json
用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/validate_travel_matrix.py --city 北京 --pairs 5
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT / "backend" / "data"
POI_DIR = DATA_DIR / "poi"
MATRICES_DIR = DATA_DIR / "matrices"
OUT_PATH = DATA_DIR / "travel_matrix_validation.json"
OSRM_URL = "https://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

import requests  # noqa: E402


def load_city_map() -> dict[str, str]:
    cities_path = DATA_DIR / "cities.json"
    if not cities_path.exists():
        return {"北京": "110000"}
    payload = json.loads(cities_path.read_text(encoding="utf-8"))
    return {entry["city"]: entry["adcode"] for entry in (payload.get("cities") or [])}


def osrm_minutes(source: dict, target: dict) -> float | None:
    url = OSRM_URL.format(lon1=source["lon"], lat1=source["lat"], lon2=target["lon"], lat2=target["lat"])
    try:
        response = requests.get(url, params={"overview": "false"}, timeout=20)
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        print(f"  [warn] OSRM 失败: {type(exc).__name__}: {exc}")
        return None
    if body.get("code") != "Ok" or not body.get("routes"):
        print(f"  [warn] OSRM 返回异常: {body.get('code')}")
        return None
    return body["routes"][0]["duration"] / 60.0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--city", default="北京", help="城市名（cities.json 中）")
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    city_adcode = load_city_map()
    adcode = city_adcode.get(args.city)
    if adcode is None:
        print(f"未知城市：{args.city}")
        return 1
    poi_path = POI_DIR / f"{adcode}.json"
    matrix_path = MATRICES_DIR / f"{adcode}.json"
    if not poi_path.exists() or not matrix_path.exists():
        print(f"缺少 POI/矩阵：{poi_path} / {matrix_path}")
        return 1
    pois = json.loads(poi_path.read_text(encoding="utf-8"))
    matrix = json.loads(matrix_path.read_text(encoding="utf-8"))

    random.seed(args.seed)
    records = []
    pairs = set()
    while len(pairs) < min(args.pairs, len(pois) * (len(pois) - 1)):
        source = random.choice(pois)
        target = random.choice(pois)
        if source["id"] != target["id"]:
            pairs.add((source["id"], target["id"]))
    for source_id, target_id in pairs:
        source = next(poi for poi in pois if poi["id"] == source_id)
        target = next(poi for poi in pois if poi["id"] == target_id)
        estimated = matrix.get(f"{source_id}->{target_id}")
        actual = osrm_minutes(source, target)
        time.sleep(1.0)
        records.append(
            {
                "city": args.city,
                "source": source["name"],
                "target": target["name"],
                "estimated_min": estimated,
                "osrm_min": round(actual, 1) if actual is not None else None,
                "abs_error_min": round(abs(estimated - actual), 1) if (estimated is not None and actual is not None) else None,
            }
        )
        print(f"  [{args.city}] {records[-1]['source']} -> {records[-1]['target']}: 估算 {estimated}, OSRM {records[-1]['osrm_min']}, 误差 {records[-1]['abs_error_min']}")

    valid = [record for record in records if record["abs_error_min"] is not None]
    payload = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "city": args.city,
            "pair_count": len(records),
            "note": "GCJ-02 vs WGS-84 坐标偏移，仅作量级参考",
            "osrm": "router.project-osrm.org（公共 demo，限流）",
        },
        "records": records,
    }
    if valid:
        errors = sorted(record["abs_error_min"] for record in valid)
        payload["meta"]["mae_min"] = round(sum(errors) / len(errors), 1)
        payload["meta"]["median_abs_error_min"] = errors[len(errors) // 2]
        payload["meta"]["max_abs_error_min"] = errors[-1]
        print(f"\nMAE = {payload['meta']['mae_min']} 分钟 | 中位 {payload['meta']['median_abs_error_min']} 分钟 | 最大 {payload['meta']['max_abs_error_min']} 分钟")
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"写入: {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
