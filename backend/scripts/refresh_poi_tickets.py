# -*- coding: utf-8 -*-
"""批量刷新本地 59 城 POI 门票价格（权威门票表 + 智能免费/分类规则 + 可选百炼联网核价）。

用法：
    cd d:\agent_program\trip-agent\backend
    python scripts/refresh_poi_tickets.py
    python scripts/refresh_poi_tickets.py --dry-run
    python scripts/refresh_poi_tickets.py --web-verify --cities 北京 杭州 西安 --limit-per-city 8
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import DATA_DIR
from app.utils.ticket_pricing import resolve_ticket_price, web_search_spot_tickets


def refresh_all(
    *,
    dry_run: bool = False,
    web_verify: bool = False,
    cities: list[str] | None = None,
    limit_per_city: int = 8,
) -> dict[str, int]:
    """遍历 backend/data/poi/*.json 刷新全部 POI 的 ticket_cny / ticket_source / assumed_fields。"""
    poi_dir = DATA_DIR / "poi"
    target_cities = {c.strip().rstrip("市") for c in (cities or []) if c.strip()}
    source_counter: Counter[str] = Counter()
    total_pois = 0
    changed_pois = 0
    zero_count = 0
    files_updated = 0

    for path in sorted(poi_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list) or not data:
            continue
        city = str(data[0].get("city") or "").strip()
        if target_cities and city.rstrip("市") not in target_cities:
            continue

        # 可选：先对未命中权威表的非美食景点调用百炼联网批量核价并写入 14 天磁盘缓存
        if web_verify:
            pending_names: list[str] = []
            for poi in data:
                if poi.get("category") == "food":
                    continue
                _, src, _ = resolve_ticket_price(
                    city,
                    str(poi.get("name") or ""),
                    str(poi.get("category") or ""),
                    amap_type=str(poi.get("amap_type") or ""),
                    typecode=str(poi.get("typecode") or ""),
                )
                if src == "rule_estimated":
                    name = str(poi.get("name") or "").strip()
                    if name and name not in pending_names:
                        pending_names.append(name)
            if pending_names:
                batch = pending_names[: max(1, limit_per_city)]
                hits = web_search_spot_tickets(city, batch)
                print(f"  [web-verify] {city}: queried {len(batch)}, verified {len(hits)}")

        file_changed = False
        for poi in data:
            total_pois += 1
            old_price = poi.get("ticket_cny")
            new_price, source, note = resolve_ticket_price(
                city,
                str(poi.get("name") or ""),
                str(poi.get("category") or ""),
                amap_type=str(poi.get("amap_type") or ""),
                typecode=str(poi.get("typecode") or ""),
            )
            new_price_num = int(new_price) if float(new_price).is_integer() else round(float(new_price), 1)
            source_counter[source] += 1
            if new_price_num == 0:
                zero_count += 1

            assumed = [f for f in (poi.get("assumed_fields") or []) if f != "ticket_cny"]
            if source not in ("catalog_verified", "web_search_cached", "amap_cost", "free_food"):
                assumed.append("ticket_cny")

            if (
                old_price != new_price_num
                or poi.get("ticket_source") != source
                or poi.get("assumed_fields") != assumed
            ):
                poi["ticket_cny"] = new_price_num
                poi["ticket_source"] = source
                if note:
                    poi["ticket_note"] = note
                elif "ticket_note" in poi:
                    poi.pop("ticket_note", None)
                poi["assumed_fields"] = assumed
                changed_pois += 1
                file_changed = True

        if file_changed and not dry_run:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            files_updated += 1

    print(f"扫描 POI 总数: {total_pois} | 更新: {changed_pois} | 写回文件: {files_updated} | 免费点位: {zero_count}")
    print("来源分布:")
    for src, cnt in source_counter.most_common():
        print(f"  {src:20s}: {cnt} ({cnt / max(total_pois, 1) * 100:.1f}%)")
    return dict(source_counter)


def main() -> int:
    parser = argparse.ArgumentParser(description="刷新本地 POI 门票价格")
    parser.add_argument("--dry-run", action="store_true", help="仅统计不写盘")
    parser.add_argument("--web-verify", action="store_true", help="对未收录收费景点启用百炼联网核价")
    parser.add_argument("--cities", nargs="*", default=None, help="仅处理指定城市")
    parser.add_argument("--limit-per-city", type=int, default=8, help="每城最多联网核查景点数")
    args = parser.parse_args()
    refresh_all(
        dry_run=args.dry_run,
        web_verify=args.web_verify,
        cities=args.cities,
        limit_per_city=args.limit_per_city,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
