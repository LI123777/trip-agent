"""断言效度：变异体（每类断言 2 个反例）+ 合法行程用例。"""
from __future__ import annotations

import copy

import pytest

from app.checks.itinerary import run_all

POIS = {
    "p1": {"id": "p1", "name": "A", "city": "北京", "lat": 39.90, "lon": 116.40, "category": "museum",
           "open": "09:00", "close": "17:00", "duration_min": 120, "ticket_cny": 60, "tags": ["历史"]},
    "p2": {"id": "p2", "name": "B", "city": "北京", "lat": 39.91, "lon": 116.41, "category": "park",
           "open": "09:00", "close": "18:00", "duration_min": 90, "ticket_cny": 0, "tags": ["自然"]},
    "p3": {"id": "p3", "name": "C", "city": "成都", "lat": 30.57, "lon": 104.07, "category": "museum",
           "open": "09:00", "close": "17:00", "duration_min": 120, "ticket_cny": 60, "tags": ["历史"]},
}

REQUEST = {"city": "北京", "days": 1, "budget_cny": 400, "interests": ["历史", "自然"],
           "constraints": [], "hotel_level": "经济型", "travelers": 1}

VALID = {
    "city": "北京",
    "days": [
        {"day": 1, "spots": [
            {"poi_id": "p1", "name": "A", "day": 1, "start": "09:00", "end": "11:00"},
            {"poi_id": "p2", "name": "B", "day": 1, "start": "11:30", "end": "13:00"},
        ]}
    ],
}


def checks_of(itinerary: dict, request: dict = REQUEST) -> dict[str, dict]:
    return {item["check"]: item for item in run_all(itinerary, request, POIS)}


def test_valid_itinerary_passes_all() -> None:
    result = checks_of(VALID)
    assert all(item["ok"] for item in result.values()), result
    assert len(result) == 8


def test_legal_variations_all_pass() -> None:
    cases = [
        ({"city": "北京", "days": [{"day": 1, "spots": [{"poi_id": "p1", "name": "A"}]}]},
         {**REQUEST, "interests": ["历史"]}),
        ({"city": "北京", "days": [{"day": 1, "spots": [{"poi_id": "p2", "name": "B"}]}]},
         {**REQUEST, "interests": ["自然"]}),
        (VALID, REQUEST),
        ({"city": "北京", "days": [
            {"day": 1, "spots": [{"poi_id": "p1", "name": "A"}]},
            {"day": 2, "spots": [{"poi_id": "p2", "name": "B"}]},
         ]}, {**REQUEST, "days": 2, "budget_cny": 800}),
        ({"city": "北京", "days": [{"day": 1, "spots": []}]},
         {**REQUEST, "interests": []}),
        ({"city": "北京", "days": [{"day": 1, "spots": [{"poi_id": "p2", "name": "B"}]}]},
         {**REQUEST, "interests": ["自然"], "budget_cny": None}),
    ]
    for itinerary, request in cases:
        result = checks_of(copy.deepcopy(itinerary), request)
        assert all(item["ok"] for item in result.values()), (itinerary, request, result)


# ---------- 变异体（必须被对应断言抓到） ----------
def mutate_missing_city(it: dict) -> dict:
    it.pop("city")
    return it


def mutate_missing_poi_id(it: dict) -> dict:
    it["days"][0]["spots"][0].pop("poi_id")
    return it


def mutate_cross_city(it: dict) -> dict:
    it["days"][0]["spots"][0] = {"poi_id": "p3", "name": "C"}
    return it


def mutate_ghost_poi(it: dict) -> dict:
    it["days"][0]["spots"][0]["poi_id"] = "ghost"
    return it


def mutate_extra_day(it: dict) -> dict:
    it["days"].append({"day": 2, "spots": []})
    return it


def mutate_no_days(it: dict) -> dict:
    it["days"] = []
    return it


def mutate_duplicate(it: dict) -> dict:
    it["days"][0]["spots"].append(dict(it["days"][0]["spots"][0]))
    return it


def mutate_over_budget(it: dict) -> dict:
    it["days"][0]["spots"] = [{"poi_id": "p1", "name": "A"}]
    return it


def mutate_over_budget_dup(it: dict) -> dict:
    it["days"][0]["spots"].append({"poi_id": "p1", "name": "A"})
    return it


def mutate_interest(it: dict) -> dict:
    it["days"][0]["spots"] = [{"poi_id": "p2", "name": "B"}]
    return it


def mutate_time_overrun(it: dict) -> dict:
    it["days"][0]["spots"].extend(
        [{"poi_id": "p1", "name": "A"}, {"poi_id": "p2", "name": "B"}, {"poi_id": "p1", "name": "A"}]
    )
    return it


def mutate_time_overrun_2(it: dict) -> dict:
    it["days"][0]["spots"].extend(
        [{"poi_id": "p1", "name": "A"}, {"poi_id": "p2", "name": "B"},
         {"poi_id": "p1", "name": "A"}, {"poi_id": "p2", "name": "B"}]
    )
    return it


def mutate_time_reverse_slot(it: dict) -> dict:
    it["days"][0]["spots"][0]["start"] = "11:00"
    it["days"][0]["spots"][0]["end"] = "10:00"
    return it


def mutate_time_overlap(it: dict) -> dict:
    it["days"][0]["spots"][0]["start"] = "09:00"
    it["days"][0]["spots"][0]["end"] = "12:00"
    it["days"][0]["spots"][1]["start"] = "11:30"
    it["days"][0]["spots"][1]["end"] = "13:00"
    return it


def mutate_time_outside_open_hours(it: dict) -> dict:
    it["days"][0]["spots"][0]["start"] = "16:30"
    it["days"][0]["spots"][0]["end"] = "18:00"
    it["days"][0]["spots"] = [it["days"][0]["spots"][0]]
    return it


MUTANTS = [
    ("schema_valid", mutate_missing_city),
    ("schema_valid", mutate_missing_poi_id),
    ("city_consistency", mutate_cross_city),
    ("poi_exists", mutate_ghost_poi),
    ("day_count_ok", mutate_extra_day),
    ("day_count_ok", mutate_no_days),
    ("no_duplicate", mutate_duplicate),
    ("budget_ok", mutate_over_budget),
    ("budget_ok", mutate_over_budget_dup),
    ("interest_match", mutate_interest),
    ("time_feasible", mutate_time_overrun),
    ("time_feasible", mutate_time_overrun_2),
    ("time_feasible", mutate_time_reverse_slot),
    ("time_feasible", mutate_time_overlap),
    ("time_feasible", mutate_time_outside_open_hours),
]


@pytest.mark.parametrize(("check_name", "mutator"), MUTANTS)
def test_mutants_are_caught(check_name: str, mutator) -> None:
    itinerary = copy.deepcopy(VALID)
    request = dict(REQUEST)
    if check_name == "budget_ok":
        request["budget_cny"] = 10
    if check_name == "interest_match":
        request["interests"] = ["历史"]
    result = checks_of(mutator(itinerary), request)
    assert result[check_name]["ok"] is False, result[check_name]


def test_run_all_never_raises_on_broken_shapes() -> None:
    broken = {"city": "北京", "days": [{"day": 1, "spots": "not-a-list"}]}
    result = checks_of(broken)
    assert len(result) == 8
    assert result["schema_valid"]["ok"] is False


def test_late_start_explicit_schedule_respects_day_span() -> None:
    pois = {
        **POIS,
        "p_night": {
            "id": "p_night", "name": "Night", "city": "北京", "lat": 39.92, "lon": 116.42,
            "category": "night", "open": "17:00", "close": "22:00", "duration_min": 120,
            "ticket_cny": 0, "tags": ["历史"],
        },
    }
    late_itinerary = {
        "city": "北京",
        "days": [
            {
                "day": 1,
                "spots": [
                    {"poi_id": "p1", "name": "A", "start": "10:30", "end": "12:30"},
                    {"poi_id": "p_night", "name": "Night", "start": "18:00", "end": "20:00"},
                ],
            }
        ],
    }
    results = {item["check"]: item for item in run_all(late_itinerary, {**REQUEST, "interests": ["历史"]}, pois)}
    assert results["time_feasible"]["ok"] is True, results["time_feasible"]
