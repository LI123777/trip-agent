"""天气服务：和风天气 QWeather + Redis 缓存。"""
from __future__ import annotations

from app.services.stats_service import cache_service
from app.tools.weather import get_weather as fetch_weather


class WeatherService:
    async def get_weather(self, city: str, date: str | None = None) -> dict:
        result = await fetch_weather(city, date)
        if not result.ok:
            return {"ok": False, "error": result.error}
        return {"ok": True, "data": result.data, "cached": result.meta.get("cached", False)}


def get_weather_service() -> WeatherService:
    return WeatherService()
