from __future__ import annotations

from fastapi import APIRouter, Depends

from app.services.weather_service import WeatherService, get_weather_service

router = APIRouter(tags=["weather"])


@router.get("/weather")
async def get_weather(
    city: str,
    date: str | None = None,
    service: WeatherService = Depends(get_weather_service),
) -> dict:
    return await service.get_weather(city=city, date=date)
