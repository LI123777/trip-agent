# -*- coding: utf-8 -*-
"""景区门票统一解析与两级缓存（L1 进程内 LRU + L2 SQLite spot_tickets 表 + 百炼联网核价）。

解析优先级（从高到低）：
1. 餐饮点位（category=food 或高德 typecode=05*）恒为 0 元；
2. 权威本地门票表 data/ticket_catalog.json（覆盖全国 59 城核心景区与免费地标）；
3. 两级门票缓存：L1 2,000 条上限内存 LRU（< 0.1 ms）→ L2 SQLite spot_tickets 表（14 天 TTL，索引查询 < 1 ms）；
4. 高德有效景区 business.cost（严格校验 typecode 属景区/文化场馆，拒绝餐饮/商场人均消费）；
5. 372 城智能规则：公办免费文博场馆 & 开放式广场/街区/湖滨/公园/夜景 -> 0 元；其余保守参考价。
"""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timedelta, timezone
import json
import os
import re
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

import httpx
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.config import DATA_DIR, settings
from app.utils.json_parse import parse_json_loose

CATALOG_PATH = DATA_DIR / "ticket_catalog.json"
WEB_CACHE_PATH = DATA_DIR / "ticket_web_cache.json"  # 历史 JSON 缓存路径（仅用于一次性迁移）
WEB_CACHE_TTL_SEC = 14 * 24 * 3600  # 14 天
MAX_REASONABLE_TICKET_CNY = 1500.0
MAX_MEM_CACHE_SIZE = 2000  # L1 进程内 LRU 封顶 2,000 条（约 3 MB RAM）

_L1_LOCK = threading.Lock()
_L1_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()
_L1_HITS = 0
_L2_HITS = 0
_L2_MISSES = 0

_INIT_LOCK = threading.Lock()
_INITIALIZED_BINDS: set[int] = set()
_SESSION_FACTORY: Callable[[], Any] | None = None

# 仅允许风景名胜（11*）及博物馆/美术馆/展览馆（1401/1402/1403）的高德 business.cost 进入门票判定
_SCENIC_TYPECODE_PREFIXES = ("11", "1401", "1402", "1403")
_NON_SCENIC_TYPECODE_PREFIXES = ("05", "06", "07", "08", "09", "10", "12", "13", "15", "16", "17", "19", "20")

# 明确免费的开放式街区 / 广场 / 江湖海岸 / 步行街 / 公园特征词（优先级低于 ticket_catalog 付费特例）
_FREE_OPEN_SPACE_KEYWORDS = (
    "广场", "步行街", "古街", "老街", "水街", "商业街", "美食街", "漫画街", "不夜城", "夜市",
    "胡同", "巷", "坊", "里", "大道", "公路", "江滩", "滨江", "外滩", "海滩", "沙滩", "浴场",
    "栈道", "步道", "绿道", "廊道", "栈桥", "跨海大桥", "大桥", "白渡桥", "观景台", "观景平台", "观景点",
    "打卡点", "大屏", "网红", "艺术区", "创意园", "创意空间", "文创园", "东郊记忆", "生态园", "湿地公园",
    "森林公园", "城市公园", "环城公园", "江滩公园", "湖公园", "游园", "公园", "湖", "海", "江", "河",
    "大坝", "湿地", "牌坊", "纪念碑", "纪念塔", "雕塑", "古镇", "古城", "村落", "教堂", "清真寺",
    "公园广场", "文化中心", "城市阳台", "市场", "商圈", "巨轮", "爱心树", "小楼",
)

# 中国大陆公办免费文博/纪念场馆特征词（优先级低于 ticket_catalog 付费特例，如碑林/故宫/自然博物馆等）
_FREE_PUBLIC_VENUE_KEYWORDS = (
    "国家博物馆", "博物院", "省博物馆", "市博物馆", "州博物馆", "区博物馆", "县博物馆", "自然博物馆",
    "历史博物馆", "民俗博物馆", "工业博物馆", "地质博物馆", "民族博物馆", "丝绸博物馆", "运河博物馆",
    "动漫博物馆", "湿地博物馆", "雕塑博物馆", "船政文化博物馆", "文化博物馆", "海军博物馆", "军事博物馆",
    "茶叶博物馆", "纪念馆", "陈列馆", "烈士陵园", "革命旧址", "机关旧址", "故居", "遗址", "规划馆",
    "图书馆", "文化馆", "群艺馆", "群众艺术馆", "非物质文化遗产", "工艺美术馆", "省美术馆", "市美术馆",
    "国家美术馆", "中国美术馆", "浙江美术馆", "广东美术馆", "湖南美术馆", "山东美术馆", "云南美术馆",
    "四川美术馆", "武汉美术馆", "武汉博物馆", "南京博物院", "重庆美术馆", "天津美术馆", "深圳美术馆",
    "厦门美术馆", "桂林美术馆", "成都博物馆", "成都市美术馆", "大学博物馆", "校史馆",
)

# 强付费信号词（即使含“公园/湖/广场/馆”也大概率收费，不走规则免费）
_PAID_STRONG_KEYWORDS = (
    "动物园", "野生动物", "海洋公园", "海洋世界", "极地公园", "水上乐园", "欢乐谷", "欢乐世界", "方特",
    "迪士尼", "环球", "千古情", "主题乐园", "游乐园", "缆车", "索道", "游船", "小渡", "轮渡",
    "石窟", "塔", "楼", "宫", "陵", "园", "洞", "峡谷", "瀑布", "漂流", "滑雪", "温泉", "植物园",
    "古墓", "影城", "大宅院", "书院", "府", "祠",
)

_TEMPLE_KEYWORDS = ("寺", "禅寺", "古寺", "禅院", "道观", "观音", "庙", "宫", "庵")


def _norm(text: str) -> str:
    """规范化景点名称用于匹配：去空白、中英文标点与常见括号差异。"""
    s = str(text or "").strip().lower()
    s = s.replace("（", "(").replace("）", ")").replace("·", "").replace("・", "")
    return re.sub(r"[\s\-—_]+", "", s)


def is_scenic_typecode(typecode: str | None) -> bool:
    """判断高德 typecode 是否属于景区/文博场馆（11* 或 1401-1403），显式拒绝餐饮 05* 与酒店 10*。"""
    raw = str(typecode or "").strip()
    if not raw:
        return False
    for code in raw.split("|"):
        c = code.strip()
        if not c:
            continue
        if c.startswith(_NON_SCENIC_TYPECODE_PREFIXES):
            return False
        if c.startswith(_SCENIC_TYPECODE_PREFIXES):
            return True
    return False


@lru_cache(maxsize=2)
def _load_catalog(path_str: str = str(CATALOG_PATH)) -> dict[str, list[dict[str, Any]]]:
    """加载权威门票表并按城市索引（进程级缓存）。"""
    path = Path(path_str)
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        cities = raw.get("cities") if isinstance(raw, dict) else {}
        return cities if isinstance(cities, dict) else {}
    except (OSError, ValueError):
        return {}


def clear_catalog_cache() -> None:
    """清空权威门票表与 L1 内存缓存（供测试或热更新后调用）。"""
    global _L1_HITS, _L2_HITS, _L2_MISSES
    _load_catalog.cache_clear()
    with _L1_LOCK:
        _L1_CACHE.clear()
        _L1_HITS = 0
        _L2_HITS = 0
        _L2_MISSES = 0
    with _INIT_LOCK:
        _INITIALIZED_BINDS.clear()


def clear_ticket_mem_cache() -> None:
    """仅清空 L1 进程内 LRU 缓存（保留 SQLite 持久化记录，用于模拟重启或强制回表校验）。"""
    with _L1_LOCK:
        _L1_CACHE.clear()


def _get_session_factory() -> Callable[[], Any]:
    if _SESSION_FACTORY is not None:
        return _SESSION_FACTORY
    from app.db.session import SessionLocal

    return SessionLocal


def _ensure_spot_tickets_table(db: Any) -> None:
    """幂等确保 spot_tickets 表已在当前绑定的数据库引擎上创建。"""
    bind = db.get_bind()
    bind_id = id(bind)
    if bind_id in _INITIALIZED_BINDS:
        return
    with _INIT_LOCK:
        if bind_id in _INITIALIZED_BINDS:
            return
        from app.models.db_models import SpotTicket

        SpotTicket.__table__.create(bind=bind, checkfirst=True)
        _INITIALIZED_BINDS.add(bind_id)


def _to_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def lookup_catalog_ticket(city: str, name: str) -> tuple[float, str] | None:
    """在权威门票表中按城市查找景点票价；支持精确名、别名及带排除词的前缀匹配。"""
    city_key = str(city or "").strip().rstrip("市")
    spot_norm = _norm(name)
    if not city_key or not spot_norm:
        return None
    entries = _load_catalog().get(city_key) or []
    # 1) 精确名称或别名优先
    for entry in entries:
        candidates = [entry.get("name", ""), *(entry.get("aliases") or [])]
        for cand in candidates:
            if cand and _norm(cand) == spot_norm:
                return float(entry["price_cny"]), str(entry.get("note") or "")
    # 2) 前缀匹配（如“杭州西湖风景名胜区-太子湾公园”命中“杭州西湖风景名胜区”，但排除“雷峰塔”等子景点）
    for entry in entries:
        prefix = entry.get("match_prefix")
        if not prefix:
            continue
        if spot_norm.startswith(_norm(prefix)):
            excludes = entry.get("exclude_keywords") or []
            if any(kw and _norm(kw) in spot_norm for kw in excludes):
                continue
            return float(entry["price_cny"]), str(entry.get("note") or "")
    # 3) 括号剥离匹配（如“苏州博物馆(本馆)” vs “苏州博物馆”）
    base_name = re.sub(r"\([^)]*\)", "", spot_norm)
    if base_name and base_name != spot_norm:
        for entry in entries:
            candidates = [entry.get("name", ""), *(entry.get("aliases") or [])]
            for cand in candidates:
                cand_base = re.sub(r"\([^)]*\)", "", _norm(cand))
                if cand_base and cand_base == base_name:
                    return float(entry["price_cny"]), str(entry.get("note") or "")
    return None


def _web_cache_key(city: str, name: str) -> str:
    return f"{str(city or '').strip().rstrip('市')}::{_norm(name)}"


def _l1_get(key: str) -> tuple[float, str] | None:
    """读取 L1 进程内 LRU 缓存，命中时刷新访问序，过期则自动淘汰。"""
    global _L1_HITS
    now_ts = time.time()
    with _L1_LOCK:
        item = _L1_CACHE.get(key)
        if item is None:
            return None
        if now_ts >= float(item.get("expires_at") or 0):
            _L1_CACHE.pop(key, None)
            return None
        _L1_CACHE.move_to_end(key)
        _L1_HITS += 1
        return float(item["price_cny"]), str(item.get("note") or "")


def _l1_put(key: str, price_cny: float, note: str, expires_at_ts: float, source: str = "web_search") -> None:
    """写入 L1 进程内 LRU 缓存，超过 MAX_MEM_CACHE_SIZE 自动淘汰最久未用条目。"""
    with _L1_LOCK:
        _L1_CACHE[key] = {
            "price_cny": round(float(price_cny), 1),
            "note": str(note or "")[:120],
            "source": source,
            "expires_at": float(expires_at_ts),
        }
        _L1_CACHE.move_to_end(key)
        while len(_L1_CACHE) > MAX_MEM_CACHE_SIZE:
            _L1_CACHE.popitem(last=False)


def upsert_db_tickets_batch(
    city: str,
    entries: list[dict[str, Any]],
    *,
    default_source: str = "web_search",
    default_model: str = "",
    ttl_sec: int = WEB_CACHE_TTL_SEC,
) -> int:
    """将一批景点核验票价按 (city, spot_norm) 原子 upsert 到 SQLite spot_tickets 表并回填 L1 LRU。"""
    city_clean = str(city or "").strip().rstrip("市")
    if not city_clean or not entries:
        return 0

    cleaned_rows: list[dict[str, Any]] = []
    seen_norms: set[str] = set()
    for item in entries:
        raw_name = str(item.get("name") or item.get("spot_name") or "").strip()
        spot_norm = _norm(raw_name)
        if not raw_name or not spot_norm or spot_norm in seen_norms:
            continue
        try:
            price = round(float(item["price_cny"]), 1)
        except (KeyError, TypeError, ValueError):
            continue
        if not (0.0 <= price <= MAX_REASONABLE_TICKET_CNY):
            continue
        seen_norms.add(spot_norm)
        cleaned_rows.append(
            {
                "spot_name": raw_name[:160],
                "spot_norm": spot_norm[:160],
                "price_cny": price,
                "note": str(item.get("note") or "").strip()[:240],
                "source": str(item.get("source") or default_source).strip()[:32] or default_source,
                "model": str(item.get("model") or default_model).strip()[:64],
            }
        )
    if not cleaned_rows:
        return 0

    now_utc = datetime.now(timezone.utc)
    expires_utc = now_utc + timedelta(seconds=max(60, int(ttl_sec)))
    expires_ts = expires_utc.timestamp()
    written = 0

    try:
        from app.models.db_models import SpotTicket

        factory = _get_session_factory()
        with factory() as db:
            _ensure_spot_tickets_table(db)
            norms = [r["spot_norm"] for r in cleaned_rows]
            existing_map = {
                row.spot_norm: row
                for row in db.query(SpotTicket)
                .filter(SpotTicket.city == city_clean, SpotTicket.spot_norm.in_(norms))
                .all()
            }
            for row_data in cleaned_rows:
                existing = existing_map.get(row_data["spot_norm"])
                if existing is not None:
                    existing.spot_name = row_data["spot_name"]
                    existing.price_cny = row_data["price_cny"]
                    existing.note = row_data["note"]
                    existing.source = row_data["source"]
                    existing.model = row_data["model"]
                    existing.updated_at = now_utc
                    existing.expires_at = expires_utc
                else:
                    db.add(
                        SpotTicket(
                            city=city_clean,
                            spot_norm=row_data["spot_norm"],
                            spot_name=row_data["spot_name"],
                            price_cny=row_data["price_cny"],
                            note=row_data["note"],
                            source=row_data["source"],
                            model=row_data["model"],
                            hit_count=0,
                            updated_at=now_utc,
                            expires_at=expires_utc,
                        )
                    )
                written += 1
            try:
                db.commit()
            except IntegrityError:
                # 并发请求同时写入同一景点时回退逐条 upsert，确保零冲突失败
                db.rollback()
                written = 0
                for row_data in cleaned_rows:
                    existing = (
                        db.query(SpotTicket)
                        .filter(SpotTicket.city == city_clean, SpotTicket.spot_norm == row_data["spot_norm"])
                        .first()
                    )
                    if existing is not None:
                        existing.spot_name = row_data["spot_name"]
                        existing.price_cny = row_data["price_cny"]
                        existing.note = row_data["note"]
                        existing.source = row_data["source"]
                        existing.model = row_data["model"]
                        existing.updated_at = now_utc
                        existing.expires_at = expires_utc
                    else:
                        db.add(
                            SpotTicket(
                                city=city_clean,
                                spot_norm=row_data["spot_norm"],
                                spot_name=row_data["spot_name"],
                                price_cny=row_data["price_cny"],
                                note=row_data["note"],
                                source=row_data["source"],
                                model=row_data["model"],
                                hit_count=0,
                                updated_at=now_utc,
                                expires_at=expires_utc,
                            )
                        )
                    written += 1
                db.commit()
    except SQLAlchemyError:
        # 数据库不可用时仍写入 L1 内存缓存，不阻塞主链路
        written = 0

    for row_data in cleaned_rows:
        cache_key = f"{city_clean}::{row_data['spot_norm']}"
        _l1_put(cache_key, row_data["price_cny"], row_data["note"], expires_ts, source=row_data["source"])

    return written


def upsert_db_ticket(
    city: str,
    name: str,
    price_cny: float,
    *,
    note: str = "",
    source: str = "web_search",
    model: str = "",
    ttl_sec: int = WEB_CACHE_TTL_SEC,
) -> bool:
    """将单个景点的核验票价写入 SQLite spot_tickets 表与 L1 LRU 缓存。"""
    return (
        upsert_db_tickets_batch(
            city,
            [{"name": name, "price_cny": price_cny, "note": note, "source": source, "model": model}],
            default_source=source,
            default_model=model,
            ttl_sec=ttl_sec,
        )
        > 0
    )


def lookup_db_ticket(city: str, name: str) -> tuple[float, str] | None:
    """两级查询已持久化票价：先查 L1 进程内 LRU（<0.1ms），未命中再按索引查 SQLite spot_tickets 表（<1ms）。"""
    global _L2_HITS, _L2_MISSES
    city_clean = str(city or "").strip().rstrip("市")
    spot_norm = _norm(name)
    if not city_clean or not spot_norm:
        return None

    cache_key = f"{city_clean}::{spot_norm}"
    l1_hit = _l1_get(cache_key)
    if l1_hit is not None:
        return l1_hit

    try:
        from app.models.db_models import SpotTicket

        factory = _get_session_factory()
        with factory() as db:
            _ensure_spot_tickets_table(db)
            row = (
                db.query(SpotTicket)
                .filter(SpotTicket.city == city_clean, SpotTicket.spot_norm == spot_norm)
                .first()
            )
            if row is None:
                with _L1_LOCK:
                    _L2_MISSES += 1
                return None

            now_utc = datetime.now(timezone.utc)
            expires_utc = _to_utc(row.expires_at)
            if expires_utc is None or now_utc >= expires_utc:
                with _L1_LOCK:
                    _L2_MISSES += 1
                return None

            val = float(row.price_cny)
            if not (0.0 <= val <= MAX_REASONABLE_TICKET_CNY):
                return None

            price = round(val, 1)
            note = str(row.note or "")
            source = str(row.source or "web_search")
            try:
                row.hit_count = int(row.hit_count or 0) + 1
                db.commit()
            except SQLAlchemyError:
                db.rollback()

            _l1_put(cache_key, price, note, expires_utc.timestamp(), source=source)
            with _L1_LOCK:
                _L2_HITS += 1
            return price, note
    except SQLAlchemyError:
        return None


# 向后兼容别名：现有调用方（cost_model / providers / tests）继续无缝复用两级 DB+LRU 查询
lookup_web_cached_ticket = lookup_db_ticket


def migrate_legacy_json_cache(path: Path | None = None) -> int:
    """一次性将历史 data/ticket_web_cache.json 中的未过期票价导入 SQLite spot_tickets 表。"""
    src_path = path or WEB_CACHE_PATH
    if not src_path.exists():
        return 0
    try:
        raw = json.loads(src_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(raw, dict):
        return 0

    now_ts = time.time()
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in raw.values():
        if not isinstance(item, dict):
            continue
        ts = float(item.get("updated_at") or 0)
        if ts <= 0 or (now_ts - ts) >= WEB_CACHE_TTL_SEC:
            continue
        city = str(item.get("city") or "").strip().rstrip("市")
        name = str(item.get("name") or "").strip()
        if not city or not name or item.get("price_cny") is None:
            continue
        grouped.setdefault(city, []).append(
            {
                "name": name,
                "price_cny": item["price_cny"],
                "note": str(item.get("note") or ""),
                "source": "web_search",
                "model": str(item.get("model") or ""),
            }
        )

    total = 0
    for city, rows in grouped.items():
        total += upsert_db_tickets_batch(city, rows, default_source="web_search")
    return total


def get_ticket_cache_stats() -> dict[str, Any]:
    """返回两级门票缓存统计（L1 LRU 内存占用与命中 + L2 SQLite spot_tickets 规模与来源分布）。"""
    with _L1_LOCK:
        stats: dict[str, Any] = {
            "backend": "sqlite+lru",
            "l1_size": len(_L1_CACHE),
            "l1_max_size": MAX_MEM_CACHE_SIZE,
            "l1_hits": _L1_HITS,
            "l2_hits": _L2_HITS,
            "l2_misses": _L2_MISSES,
            "db_total": 0,
            "db_active": 0,
            "db_hit_count": 0,
            "by_source": {},
        }
    try:
        from app.models.db_models import SpotTicket

        factory = _get_session_factory()
        with factory() as db:
            _ensure_spot_tickets_table(db)
            now_utc = datetime.now(timezone.utc)
            stats["db_total"] = int(db.query(func.count(SpotTicket.id)).scalar() or 0)
            stats["db_active"] = int(
                db.query(func.count(SpotTicket.id)).filter(SpotTicket.expires_at > now_utc).scalar() or 0
            )
            stats["db_hit_count"] = int(db.query(func.sum(SpotTicket.hit_count)).scalar() or 0)
            by_src = (
                db.query(SpotTicket.source, func.count(SpotTicket.id))
                .group_by(SpotTicket.source)
                .all()
            )
            stats["by_source"] = {str(src or "unknown"): int(cnt) for src, cnt in by_src}
    except SQLAlchemyError:
        pass
    return stats


def _classify_rule_ticket(name: str, category: str, amap_type: str = "") -> tuple[float, str, str]:
    """针对权威表未收录的长尾景点，结合名称与高德分类做确定性免费/保守参考定价。"""
    cat = str(category or "").strip().lower()
    if cat in ("food", "美食"):
        return 0.0, "free_food", ""

    text = str(name or "").strip()
    atype = str(amap_type or "")

    # 1) 强付费类型优先（如主题乐园/动物园/索道/石窟），避免“森林动物园”“海洋公园”被“公园”误判免费
    if any(kw in text for kw in ("动物园", "海洋公园", "海洋世界", "极地公园", "欢乐谷", "欢乐世界", "方特", "迪士尼", "环球", "千古情", "主题乐园", "游乐园")):
        return 120.0, "rule_estimated", "主题乐园/动物园参考价"
    if any(kw in text for kw in ("索道", "缆车")):
        return 80.0, "rule_estimated", "索道参考价"
    if "植物园" in text:
        return 30.0, "rule_estimated", "植物园参考价"

    # 2) 公办免费博物馆 / 纪念馆 / 美术馆 / 文化馆
    if any(kw in text for kw in _FREE_PUBLIC_VENUE_KEYWORDS):
        return 0.0, "rule_free", "公办文化场馆通常免费预约"

    # 3) 明确免费的开放式街区 / 广场 / 公园 / 湖滨 / 夜景
    if cat == "park" or "公园广场" in atype:
        if not any(kw in text for kw in ("动物园", "植物园", "主题公园", "森林公园-天门", "国家森林公园")):
            return 0.0, "rule_free", "城市公园通常免费开放"
    if any(kw in text for kw in _FREE_OPEN_SPACE_KEYWORDS):
        # 若同时包含古建/园林/石窟等典型收费后缀（如“雷峰塔”“明孝陵”），不强判免费
        if not any(kw in text for kw in ("石窟", "宝塔", "王陵", "帝陵", "影城", "大宅院", "书院")):
            return 0.0, "rule_free", "开放街区/广场/水岸通常免费"

    # 4) 宗教寺观（多数免费或低价香花券）
    if "寺庙道观" in atype or any(text.endswith(kw) for kw in ("寺", "禅寺", "古寺", "禅院", "道观", "庙", "庵")):
        return 10.0, "rule_estimated", "宗教寺观香花券参考"

    # 5) 其余未收录的民营美术馆/商业展馆/收费景点保守参考价
    if cat == "art" or "美术馆" in atype or "艺术" in text:
        return 40.0, "rule_estimated", "展馆参考票价"
    if cat == "museum" or "博物馆" in atype:
        return 30.0, "rule_estimated", "专题展馆参考票价"
    if cat == "night":
        return 0.0, "rule_free", "夜景街区/观景点通常免费"
    return 30.0, "rule_estimated", "景区参考票价"


def resolve_ticket_price(
    city: str,
    name: str,
    category: str = "",
    *,
    amap_type: str = "",
    typecode: str = "",
    raw_cost: float | None = None,
    allow_web_cache: bool = True,
) -> tuple[float, str, str]:
    """统一门票解析入口：返回 (单人参考票价, price_source, note)。"""
    cat = str(category or "").strip().lower()
    if cat in ("food", "美食"):
        return 0.0, "free_food", ""
    if typecode and any(c.strip().startswith("05") for c in str(typecode).split("|") if c.strip()):
        return 0.0, "free_food", ""

    # 1) 权威 59 城门票库
    cat_hit = lookup_catalog_ticket(city, name)
    if cat_hit is not None:
        return round(cat_hit[0], 1), "catalog_verified", cat_hit[1]

    # 2) 14 天联网核价磁盘缓存
    if allow_web_cache:
        web_hit = lookup_web_cached_ticket(city, name)
        if web_hit is not None:
            return web_hit[0], "web_search_cached", web_hit[1]

    # 3) 高德有效景区 business.cost（仅在 typecode 确属景区/文博且价格合理时采纳）
    if raw_cost is not None and is_scenic_typecode(typecode) and 0.0 <= float(raw_cost) <= MAX_REASONABLE_TICKET_CNY:
        return round(float(raw_cost), 1), "amap_cost", "高德景区参考消费"

    # 4) 确定性免费公共场馆/街区规则与保守分类参考价
    return _classify_rule_ticket(name, category, amap_type)


def ticket_web_search_enabled() -> bool:
    """判断是否开启百炼在线联网核价开关且配置了可用的 LLM API Key。"""
    if "TICKET_WEB_SEARCH" in os.environ:
        enabled = os.getenv("TICKET_WEB_SEARCH", "0").lower() in ("1", "true", "yes", "on")
    else:
        enabled = bool(settings.ticket_web_search)
    return enabled and bool(settings.llm_api_key)


def web_search_spot_tickets(
    city: str,
    spot_names: list[str],
    *,
    force_refresh: bool = False,
    timeout: float = 10.0,
) -> dict[str, dict[str, Any]]:
    """通过阿里云百炼千问（enable_search=True）批量联网核验未收录景区官方成人票价并持久化缓存 14 天。"""
    city_clean = str(city or "").strip().rstrip("市")
    if not city_clean or not spot_names or not settings.llm_api_key:
        return {}

    base_url = (settings.llm_base_url or "").rstrip("/")
    # 百炼 OpenAI 兼容端点才原生支持 enable_search
    if not base_url or ("dashscope" not in base_url.lower() and "aliyuncs.com" not in base_url.lower()):
        return {}

    resolved: dict[str, dict[str, Any]] = {}
    pending: list[str] = []
    for raw_name in spot_names:
        name = str(raw_name or "").strip()
        if not name or name in pending:
            continue
        if not force_refresh:
            hit = lookup_db_ticket(city_clean, name)
            if hit is not None:
                resolved[name] = {"price_cny": hit[0], "note": hit[1], "price_source": "web_search_cached"}
                continue
        pending.append(name)

    if not pending:
        return resolved

    pending = pending[:8]
    model = os.getenv("TICKET_SEARCH_MODEL") or settings.ticket_search_model or "qwen-plus"
    url = f"{base_url}/chat/completions"
    system_prompt = (
        "你是景区官方门票核查助手。请联网查询每个景点的最新官方成人普通参考门票价格（单位：人民币元）。\n"
        "严格要求：\n"
        "1. 免费开放或免费预约的广场、街区、公园、公办博物馆必须返回 price_cny=0；\n"
        "2. 收费景区返回常规成人大门票或常规联票参考价（整数或 1 位小数，不含餐饮/导游/二次消费）；\n"
        "3. 无法核实价格时 price_cny 返回 null，严禁编造；\n"
        '4. 只输出合法 JSON：{"tickets": [{"name": "原景点名", "price_cny": 60, "note": "简短票价说明"}]}。'
    )
    user_prompt = f"城市：{city_clean}\n待核查景点（请原样保留 name 字段）：{json.dumps(pending, ensure_ascii=False)}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.0,
        "enable_search": True,
    }
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
    }

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            body = resp.json()
        content = (((body.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""
        parsed = parse_json_loose(content)
    except Exception:  # noqa: BLE001  联网核价异常时静默降级，不阻塞主链路
        return resolved

    if not isinstance(parsed, dict) or not isinstance(parsed.get("tickets"), list):
        return resolved

    norm_to_orig = {_norm(n): n for n in pending}
    to_persist: list[dict[str, Any]] = []
    for item in parsed["tickets"]:
        if not isinstance(item, dict):
            continue
        raw_item_name = str(item.get("name") or "").strip()
        raw_price = item.get("price_cny")
        if not raw_item_name or raw_price is None:
            continue
        try:
            price = round(float(str(raw_price).replace("¥", "").replace("元", "").strip()), 1)
        except ValueError:
            continue
        if not (0.0 <= price <= MAX_REASONABLE_TICKET_CNY):
            continue
        matched_orig = norm_to_orig.get(_norm(raw_item_name))
        if matched_orig is None:
            # 容错：去掉城市名前缀后再比对（如模型返回“杭州灵隐寺”对应“灵隐寺”）
            stripped = _norm(raw_item_name)
            city_norm = _norm(city_clean)
            if stripped.startswith(city_norm):
                matched_orig = norm_to_orig.get(stripped[len(city_norm):])
        if matched_orig is None:
            continue
        note = str(item.get("note") or "").strip()[:120]
        to_persist.append(
            {
                "name": matched_orig,
                "price_cny": price,
                "note": note,
                "source": "web_search",
                "model": model,
            }
        )
        resolved[matched_orig] = {"price_cny": price, "note": note, "price_source": "web_search"}

    if to_persist:
        upsert_db_tickets_batch(city_clean, to_persist, default_source="web_search", default_model=model)
    return resolved
