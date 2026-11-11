"""天气工具：和风天气 QWeather（API Host + API KEY），带 Redis 缓存。

接入要点（2026 版）：
- API Host 每个账号唯一，控制台-设置 查看（形如 xxxx.qweatherapi.com）；
  旧的公共域名 devapi.qweather.com / api.qweather.com 已逐步停用（返回 403 INVALID_HOST）。
- 认证：Header X-QW-Api-Key: <key>；长期建议 JWT（Ed25519，见官方文档）。
- 每日预报：GET https://{API Host}/weather/v1/daily/{latitude}/{longitude}?days=1-10&localTime=true&lang=zh
- 必须显示 metadata.attributions（注明来源）。
"""
from __future__ import annotations

import httpx

from app.config import settings
from app.services.stats_service import cache_service
from app.tools.base import ToolResult, error

CITY_COORDS = {
    "北京": (39.90, 116.41),
    "成都": (30.57, 104.07),
}


def _city_coords(city: str) -> tuple[float, float] | None:
    """全国城市坐标：优先城市目录中心点，回退本地 POI 中位坐标；未知城市返回 None。"""
    try:
        from app.poi_catalog import city_coord_map

        coords = city_coord_map().get(city)
        if coords:
            return coords
    except Exception:  # noqa: BLE001
        pass
    if city in CITY_COORDS:
        return CITY_COORDS[city]
    try:
        from app.utils.cost_model import city_center

        return city_center(city)
    except Exception:  # noqa: BLE001
        return None

FORECAST_DAYS = 7
CACHE_TTL_SECONDS = 3 * 3600


def _api_host() -> str:
    host = (settings.qweather_host or "").strip().rstrip("/")
    if not host:
        raise RuntimeError("QWEATHER_HOST 未配置（控制台-设置 查看你的 API Host，如 xxxx.qweatherapi.com）")
    return host if host.startswith("http") else f"https://{host}"


def _auth_headers() -> dict[str, str]:
    if not settings.qweather_api_key:
        raise RuntimeError("QWEATHER_API_KEY 未配置（控制台-项目管理 创建 API KEY 或 JWT）")
    return {"X-QW-Api-Key": settings.qweather_api_key}


def _normalize_days(days: list[dict]) -> list[dict]:
    normalized = []
    for day in days:
        daytime = day.get("daytime") or {}
        condition = daytime.get("condition") or {}
        precipitation = daytime.get("precipitation") or {}
        normalized.append(
            {
                "date": day.get("forecastStartTime", ""),
                "temp_max": (day.get("temperatureMax") or {}).get("value"),
                "temp_min": (day.get("temperatureMin") or {}).get("value"),
                "condition": condition.get("text", ""),
                "condition_code": condition.get("code", ""),
                "precip_probability": precipitation.get("probability"),
                "precip_amount_mm": (precipitation.get("amount") or {}).get("value"),
                "humidity": daytime.get("humidity"),
            }
        )
    return normalized


async def get_weather(city: str, date: str | None = None) -> ToolResult:
    coords = _city_coords(city)
    if coords is None:
        return error("not_found", f"unknown city: {city}")

    cache_key = f"trip:weather:qweather:{city}:{date or 'today'}"
    cached = await cache_service.get_json(cache_key)
    if cached is not None:
        return ToolResult(ok=True, data=cached, meta={"cached": True, "source": "qweather"})

    try:
        host = _api_host()
        headers = _auth_headers()
    except RuntimeError as exc:  # 配置缺失按可重试的坏数据处理，不阻塞主流程
        return error("bad_data", str(exc))

    url = f"{host}/weather/v1/daily/{coords[0]:.2f}/{coords[1]:.2f}"
    params = {"days": FORECAST_DAYS, "localTime": "true", "lang": "zh"}

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(url, params=params, headers=headers)
    except httpx.TimeoutException:
        return error("timeout", "qweather timeout")
    except Exception as exc:  # noqa: BLE001
        return error("upstream", f"qweather request failed: {exc}")

    if response.status_code == 401:
        return error("bad_data", "qweather unauthorized: 检查 API Host 与 API KEY 是否匹配")
    if response.status_code == 429:
        return error("upstream", "qweather rate limited (429)")
    if response.status_code != 200:
        return error("upstream", f"qweather http {response.status_code}: {response.text[:200]}")

    try:
        payload = response.json()
    except Exception as exc:  # noqa: BLE001
        return error("bad_data", f"qweather invalid json: {exc}")

    days = payload.get("days") or []
    if not days:
        return error("empty", "qweather returned no forecast days")

    data = {
        "source": "qweather",
        "attributions": (payload.get("metadata") or {}).get("attributions", []),
        "days": _normalize_days(days),
    }
    if date:
        matched = [item for item in data["days"] if str(item.get("date", "")).startswith(date)]
        if matched:
            data["days"] = matched

    await cache_service.set_json(cache_key, data, ttl_seconds=CACHE_TTL_SECONDS)
    return ToolResult(ok=True, data=data, meta={"cached": False, "source": "qweather"})
