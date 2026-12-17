# -*- coding: utf-8 -*-
"""门票统一解析、百炼联网核价缓存、防餐饮污染与多人一致性专项测试。"""
from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DATA_DIR
from app.integrations import mcp_travel_server, providers
from app.models.db_models import SpotTicket
from app.models.schemas import TravelRequest
from app.optimizer.cpsat_scheduler import schedule as cpsat_schedule
from app.services.trip_service import _to_itinerary
from app.utils import ticket_pricing
from app.utils.cost_model import estimate_cost


@pytest.mark.parametrize(
    ("city", "name"),
    [
        ("北京", "天安门广场"),
        ("北京", "中国国家博物馆"),
        ("北京", "什刹海"),
        ("杭州", "杭州西湖风景名胜区"),
        ("杭州", "杭州西湖风景名胜区-太子湾公园"),
        ("成都", "锦里古街"),
        ("成都", "宽窄巷子"),
        ("成都", "成都博物馆"),
        ("西安", "大唐不夜城"),
        ("西安", "陕西历史博物馆"),
        ("上海", "外滩"),
        ("上海", "上海博物馆(东馆)"),
        ("南京", "中山陵景区"),
        ("南京", "夫子庙秦淮风光带"),
    ],
)
def test_catalog_free_landmarks(city: str, name: str) -> None:
    price, source, _ = ticket_pricing.resolve_ticket_price(city, name, "attraction")
    assert price == 0.0
    assert source == "catalog_verified"


@pytest.mark.parametrize(
    ("city", "name", "expected"),
    [
        ("北京", "故宫博物院", 60.0),
        ("北京", "颐和园", 30.0),
        ("北京", "天坛公园", 15.0),
        ("北京", "天坛公园-祈年殿", 34.0),
        ("西安", "秦始皇帝陵博物院(兵马俑)", 120.0),
        ("杭州", "灵隐寺", 75.0),
        ("杭州", "雷峰塔景区", 40.0),
        ("成都", "成都大熊猫繁育研究基地", 55.0),
        ("南京", "明孝陵景区", 70.0),
        ("南京", "中国科举博物馆(江南贡院)", 50.0),
        ("上海", "上海豫园", 40.0),
        ("苏州", "拙政园", 80.0),
    ],
)
def test_catalog_paid_landmarks(city: str, name: str, expected: float) -> None:
    price, source, _ = ticket_pricing.resolve_ticket_price(city, name, "attraction")
    assert price == expected
    assert source == "catalog_verified"


def test_is_scenic_typecode_blocks_food_and_hotel() -> None:
    assert ticket_pricing.is_scenic_typecode("110202") is True
    assert ticket_pricing.is_scenic_typecode("140100") is True
    assert ticket_pricing.is_scenic_typecode("140200") is True
    assert ticket_pricing.is_scenic_typecode("050100") is False
    assert ticket_pricing.is_scenic_typecode("050117|050000") is False
    assert ticket_pricing.is_scenic_typecode("100100") is False
    assert ticket_pricing.is_scenic_typecode("") is False


def test_food_spots_never_queried_or_charged(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1) 统一解析器层面：餐饮 category 或 05* typecode 恒为 0，即使 raw_cost 有值
    p1, s1, _ = ticket_pricing.resolve_ticket_price("成都", "陈麻婆豆腐", "food", raw_cost=68.0)
    assert (p1, s1) == (0.0, "free_food")

    p2, s2, _ = ticket_pricing.resolve_ticket_price(
        "北京", "四季民福烤鸭店", "attraction", typecode="050100", raw_cost=128.0
    )
    assert (p2, s2) == (0.0, "free_food")

    # 2) estimate_cost 层面：不把 category="food" 传给 get_spot_tickets，也不把其 ticket_cny 计入门票
    queried_names: list[str] = []

    def fake_get_spot_tickets(city: str, names: list[str]) -> dict[str, Any]:
        queried_names.extend(names)
        return {
            "city": city,
            "tickets": [{"name": "故宫博物院", "ticket_cny": 60.0, "price_source": "catalog_verified"}],
            "verified_prices": {"故宫博物院": 60.0},
            "live_hits": 1,
            "source": "catalog_verified",
            "source_label": "官方参考门票",
            "note": "",
        }

    monkeypatch.setattr(providers, "get_spot_tickets", fake_get_spot_tickets)
    monkeypatch.setattr(
        providers,
        "get_local_transit",
        lambda city, a, b: {
            "ok": True,
            "mode": "地铁",
            "lines": [],
            "duration_min": 20,
            "walking_m": 200,
            "distance_km": 4.0,
            "fare_cny": 4.0,
            "taxi_fee_cny": 16.0,
            "summary": "地铁 · ¥4",
            "source": "mock",
            "source_label": "mock",
        },
    )

    itinerary = {
        "city": "北京",
        "days": [
            {
                "day": 1,
                "spots": [
                    {"poi_id": "p1", "name": "故宫博物院", "category": "attraction", "ticket_cny": 50},
                    {"poi_id": "p2", "name": "四季民福烤鸭店", "category": "food", "ticket_cny": 41},
                ],
            }
        ],
    }
    req = {"city": "北京", "days": 1, "travelers": 2, "hotel_level": "舒适型", "budget_cny": 3000}
    bd = estimate_cost(req, itinerary)
    assert "四季民福烤鸭店" not in queried_names
    assert queried_names == ["故宫博物院"]
    assert bd["tickets_per_person"] == 60
    assert bd["tickets"] == 120
    assert bd["spot_tickets"]["故宫博物院"] == 60.0
    assert bd["spot_tickets"]["四季民福烤鸭店"] == 0.0


def test_mcp_query_spot_tickets_uses_adcode_and_rejects_restaurant_cost(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_params: list[dict[str, Any]] = []

    def fake_http_get(url: str, params: dict[str, Any], timeout: float = 10.0) -> dict[str, Any]:
        captured_params.append(dict(params))
        return {
            "status": "1",
            "pois": [
                {
                    "name": "楼外楼",
                    "typecode": "050100",
                    "type": "餐饮服务;中餐厅;浙菜",
                    "business": {"cost": "138.00"},
                }
            ],
        }

    monkeypatch.setenv("AMAP_API_KEY", "test-amap-key")
    monkeypatch.setattr(mcp_travel_server, "_http_get", fake_http_get)

    res = mcp_travel_server.query_spot_tickets({"city": "杭州", "spot_names": ["杭州西湖风景名胜区", "某未知餐馆"]})
    assert captured_params, "应调用高德 place/text 接口"
    # 杭州 adcode=330100，不能传裸城市名“杭州”
    assert all(p.get("region") == "330100" for p in captured_params)

    by_name = {item["name"]: item for item in res["tickets"]}
    assert by_name["杭州西湖风景名胜区"]["ticket_cny"] == 0.0
    assert by_name["杭州西湖风景名胜区"]["price_source"] == "catalog_verified"
    # 餐饮 050100 的人均消费 138 必须被拦截，不得作为门票采纳
    assert by_name["某未知餐馆"]["ticket_cny"] != 138.0
    assert by_name["某未知餐馆"]["price_source"] != "amap_cost"


def _make_isolated_session_factory(tmp_path: Path, name: str = "tickets.db"):
    db_path = tmp_path / name
    eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False}, future=True)
    return eng, sessionmaker(bind=eng, autoflush=False, autocommit=False, future=True)


def test_web_search_spot_tickets_cache_guardrails_and_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    eng, factory = _make_isolated_session_factory(tmp_path, "web_search.db")
    monkeypatch.setattr(ticket_pricing, "_SESSION_FACTORY", factory)
    ticket_pricing.clear_catalog_cache()
    fake_settings = dataclasses.replace(
        ticket_pricing.settings,
        llm_api_key="sk-test-fake",
        llm_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )
    monkeypatch.setattr(ticket_pricing, "settings", fake_settings)

    call_count = 0

    class DummyResp:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            content = json.dumps(
                {
                    "tickets": [
                        {"name": "云冈石窟", "price_cny": 120, "note": "旺季成人票 120"},
                        {"name": "大同市博物馆", "price_cny": 0, "note": "免费预约"},
                        {"name": "异常高价测试点", "price_cny": 9999, "note": "异常值"},
                        {"name": "未知景点", "price_cny": None, "note": "无法核实"},
                    ]
                },
                ensure_ascii=False,
            )
            return {"choices": [{"message": {"content": content}}]}

    class DummyClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "DummyClient":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

        def post(self, url: str, json: dict[str, Any], headers: dict[str, Any]) -> DummyResp:  # noqa: A002
            nonlocal call_count
            call_count += 1
            assert json.get("enable_search") is True
            return DummyResp()

    monkeypatch.setattr(ticket_pricing.httpx, "Client", DummyClient)

    try:
        # 首次调用：触发 1 次联网核价，写入 SQLite spot_tickets 表并过滤 9999 / None
        first = ticket_pricing.web_search_spot_tickets(
            "大同", ["云冈石窟", "大同市博物馆", "异常高价测试点", "未知景点"]
        )
        assert call_count == 1
        assert first["云冈石窟"]["price_cny"] == 120.0
        assert first["云冈石窟"]["price_source"] == "web_search"
        assert first["大同市博物馆"]["price_cny"] == 0.0
        assert "异常高价测试点" not in first
        assert "未知景点" not in first

        # 校验已真实持久化至 SQLite spot_tickets 表
        with factory() as db:
            rows = db.query(SpotTicket).filter(SpotTicket.city == "大同").all()
            assert len(rows) == 2
            by_name = {r.spot_name: r for r in rows}
            assert by_name["云冈石窟"].price_cny == 120.0
            assert by_name["云冈石窟"].source == "web_search"

        # 第二次调用：命中 L1 进程内 LRU 缓存，0 次 HTTP 请求
        second = ticket_pricing.web_search_spot_tickets("大同", ["云冈石窟", "大同市博物馆"])
        assert call_count == 1
        assert second["云冈石窟"]["price_cny"] == 120.0
        assert second["云冈石窟"]["price_source"] == "web_search_cached"

        # 清空 L1 内存模拟服务重启：第三次调用仍应命中 L2 SQLite，0 次 HTTP 请求且 hit_count +1
        ticket_pricing.clear_ticket_mem_cache()
        third = ticket_pricing.web_search_spot_tickets("大同", ["云冈石窟"])
        assert call_count == 1
        assert third["云冈石窟"]["price_cny"] == 120.0
        assert third["云冈石窟"]["price_source"] == "web_search_cached"
        with factory() as db:
            row = db.query(SpotTicket).filter(SpotTicket.spot_name == "云冈石窟").one()
            assert row.hit_count >= 1

        # 统一解析器也能读到持久化票价
        price, src, _ = ticket_pricing.resolve_ticket_price("大同", "云冈石窟", "attraction")
        assert price == 120.0
        assert src in ("catalog_verified", "web_search_cached")

        # 超时/网络错误静默降级，不抛出异常
        class BrokenClient(DummyClient):
            def post(self, url: str, json: dict[str, Any], headers: dict[str, Any]) -> DummyResp:  # noqa: A002
                raise httpx.TimeoutException("timeout")

        monkeypatch.setattr(ticket_pricing.httpx, "Client", BrokenClient)
        fallback = ticket_pricing.web_search_spot_tickets("大同", ["新景点A"])
        assert fallback == {}
    finally:
        ticket_pricing.clear_catalog_cache()
        eng.dispose()


def test_sqlite_two_tier_lru_upsert_eviction_and_ttl(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    eng, factory = _make_isolated_session_factory(tmp_path, "lru_ttl.db")
    monkeypatch.setattr(ticket_pricing, "_SESSION_FACTORY", factory)
    monkeypatch.setattr(ticket_pricing, "MAX_MEM_CACHE_SIZE", 3)
    ticket_pricing.clear_catalog_cache()

    try:
        # 1) 同景点重复 upsert 应原地更新，不产生重复行
        assert ticket_pricing.upsert_db_ticket("大同", "悬空寺", 100.0, note="旧价", source="web_search")
        assert ticket_pricing.upsert_db_ticket("大同", "悬空寺", 115.0, note="含登临费", source="mcp_ticket")
        with factory() as db:
            rows = db.query(SpotTicket).filter(SpotTicket.city == "大同").all()
            assert len(rows) == 1
            assert rows[0].price_cny == 115.0
            assert rows[0].source == "mcp_ticket"

        # 2) 写入超过 MAX_MEM_CACHE_SIZE=3 条，验证 L1 LRU 封顶淘汰 + 被淘汰项仍能从 L2 SQLite 查回
        assert ticket_pricing.upsert_db_ticket("大同", "景点B", 20.0)
        assert ticket_pricing.upsert_db_ticket("大同", "景点C", 30.0)
        assert ticket_pricing.upsert_db_ticket("大同", "景点D", 40.0)
        stats_before = ticket_pricing.get_ticket_cache_stats()
        assert stats_before["l1_size"] == 3
        assert stats_before["db_total"] == 4
        assert stats_before["db_active"] == 4

        # 悬空寺已从 L1 淘汰，但查询时从 L2 SQLite 命中并回填 L1
        hit = ticket_pricing.lookup_db_ticket("大同", "悬空寺")
        assert hit == (115.0, "含登临费")
        stats_after = ticket_pricing.get_ticket_cache_stats()
        assert stats_after["l2_hits"] >= 1
        assert stats_after["l1_size"] == 3

        # 3) 过期条目（expires_at < now）不得命中
        with factory() as db:
            row = db.query(SpotTicket).filter(SpotTicket.spot_name == "景点B").one()
            row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
            db.commit()
        ticket_pricing.clear_ticket_mem_cache()
        assert ticket_pricing.lookup_db_ticket("大同", "景点B") is None
        assert ticket_pricing.lookup_db_ticket("大同", "景点C") == (30.0, "")
    finally:
        ticket_pricing.clear_catalog_cache()
        eng.dispose()


def test_migrate_legacy_json_cache_to_sqlite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    eng, factory = _make_isolated_session_factory(tmp_path, "migrate.db")
    monkeypatch.setattr(ticket_pricing, "_SESSION_FACTORY", factory)
    ticket_pricing.clear_catalog_cache()

    legacy = tmp_path / "ticket_web_cache.json"
    now_ts = time.time()
    legacy.write_text(
        json.dumps(
            {
                "大同::云冈石窟": {
                    "city": "大同",
                    "name": "云冈石窟",
                    "price_cny": 120.0,
                    "note": "旺季 120",
                    "model": "qwen-plus",
                    "updated_at": now_ts,
                },
                "大同::过期景点": {
                    "city": "大同",
                    "name": "过期景点",
                    "price_cny": 50.0,
                    "note": "已过期",
                    "model": "qwen-plus",
                    "updated_at": now_ts - ticket_pricing.WEB_CACHE_TTL_SEC - 100,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    try:
        migrated = ticket_pricing.migrate_legacy_json_cache(legacy)
        assert migrated == 1
        ticket_pricing.clear_ticket_mem_cache()
        assert ticket_pricing.lookup_db_ticket("大同", "云冈石窟") == (120.0, "旺季 120")
        assert ticket_pricing.lookup_db_ticket("大同", "过期景点") is None
    finally:
        ticket_pricing.clear_catalog_cache()
        eng.dispose()


def test_cpsat_multiplies_tickets_by_travelers() -> None:
    # 2 人出游、1 天（0 晚住宿）：北京城市系数 1.3，基础餐饮+市内交通约 (120+40)*1.3*2 ≈ 416 元
    # 总预算设 520 元 -> 剩余门票额度约 104 元：
    # 高价景区单人 100 元（2 人 200 元超预算），平价公园单人 30 元（2 人 60 元）+ 免费广场 0 元可行！
    pois = [
        {
            "id": "p_expensive",
            "name": "高价景区",
            "category": "attraction",
            "lat": 39.90,
            "lon": 116.40,
            "duration_min": 90,
            "open": "09:00",
            "close": "17:00",
            "ticket_cny": 100,
            "rating": 5.0,
        },
        {
            "id": "p_affordable",
            "name": "平价公园",
            "category": "park",
            "lat": 39.91,
            "lon": 116.41,
            "duration_min": 90,
            "open": "09:00",
            "close": "17:00",
            "ticket_cny": 30,
            "rating": 4.5,
        },
        {
            "id": "p_free",
            "name": "免费广场",
            "category": "attraction",
            "lat": 39.92,
            "lon": 116.42,
            "duration_min": 90,
            "open": "09:00",
            "close": "17:00",
            "ticket_cny": 0,
            "rating": 4.4,
        },
    ]
    poi_map = {p["id"]: p for p in pois}
    req = {
        "city": "北京",
        "days": 1,
        "travelers": 2,
        "budget_cny": 520,
        "hotel_level": "经济型",
        "interests": ["历史"],
        "constraints": [],
    }
    res = cpsat_schedule(req, pois, poi_map, solver_options={"max_per_day": 2, "min_per_day": 1})
    assert res["status"] in ("ok", "fallback")
    assert res["itinerary"] is not None
    chosen_ids = {s["poi_id"] for d in res["itinerary"]["days"] for s in d["spots"]}
    assert "p_expensive" not in chosen_ids


def test_trip_service_writes_resolved_spot_tickets_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        providers,
        "get_spot_tickets",
        lambda city, names: {
            "city": city,
            "tickets": [
                {"name": "故宫博物院", "ticket_cny": 60.0, "price_source": "catalog_verified"},
                {"name": "天安门广场", "ticket_cny": 0.0, "price_source": "catalog_verified"},
            ],
            "verified_prices": {"故宫博物院": 60.0, "天安门广场": 0.0},
            "live_hits": 2,
            "source": "catalog_verified",
            "source_label": "官方参考门票",
            "note": "",
        },
    )
    monkeypatch.setattr(
        providers,
        "get_local_transit",
        lambda city, a, b: {
            "ok": True,
            "mode": "地铁",
            "lines": [],
            "duration_min": 20,
            "walking_m": 200,
            "distance_km": 4.0,
            "fare_cny": 4.0,
            "taxi_fee_cny": 16.0,
            "summary": "地铁 · ¥4",
            "source": "mock",
            "source_label": "mock",
        },
    )

    req = TravelRequest(city="北京", days=1, travelers=2, hotel_level="舒适型", budget_cny=3000)
    poi_map = {
        "p1": {"id": "p1", "name": "故宫博物院", "category": "attraction", "ticket_cny": 50},
        "p2": {"id": "p2", "name": "天安门广场", "category": "attraction", "ticket_cny": 50},
        "p3": {"id": "p3", "name": "全聚德烤鸭", "category": "food", "ticket_cny": 41},
    }
    raw_itin = {
        "city": "北京",
        "days": [
            {
                "day": 1,
                "spots": [
                    {
                        "poi_id": "p1",
                        "name": "故宫博物院",
                        "category": "attraction",
                        "start": "09:00",
                        "end": "12:00",
                        "ticket_cny": 50,
                        "duration_min": 180,
                    },
                    {
                        "poi_id": "p2",
                        "name": "天安门广场",
                        "category": "attraction",
                        "start": "13:30",
                        "end": "15:00",
                        "ticket_cny": 50,
                        "duration_min": 90,
                    },
                    {
                        "poi_id": "p3",
                        "name": "全聚德烤鸭",
                        "category": "food",
                        "start": "12:00",
                        "end": "13:00",
                        "ticket_cny": 41,
                        "duration_min": 60,
                    },
                ],
            }
        ],
    }
    itin = _to_itinerary(raw_itin, req, poi_map)
    assert itin is not None
    spots = {s.name: s.ticket_cny for s in itin.days[0].spots}
    assert spots["故宫博物院"] == 60.0
    assert spots["天安门广场"] == 0.0
    assert spots["全聚德烤鸭"] == 0.0
    assert itin.budget_breakdown is not None
    assert itin.budget_breakdown["tickets_per_person"] == 60
    assert itin.budget_breakdown["tickets"] == 120


def test_local_poi_files_refreshed_and_accurate() -> None:
    expected_checks = {
        "110000.json": {"天安门广场": 0, "中国国家博物馆": 0, "故宫博物院": 60, "颐和园": 30},
        "330100.json": {"杭州西湖风景名胜区": 0, "灵隐寺": 75, "雷峰塔景区": 40},
        "610100.json": {"大唐不夜城": 0, "陕西历史博物馆": 0, "华清宫": 120},
        "310000.json": {"外滩": 0, "上海博物馆(东馆)": 0, "上海豫园": 40},
        "320100.json": {"中山陵景区": 0, "明孝陵景区": 70, "总统府": 35},
    }
    poi_dir = DATA_DIR / "poi"
    for filename, checks in expected_checks.items():
        pois = json.loads((poi_dir / filename).read_text(encoding="utf-8"))
        by_name = {p["name"]: p for p in pois}
        for spot_name, expected_price in checks.items():
            assert spot_name in by_name, f"{filename} 缺少 {spot_name}"
            assert by_name[spot_name]["ticket_cny"] == expected_price, (
                f"{filename} {spot_name}: expected {expected_price}, got {by_name[spot_name]['ticket_cny']}"
            )
        for p in pois:
            if p.get("category") == "food":
                assert p["ticket_cny"] == 0, f"{filename} 美食点位 {p['name']} 门票不为 0"
