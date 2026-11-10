"""V2 行程渲染：matplotlib 离线出图（不依赖地图瓦片）。"""
from __future__ import annotations

from pathlib import Path


def render_itinerary_png(itinerary: dict, pois: dict, out_path: str | Path) -> Path:
    """每天一种颜色，散点 + 连线 + 名称标注；无 matplotlib 时抛错由调用方降级。"""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(10, 7))
    for day in itinerary.get("days", []):
        pts = [pois[spot["poi_id"]] for spot in day.get("spots", []) if spot["poi_id"] in pois]
        if not pts:
            continue
        lats = [poi["lat"] for poi in pts]
        lons = [poi["lon"] for poi in pts]
        ax.plot(lons, lats, marker="o", label=f"Day {day['day']}")
        for poi, lon, lat in zip(pts, lons, lats):
            ax.annotate(poi["name"], (lon, lat), fontsize=8)
    ax.set_xlabel("longitude")
    ax.set_ylabel("latitude")
    ax.set_title("Trip itinerary")
    ax.legend()
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return out
