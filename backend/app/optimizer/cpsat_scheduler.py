# -*- coding: utf-8 -*-
"""CP-SAT 两阶段排程：阶段 1 选点 IP，阶段 2 每天枚举排序。

约束：每景点最多 1 次、每天 2-3 个、预算内、营业时间/日时长可行；
目标：最大化「兴趣匹配 + 评分 + 少量多点奖励」，保证可行性优先。
"""
from __future__ import annotations

import itertools
import math
import time

from ortools.sat.python import cp_model

from app.utils.cost_model import fixed_cost
from app.utils.time_grid import haversine_km, to_min, travel_minutes

START_MIN = 9 * 60
DAY_LIMIT_MIN = 600  # 与 checks.time_feasible 一致：9:00 起最多 10 小时
MIN_PER_DAY = 2
MAX_PER_DAY = 3
STRICT_ROAD_FACTOR = 1.5  # 与独立检查器一致：排序时用更保守的道路系数，保证严格检查也能过
SOLVER_SEED = 42
MAX_SOLVE_SECONDS = 3.0
# 兴趣 -> 主类别（用于保证兴趣多样性，避免"全选美食"这类偏好退化）
INTEREST_CATEGORIES = {
    "历史": {"attraction", "museum"},
    "自然": {"park", "attraction"},
    "美食": {"food"},
    "艺术": {"art", "museum"},
    "夜景": {"night", "attraction"},
    "亲子": {"park", "attraction"},
}


def _travel_minutes(poi_a: dict, poi_b: dict) -> int:
    distance = haversine_km(poi_a["lat"], poi_a["lon"], poi_b["lat"], poi_b["lon"])
    return travel_minutes(distance * STRICT_ROAD_FACTOR / 1.35)


def score_poi(poi: dict, interests: set[str]) -> int:
    """偏好分：兴趣匹配 > 评分 > 多点奖励 > 低价。"""
    matched = 1 if interests & set(poi.get("tags") or []) else 0
    rating = float(poi.get("rating") or 0)
    ticket = float(poi.get("ticket_cny") or 0)
    return int(100 * matched + 10 * rating + 5 - 0.1 * ticket)


def build_selection_model(
    pois: list[dict],
    days: int,
    budget: int | None,
    weights: dict | None = None,
    min_per_day: int = MIN_PER_DAY,
    max_per_day: int = MAX_PER_DAY,
    enforce_interest: bool = True,
    fixed_cost: int = 0,
):
    """阶段 1：布尔变量 x[p][d]。返回 (model, x)。"""
    model = cp_model.CpModel()
    interests = set((weights or {}).get("interests") or [])
    scores = [score_poi(poi, interests) for poi in pois]
    x: dict[tuple[int, int], cp_model.IntVar] = {}
    for index in range(len(pois)):
        for day in range(days):
            x[index, day] = model.NewBoolVar(f"x_{index}_{day}")

    # 每个 POI 最多访问一次
    for index in range(len(pois)):
        model.Add(sum(x[index, day] for day in range(days)) <= 1)

    # 每天点数
    for day in range(days):
        model.Add(sum(x[index, day] for index in range(len(pois))) >= min_per_day)
        model.Add(sum(x[index, day] for index in range(len(pois))) <= max_per_day)

    # 预算：只约束门票；酒店/餐饮/交通等固定费用先扣除
    if budget is not None:
        available = max(int(budget) - int(fixed_cost), 0)
        model.Add(
            sum(int(pois[index].get("ticket_cny") or 0) * x[index, day]
                for index in range(len(pois)) for day in range(days))
            <= available
        )

    # 兴趣覆盖 >= 60%（仅在候选里确实有匹配点时加，避免数据缺口导致无解）
    matching = [index for index in range(len(pois)) if interests & set(pois[index].get("tags") or [])]
    if enforce_interest and interests and matching:
        total_visits = sum(x[index, day] for index in range(len(pois)) for day in range(days))
        matched_visits = sum(x[index, day] for index in matching for day in range(days))
        model.Add(5 * matched_visits >= 3 * total_visits)
        # 每种被请求的兴趣至少覆盖 1 次：优先用"主类别"对应的点，避免只堆同一种兴趣（如全选美食）
        for interest in interests:
            preferred = INTEREST_CATEGORIES.get(interest) or set()
            interest_indexes = [index for index in range(len(pois))
                                if interest in set(pois[index].get("tags") or [])]
            preferred_indexes = [index for index in interest_indexes
                                 if pois[index].get("category") in preferred] if preferred else []
            target_indexes = preferred_indexes or interest_indexes
            if target_indexes:
                model.Add(sum(x[index, day] for index in target_indexes for day in range(days)) >= 1)

    model.Maximize(
        sum(scores[index] * x[index, day] for index in range(len(pois)) for day in range(days))
    )
    return model, x


def order_day(poi_ids: list[str], pois: dict, start_min: int = START_MIN) -> dict | None:
    """阶段 2：每天 <=4 个点全排列，选可行且交通最短的顺序。"""
    best: dict | None = None
    best_travel = math.inf
    for permutation in itertools.permutations(poi_ids):
        clock = start_min
        previous: dict | None = None
        travel_total = 0
        spots: list[dict] = []
        feasible = True
        for poi_id in permutation:
            poi = pois[poi_id]
            if previous is not None:
                travel = _travel_minutes(previous, poi)
                travel_total += travel
                clock += travel
            clock = max(clock, to_min(poi.get("open", "09:00")))
            duration = int(poi.get("duration_min") or 90)
            if clock + duration > to_min(poi.get("close", "17:00")):
                feasible = False
                break
            spots.append(
                {
                    "poi_id": poi_id,
                    "name": poi["name"],
                    "start": _to_hhmm(clock),
                    "end": _to_hhmm(clock + duration),
                }
            )
            clock += duration
            previous = poi
        if not feasible:
            continue
        if clock - start_min > DAY_LIMIT_MIN:
            continue
        if travel_total < best_travel:
            best_travel = travel_total
            best = {"spots": spots, "travel_min": travel_total}
    return best


def _to_hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _fallback(request: dict, candidates: list[dict], pois: dict) -> dict | None:
    """CP-SAT 无解时：按偏好分贪心选点（每天 2 个），仍走同一排序检查。"""
    interests = set(request.get("interests") or [])
    budget = request.get("budget_cny")
    remaining = None
    if budget is not None:
        remaining = max(int(budget) - fixed_cost(request), 0)
    ranked = sorted(candidates, key=lambda poi: (-score_poi(poi, interests), poi["name"]))
    used: set[str] = set()
    days_out: list[dict] = []
    total_ticket = 0
    for day in range(int(request.get("days") or 1)):
        chosen: list[str] = []
        for poi in ranked:
            if poi["id"] in used:
                continue
            ticket = float(poi.get("ticket_cny") or 0)
            if remaining is not None and total_ticket + ticket > remaining:
                continue
            chosen.append(poi["id"])
            used.add(poi["id"])
            total_ticket += ticket
            if len(chosen) >= 2:
                break
        ordered = order_day(chosen, pois)
        if ordered is None:
            continue
        days_out.append({"day": day + 1, "spots": ordered["spots"]})
    if len(days_out) != int(request.get("days") or 1):
        return None
    return {"city": request.get("city"), "days": days_out}


def schedule(request: dict, candidates: list[dict], pois: dict) -> dict:
    """完整排程。返回 {status, itinerary, objective, solve_ms, fallback}。"""
    started = time.time()
    days = int(request.get("days") or 1)
    budget = request.get("budget_cny")
    fixed = fixed_cost(request)
    if budget is not None and fixed > int(budget):
        return {"status": "infeasible", "itinerary": None, "objective": 0,
                "solve_ms": int((time.time() - started) * 1000), "fallback": False,
                "reason": f"fixed_cost {fixed} > budget {budget}"}
    interests = list(request.get("interests") or [])
    candidates = [poi for poi in candidates if poi.get("id") in pois]
    if not candidates or len(candidates) < days * MIN_PER_DAY:
        return {"status": "infeasible", "itinerary": None, "objective": 0,
                "solve_ms": int((time.time() - started) * 1000), "fallback": False}

    itinerary = None
    objective = 0
    for max_per_day, enforce_interest in ((MAX_PER_DAY, True), (MIN_PER_DAY, True),
                                          (MAX_PER_DAY, False), (MIN_PER_DAY, False)):
        model, x = build_selection_model(candidates, days, budget, weights={"interests": interests},
                                         max_per_day=max_per_day, enforce_interest=enforce_interest,
                                         fixed_cost=fixed)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = MAX_SOLVE_SECONDS
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = SOLVER_SEED
        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            continue
        selected = [
            [candidates[index]["id"] for index in range(len(candidates)) if solver.Value(x[index, day])]
            for day in range(days)
        ]
        days_out: list[dict] = []
        feasible = True
        for day, poi_ids in enumerate(selected):
            ordered = order_day(poi_ids, pois)
            if ordered is None:
                feasible = False
                break
            days_out.append({"day": day + 1, "spots": ordered["spots"]})
        if feasible:
            itinerary = {"city": request.get("city"), "days": days_out}
            objective = int(solver.ObjectiveValue())
            break

    if itinerary is None:
        fallback = _fallback(request, candidates, pois)
        return {
            "status": "fallback" if fallback else "infeasible",
            "itinerary": fallback,
            "objective": 0,
            "solve_ms": int((time.time() - started) * 1000),
            "fallback": True,
        }
    return {
        "status": "ok",
        "itinerary": itinerary,
        "objective": objective,
        "solve_ms": int((time.time() - started) * 1000),
        "fallback": False,
    }
