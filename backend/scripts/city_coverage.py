# -*- coding: utf-8 -*-
"""城市覆盖自检：对每个城市用 G3（CP-SAT）生成一条标准请求，验证数据可用 + 硬断言全过。

产出：
- backend/results/city_coverage.json
- backend/results/city_coverage.md
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from app.checks.itinerary import run_all  # noqa: E402
from app.optimizer.cpsat_scheduler import schedule  # noqa: E402
from app.tools.poi_search import load_city_pois, select_candidates  # noqa: E402

DATA_DIR = PROJECT / "data"
RESULTS_DIR = PROJECT / "results"


def load_local_cities() -> list[dict]:
    path = DATA_DIR / "cities_local.json"
    if not path.exists():
        path = DATA_DIR / "cities.json"
    return list(json.loads(path.read_text(encoding="utf-8")).get("cities") or [])


def request_for(city: str) -> dict:
    return {
        "city": city,
        "days": 3,
        "budget_cny": 2500,
        "interests": ["历史", "美食"],
        "constraints": [{"text": "不早起", "kind": "soft"}],
    }


def main() -> int:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    records = []
    for entry in load_local_cities():
        city = entry["city"]
        pois = load_city_pois(city)
        request = request_for(city)
        poi_map = {poi["id"]: poi for poi in pois}
        started = time.time()
        if len(pois) < 10:
            records.append({"city": city, "province": entry.get("province", ""), "poi_count": len(pois),
                            "ok": False, "reason": "insufficient_pois"})
            continue
        result = schedule(request, select_candidates(pois, request, limit=15), poi_map)
        itinerary = result["itinerary"]
        checks = run_all(itinerary, request, poi_map) if itinerary else []
        ok = bool(checks) and all(item["ok"] for item in checks)
        failed = [item["check"] for item in checks if not item["ok"]]
        records.append(
            {
                "city": city,
                "province": entry.get("province", ""),
                "adcode": entry["adcode"],
                "poi_count": len(pois),
                "ok": ok,
                "status": result["status"],
                "solve_ms": int((time.time() - started) * 1000),
                "days": len(itinerary.get("days", [])) if itinerary else 0,
                "spots": sum(len(day.get("spots", [])) for day in (itinerary or {}).get("days", [])),
                "failed_checks": failed,
            }
        )
        print(f"{city}: {'OK' if ok else 'FAIL'} | pois={len(pois)} | {records[-1]['spots']} spots | {records[-1]['solve_ms']}ms")

    ok_count = sum(1 for item in records if item.get("ok"))
    summary = {
        "total_cities": len(records),
        "ok_cities": ok_count,
        "poi_total": sum(item.get("poi_count", 0) for item in records),
        "records": records,
    }
    (RESULTS_DIR / "city_coverage.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["# 城市覆盖自检", "", f"- 城市数：{summary['total_cities']}，通过：{ok_count}",
             f"- POI 总数：{summary['poi_total']}", "", "| 城市 | 省份 | POI | G3 | 耗时 |", "|---|---|---|---|---|"]
    for item in records:
        lines.append(f"| {item['city']} | {item.get('province', '')} | {item.get('poi_count', 0)} | "
                     f"{'✅' if item.get('ok') else '❌'} | {item.get('solve_ms', 0)}ms |")
    (RESULTS_DIR / "city_coverage.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n覆盖: {ok_count}/{summary['total_cities']} | POI 总数: {summary['poi_total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
