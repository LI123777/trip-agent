# -*- coding: utf-8 -*-
"""为本地 58 城生成「本地攻略」（不含小红书专属的 10 城），用于 RAG。

规则：
- 本地数据 58 城（cities_local.json）中，已有小红书专属攻略的 10 城跳过（保留 XHS 更高质量）；
- 其余 48 城用高德 POI 真实名称/评分/地址自动整理成 3 节攻略；
- 全国其余城市不进本地攻略，RAG 回退通用指南（符合“本地攻略只含之前的 58 个城市”）。

产出：
- data/guides/local_{city}.md
- data/guides/_meta.json（platform=本地数据）
"""
from __future__ import annotations

import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
BACKEND = PROJECT / "backend"
DATA_DIR = BACKEND / "data"
GUIDES_DIR = DATA_DIR / "guides"
META_PATH = GUIDES_DIR / "_meta.json"
LOCAL_CITIES = DATA_DIR / "cities_local.json"
XHS_NOTES = DATA_DIR / "xhs_notes.json"


def load_cities() -> list[dict]:
    return list(json.loads(LOCAL_CITIES.read_text(encoding="utf-8")).get("cities") or [])


def xhs_cities() -> set[str]:
    if not XHS_NOTES.exists():
        return set()
    payload = json.loads(XHS_NOTES.read_text(encoding="utf-8"))
    return {item["city"] for item in payload.get("cities") or []}


def load_pois(city: str, adcode: str) -> list[dict]:
    path = DATA_DIR / "poi" / f"{adcode}.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def top(pois: list[dict], category: str, count: int) -> list[dict]:
    items = [poi for poi in pois if poi.get("category") == category]
    items.sort(key=lambda poi: (-(poi.get("rating") or 0), poi["name"]))
    return items[:count]


def poi_line(poi: dict) -> str:
    rating = f"⭐{poi.get('rating')}" if poi.get("rating") else "评分暂无"
    ticket = poi.get("ticket_cny") or 0
    address = poi.get("address") or ""
    return f"- {poi['name']}（{rating}，门票 ¥{ticket}）{('：' + address) if address else ''}"


def build_markdown(city: str, pois: list[dict]) -> str:
    lines = [
        f"# {city} 本地攻略（基于高德 POI 数据）",
        "",
        "> 说明：由本地 POI 的真实名称/评分/地址自动整理，用于行程提示；预约与营业信息以官方为准。",
        "",
    ]
    sections = [
        ("必去景点", top(pois, "attraction", 3)),
        ("博物馆 / 艺术", top(pois, "museum", 2) + top(pois, "art", 1)),
        ("公园与自然", top(pois, "park", 2)),
        ("美食与夜景", top(pois, "food", 2) + top(pois, "night", 1)),
    ]
    for heading, items in sections:
        lines.append(f"## {heading}")
        lines.append("")
        if items:
            lines.extend(poi_line(poi) for poi in items)
        else:
            lines.append("- 暂无本地数据")
        lines.append("")
    lines.append("## 预约与行程建议")
    lines.append("")
    lines.append("- 热门博物馆/纪念馆通常需要提前 1–3 天在官方渠道实名预约，周一多数闭馆；")
    lines.append("- 市内优先地铁 + 打车，早晚高峰跨区预留时间；每天 2–3 个景点 + 1 个美食点较舒适；")
    lines.append("- 以上景点按本地 POI 评分与类别挑选，可在行程生成后按兴趣替换。")
    lines.append("")
    lines.append("## 参考来源")
    lines.append("")
    lines.append("- 高德地图 POI（本地数据，非实时门票/营业信息）")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    GUIDES_DIR.mkdir(parents=True, exist_ok=True)
    meta: dict = {}
    if META_PATH.exists():
        try:
            meta = json.loads(META_PATH.read_text(encoding="utf-8"))
        except ValueError:
            meta = {}
    xhs = xhs_cities()
    count = 0
    for entry in load_cities():
        city, adcode = entry["city"], entry["adcode"]
        if city in xhs:
            continue
        pois = load_pois(city, adcode)
        if not pois:
            print(f"[skip] {city}: 无 POI 数据")
            continue
        filename = f"local_{city}.md"
        (GUIDES_DIR / filename).write_text(build_markdown(city, pois), encoding="utf-8")
        meta[filename] = {
            "platform": "本地数据",
            "source_url": "",
            "title": f"{city}本地攻略",
            "note": "基于高德 POI 自动整理，非实时信息",
        }
        count += 1
        print(f"写入 {filename}（{len(pois)} POI）")
    META_PATH.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n本地攻略 {count} 城；小红书专属 {len(xhs)} 城；共 {count + len(xhs)} 城（本地 58 城范围）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
