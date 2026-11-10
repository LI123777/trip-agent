# -*- coding: utf-8 -*-
"""补全 / 校验 POI 元数据：duration_min / ticket_cny / open/close + 质量报告。

幂等：可重复运行；缺字段补默认值，并在 assumed_fields 里标注。
用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/label_poi_metadata.py
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
POI_DIR = PROJECT / "backend" / "data" / "poi"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

CITY_FILES = {"北京": "110000.json", "成都": "510100.json"}


def _cities_file() -> dict[str, str]:
    import json as _json

    cities_path = PROJECT / "backend" / "data" / "cities.json"
    if not cities_path.exists():
        return {}
    payload = _json.loads(cities_path.read_text(encoding="utf-8"))
    return {entry["adcode"]: entry["city"] for entry in (payload.get("cities") or [])}
REQUIRED_FIELDS = ("id", "name", "city", "lat", "lon", "category", "open", "close", "duration_min", "ticket_cny")
DEFAULT_DURATION = {"attraction": 120, "museum": 150, "park": 90, "food": 60, "art": 90, "night": 90}
DEFAULT_TICKET = {"attraction": 50, "museum": 60, "park": 0, "food": 0, "art": 40, "night": 30}
DEFAULT_OPEN = ("09:00", "17:00")
CATEGORY_INTEREST = {"food": "美食", "art": "艺术", "night": "夜景"}

# 把高德 POI 类型/名称映射到用户的兴趣词表（供 interest_match 断言使用）
INTEREST_RULES = {
    "历史": ("博物馆", "纪念馆", "遗址", "故居", "寺", "庙", "塔", "宫", "陵", "长城", "古镇", "古城",
             "文化", "祠", "陵园", "革命", "会址", "旧址", "门", "楼"),
    "自然": ("公园", "山", "湖", "森林", "植物园", "动物园", "湿地", "自然", "风景", "景区",
             "峡谷", "瀑布", "河", "岛"),
    "艺术": ("美术", "艺术", "展览", "剧院", "音乐", "画", "雕塑"),
    "亲子": ("游乐", "亲子", "动物园", "海洋", "科技馆", "儿童", "乐园"),
    "美食": ("美食", "小吃", "餐", "市场", "夜市"),
    "夜景": ("夜景", "灯光", "夜游"),
}


def enrich_interests(poi: dict) -> list[str]:
    """根据名称/高德类型给 POI 补充兴趣标签。"""
    text = " ".join(
        [
            str(poi.get("name") or ""),
            str(poi.get("amap_type") or ""),
            " ".join(poi.get("tags") or []),
        ]
    )
    tags = list(poi.get("tags") or [])
    added: list[str] = []
    for interest, keywords in INTEREST_RULES.items():
        if interest in tags:
            continue
        if any(keyword in text for keyword in keywords):
            tags.append(interest)
            added.append(interest)
    category_interest = CATEGORY_INTEREST.get(poi.get("category") or "")
    if category_interest and category_interest not in tags:
        tags.append(category_interest)
        added.append(category_interest)
    poi["tags"] = tags[:10]
    return added



def fix_split_hours(poi: dict) -> bool:
    """分时段营业（如 10:00-14:00 17:00-21:00）按「首段开始 ~ 末段结束」处理。

    CP-SAT 排序与 time_feasible 只支持单区间；分时段原样会误判为下午关门。
    """
    raw = str(poi.get("open_raw") or "")
    ranges = re.findall(r"(\d{1,2}):(\d{2})\s*[-–~至]\s*(\d{1,2}):(\d{2})", raw)
    if len(ranges) < 2:
        return False
    first, last = ranges[0], ranges[-1]
    open_h, open_m = int(first[0]), int(first[1])
    close_h, close_m = int(last[2]), int(last[3])
    if close_h * 60 + close_m <= open_h * 60 + open_m:
        return False
    poi["open"] = f"{open_h:02d}:{open_m:02d}"
    poi["close"] = f"{close_h:02d}:{close_m:02d}"
    poi["open_source"] = "amap_split"
    return True


def ensure_metadata(poi: dict) -> list[str]:
    """补全缺失字段，返回本次补全的字段名。"""
    filled: list[str] = []
    category = poi.get("category") or "attraction"
    poi["category"] = category

    fix_split_hours(poi)
    if not poi.get("duration_min"):
        poi["duration_min"] = DEFAULT_DURATION.get(category, 120)
        filled.append("duration_min")
    if poi.get("ticket_cny") is None or poi.get("ticket_cny") == "":
        poi["ticket_cny"] = DEFAULT_TICKET.get(category, 0)
        filled.append("ticket_cny")
    if not poi.get("open") or not poi.get("close"):
        poi["open"], poi["close"] = DEFAULT_OPEN
        poi["open_source"] = "assumed"
        filled.extend(["open", "close"])

    assumed = set(poi.get("assumed_fields") or [])
    assumed.update({"duration_min", "ticket_cny"})
    if poi.get("open_source") in ("assumed", "amap_split"):
        assumed.update({"open", "close"})
    poi["assumed_fields"] = sorted(assumed)
    return filled


def validate(poi: dict) -> list[str]:
    problems = [field for field in REQUIRED_FIELDS if poi.get(field) in (None, "")]
    if not (70 < float(poi.get("lon", 0)) < 140 and 15 < float(poi.get("lat", 0)) < 55):
        problems.append("lonlat_out_of_range")
    if poi.get("close") and poi.get("open") and poi["close"] <= poi["open"]:
        problems.append("open_close_order")
    return problems


def main() -> int:
    if not POI_DIR.exists():
        print(f"POI 目录不存在：{POI_DIR}（先跑 fetch_pois.py）")
        return 1

    lines = ["# POI 元数据质量报告", "", f"生成时间: {datetime.now(timezone.utc).isoformat()}", ""]
    total_all = 0
    adcode_to_city = _cities_file()
    for path in sorted(POI_DIR.glob("*.json")):
        city = adcode_to_city.get(path.stem, path.stem)
        if not path.exists():
            print(f"[skip] 缺少 {path}")
            continue
        pois = json.loads(path.read_text(encoding="utf-8"))
        filled_count: dict[str, int] = {}
        problem_count = 0
        categories: dict[str, int] = {}
        open_from_amap = 0
        rating_covered = 0
        enriched_count = 0
        interest_covered = 0
        dedup: dict[str, dict] = {}

        for poi in pois:
            for field in ensure_metadata(poi):
                filled_count[field] = filled_count.get(field, 0) + 1
            if enrich_interests(poi):
                enriched_count += 1
            problems = validate(poi)
            if problems:
                problem_count += 1
                print(f"  [warn] {poi.get('id')} problems={problems}")
            categories[poi["category"]] = categories.get(poi["category"], 0) + 1
            if poi.get("open_source") == "amap":
                open_from_amap += 1
            if poi.get("rating") is not None:
                rating_covered += 1
            if set(poi.get("tags") or []) & set(INTEREST_RULES):
                interest_covered += 1
            dedup[poi["id"]] = poi

        cleaned = sorted(dedup.values(), key=lambda item: (-(item.get("rating") or 0), item["name"]))
        path.write_text(json.dumps(cleaned, ensure_ascii=False, indent=1), encoding="utf-8")
        total = len(cleaned)
        total_all += total
        print(f"\n[{city}] {total} 条（去重后），写入 {path.name}")
        print(f"  类别分布: {categories}")
        print(f"  营业时间来自高德: {open_from_amap}/{total}")
        print(f"  评分覆盖: {rating_covered}/{total}")
        print(f"  兴趣标签覆盖: {interest_covered}/{total}（本次补充 {enriched_count} 条）")
        print(f"  本次补全字段: {filled_count or '无'}")
        print(f"  校验问题: {problem_count} 条")

        lines.append(f"## {city}")
        lines.append(f"- POI 数: {total}（去重后）")
        lines.append(f"- 类别分布: {categories}")
        lines.append(f"- 营业时间来自高德: {open_from_amap}/{total}")
        lines.append(f"- 评分覆盖: {rating_covered}/{total}")
        lines.append(f"- 兴趣标签覆盖: {interest_covered}/{total}（本次补充 {enriched_count} 条）")
        lines.append(f"- 本次补全字段: {filled_count or '无'}")
        lines.append(f"- 校验问题: {problem_count} 条")
        lines.append("- duration_min / ticket_cny 为启发式假设；open_source=assumed 表示营业时间为默认值")
        lines.append("")

    report = POI_DIR / "_quality_report.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n质量报告已更新: {report}")
    print(f"总计: {total_all} 条 POI")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
