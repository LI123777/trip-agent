from app.checks import itinerary as checks

POIS = {
    "p1": {"id": "p1", "name": "A", "city": "北京", "lat": 39.9, "lon": 116.4, "category": "museum",
           "open": "09:00", "close": "17:00", "duration_min": 120, "ticket_cny": 60, "tags": ["历史"]},
    "p2": {"id": "p2", "name": "B", "city": "北京", "lat": 39.91, "lon": 116.41, "category": "park",
           "open": "09:00", "close": "18:00", "duration_min": 90, "ticket_cny": 0, "tags": ["自然"]},
}

REQUEST = {"city": "北京", "days": 1, "budget_cny": 400, "interests": ["历史"],
           "hotel_level": "经济型", "travelers": 1}

ITINERARY = {"city": "北京", "days": [{"day": 1, "spots": [
    {"poi_id": "p1", "name": "A", "day": 1, "start": "09:00", "end": "11:00", "ticket_cny": 60, "duration_min": 120},
    {"poi_id": "p2", "name": "B", "day": 1, "start": "11:30", "end": "13:00", "ticket_cny": 0, "duration_min": 90},
]}]}


def test_schema_valid_ok() -> None:
    assert checks.schema_valid(ITINERARY)["ok"] is True


def test_poi_exists_and_duplicate_and_budget() -> None:
    assert checks.poi_exists(ITINERARY, POIS)["ok"] is True
    assert checks.no_duplicate(ITINERARY)["ok"] is True
    assert checks.budget_ok(ITINERARY, REQUEST, POIS)["ok"] is True


def test_duplicate_detected() -> None:
    bad = {"city": "北京", "days": [{"day": 1, "spots": [ITINERARY["days"][0]["spots"][0]] * 2}]}
    assert checks.no_duplicate(bad)["ok"] is False


def test_run_all_returns_eight_results() -> None:
    results = checks.run_all(ITINERARY, REQUEST, POIS)
    assert len(results) == 8
    assert all("check" in item and "ok" in item for item in results)
