"""REST API 集成测试（TestClient，G3 引擎不调用 LLM）。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.tools.base import ToolResult

REQUEST = {
    "city": "北京",
    "days": 2,
    "budget_cny": 2000,
    "interests": ["历史", "美食"],
    "constraints": [{"text": "不早起", "kind": "soft"}],
}


def test_health() -> None:
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert "model" in payload


def test_generate_trip_and_history_and_export() -> None:
    with TestClient(app) as client:
        response = client.post("/trip/generate?engine=g3", json=REQUEST)
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] in ("success", "partial")
        assert payload["trip_id"] > 0
        assert payload["itinerary"]["days"], payload
        assert len(payload["itinerary"]["days"]) == 2
        trip_id = payload["trip_id"]

        detail = client.get(f"/trip/{trip_id}").json()
        assert detail["id"] == trip_id
        assert detail["request"]["city"] == "北京"
        assert detail["itinerary"]["days"]
        assert "duration_ms" in detail

        listing = client.get("/trips?page=1&size=10").json()
        assert any(item["id"] == trip_id for item in listing)

        export = client.get(f"/trip/{trip_id}/export.md")
        assert export.status_code == 200
        assert "行程" in export.text
        assert "校验" in export.text

        deleted = client.delete(f"/trip/{trip_id}")
        assert deleted.status_code == 200


def test_batch_delete_trips() -> None:
    with TestClient(app) as client:
        trip_ids = []
        for _ in range(2):
            response = client.post("/trip/generate?engine=g3", json=REQUEST)
            assert response.status_code == 200, response.text
            trip_ids.append(response.json()["trip_id"])

        missing_id = max(trip_ids) + 99999
        response = client.post("/trips/batch-delete", json={"ids": trip_ids + [missing_id]})
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["deleted"] == 2
        assert payload["not_found"] == [missing_id]

        listing = client.get("/trips?page=1&size=50").json()
        remaining_ids = {item["id"] for item in listing}
        assert not (set(trip_ids) & remaining_ids)


def test_batch_delete_rejects_empty_ids() -> None:
    with TestClient(app) as client:
        response = client.post("/trips/batch-delete", json={"ids": []})
        assert response.status_code == 422


def test_eval_summary_reads_results() -> None:
    with TestClient(app) as client:
        response = client.get("/eval/summary")
        assert response.status_code == 200
        payload = response.json()
        assert payload["ok"] is True
        assert "markdown" in payload


def test_guides_search_with_monkeypatched_retriever(monkeypatch) -> None:
    async def fake_retrieve(query: str, city: str | None = None, top_k: int = 5):
        return [{"id": "fake", "text": f"{city} 攻略：{query}", "metadata": {"city": city}, "score": 0.9, "sources": ["lexical"]}]

    import app.services.guide_service as guide_service_module

    monkeypatch.setattr(guide_service_module, "retrieve", fake_retrieve)
    with TestClient(app) as client:
        response = client.get("/guides/search", params={"q": "故宫预约", "city": "北京"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["ok"] is True
        assert payload["hits"][0]["score"] == 0.9


def test_weather_endpoint_with_monkeypatched_tool(monkeypatch) -> None:
    async def fake_weather(city: str, date: str | None = None):
        return ToolResult(ok=True, data={"city": city, "days": [{"date": "2026-11-11", "condition": "晴"}]}, meta={"cached": False})

    import app.services.weather_service as weather_service_module

    monkeypatch.setattr(weather_service_module, "fetch_weather", fake_weather)
    with TestClient(app) as client:
        response = client.get("/weather", params={"city": "北京"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["ok"] is True
        assert payload["data"]["city"] == "北京"

def test_vision_intake_endpoint(monkeypatch) -> None:
    async def fake_intake(self, file):
        return {
            "request": {"city": "北京", "days": 3, "budget_cny": 2500, "interests": ["历史"], "constraints": []},
            "meta": {"need_clarification": False, "missing": []},
            "evidence": {"city": "去北京玩"},
        }

    import app.services.vision_service as vision_service_module

    monkeypatch.setattr(vision_service_module.VisionService, "intake", fake_intake)
    with TestClient(app) as client:
        response = client.post("/vision/intake", files={"file": ("request.png", b"fake-png", "image/png")})
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["request"]["city"] == "北京"
        assert payload["meta"]["need_clarification"] is False

def test_cities_catalog() -> None:
    with TestClient(app) as client:
        response = client.get("/cities")
        assert response.status_code == 200
        payload = response.json()
        assert payload["total"] >= 2
        all_cities = [city for group in payload["provinces"].values() for city in group]
        assert "北京" in all_cities
        assert "成都" in all_cities
        assert any(item["poi_count"] > 0 for item in payload["cities"])

def test_integrations_status() -> None:
    with TestClient(app) as client:
        response = client.get("/integrations/status")
        assert response.status_code == 200
        payload = response.json()
        assert "realtime" in payload
        assert "ctrip_hotel_api" in payload
        assert "travel_mcp" in payload
        assert payload["cache_ttl_sec"] > 0

def test_hotels_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/hotels", params={"city": "北京", "level": "舒适型", "nights": 2, "travelers": 2})
        assert response.status_code == 200
        payload = response.json()
        assert payload["city"] == "北京"
        assert len(payload["hotels"]) >= 1
        first = payload["hotels"][0]
        assert first["name"]
        assert first["level"] in ("经济型", "舒适型", "豪华型")
        assert first["price_per_night"] > 0
        assert first["nights"] == 2
        assert first["total"] == first["price_per_night"] * first["rooms"] * 2
