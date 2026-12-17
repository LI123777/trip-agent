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
from app.utils.time_grid import from_min, haversine_km, to_min, travel_minutes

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
    """计算两点间保守通勤分钟数（以 STRICT_ROAD_FACTOR=1.5 放大路网系数，确保通过独立严格时间校验）。"""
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
    must_visit_ids: set[str] | None = None,
    min_non_food_per_day: int = 0,
    travelers: int = 1,
):
    """阶段 1：布尔变量 x[p][d]。返回 (model, x)。"""
    model = cp_model.CpModel()
    interests = set((weights or {}).get("interests") or [])
    scores = [score_poi(poi, interests) for poi in pois]
    must_set = set(must_visit_ids or set())
    x: dict[tuple[int, int], cp_model.IntVar] = {}
    for index in range(len(pois)):
        for day in range(days):
            x[index, day] = model.NewBoolVar(f"x_{index}_{day}")

    # 每个 POI 最多访问一次；必去点恰好访问一次
    for index in range(len(pois)):
        visit_sum = sum(x[index, day] for day in range(days))
        if pois[index].get("id") in must_set:
            model.Add(visit_sum == 1)
        else:
            model.Add(visit_sum <= 1)

    # 每天点数（及可选的每日最少非美食景点约束）
    non_food_indexes = [index for index in range(len(pois)) if pois[index].get("category") != "food"]
    for day in range(days):
        model.Add(sum(x[index, day] for index in range(len(pois))) >= min_per_day)
        model.Add(sum(x[index, day] for index in range(len(pois))) <= max_per_day)
        if min_non_food_per_day > 0 and non_food_indexes:
            model.Add(sum(x[index, day] for index in non_food_indexes) >= min_non_food_per_day)

    # 预算：只约束门票（乘以同行人数，与 cost_model 全费用口径对齐）；酒店/餐饮/交通等固定费用先扣除
    if budget is not None:
        available = max(int(budget) - int(fixed_cost), 0)
        headcount = max(int(travelers or 1), 1)
        model.Add(
            sum(
                (0 if str(pois[index].get("category") or "").lower() == "food" else int(round(float(pois[index].get("ticket_cny") or 0))))
                * headcount
                * x[index, day]
                for index in range(len(pois))
                for day in range(days)
            )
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


def _simulate_permutation(permutation: tuple[str, ...], pois: dict, start_min: int) -> tuple[list[dict], int, int, int] | None:
    """按指定最早出发时间模拟单日排程，返回 (spots, travel_total, first_start, last_end) 或 None。"""
    if not permutation:
        return [], 0, start_min, start_min
    clock = start_min
    previous: dict | None = None
    travel_total = 0
    spots: list[dict] = []
    first_start: int | None = None
    for poi_id in permutation:
        poi = pois[poi_id]
        if previous is not None:
            travel = _travel_minutes(previous, poi)
            travel_total += travel
            clock += travel
        clock = max(clock, to_min(poi.get("open", "09:00")))
        duration = int(poi.get("duration_min") or 90)
        if clock + duration > to_min(poi.get("close", "17:00")):
            return None
        if first_start is None:
            first_start = clock
        spots.append(
            {
                "poi_id": poi_id,
                "name": poi["name"],
                "start": from_min(clock),
                "end": from_min(clock + duration),
            }
        )
        clock += duration
        previous = poi
    if first_start is None:
        return None
    return spots, travel_total, first_start, clock


def order_day(poi_ids: list[str], pois: dict, start_min: int = START_MIN) -> dict | None:
    """阶段 2：每天 <=4 个点全排列，选可行且交通最短的顺序。

    当同一天混排白天点与晚开夜景 POI 导致 `last_end - first_start > DAY_LIMIT_MIN` 时，
    自动尝试顺延首点出发时间（不早于 start_min），以同时满足营业时间窗与 <=10h 日跨度约束。
    """
    best: dict | None = None
    best_travel = math.inf
    for permutation in itertools.permutations(poi_ids):
        sim = _simulate_permutation(permutation, pois, start_min)
        if sim is None:
            continue
        spots, travel_total, first_start, last_end = sim
        if last_end - first_start > DAY_LIMIT_MIN:
            shifted_start = max(start_min, last_end - DAY_LIMIT_MIN)
            if shifted_start <= first_start:
                continue
            shifted = _simulate_permutation(permutation, pois, shifted_start)
            if shifted is None:
                continue
            spots, travel_total, first_start, last_end = shifted
            if last_end - first_start > DAY_LIMIT_MIN:
                continue
        if travel_total < best_travel:
            best_travel = travel_total
            best = {"spots": spots, "travel_min": travel_total}
    return best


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


def _parse_start_min(options: dict) -> int:
    """从 solver_options 解析每日最早出发分钟数（钳制在 06:00–18:00，非法或缺失时回退默认 09:00）。"""
    raw = options.get("earliest_start_min")
    if isinstance(raw, (int, float)):
        return max(6 * 60, min(int(raw), 18 * 60))
    hhmm = options.get("earliest_start")
    if isinstance(hhmm, str) and ":" in hhmm:
        try:
            return max(6 * 60, min(to_min(hhmm.strip()), 18 * 60))
        except (TypeError, ValueError):
            pass
    return START_MIN


def _diagnose_infeasibility(
    *,
    budget: int | None,
    effective_fixed: int,
    candidates: list[dict],
    free_days_count: int,
    min_per_day: int,
    max_per_day: int,
    must_visit_ids: set[str],
    missing_must_visit: list[str],
    pois: dict,
    earliest_start_min: int,
    min_non_food_per_day: int,
    interests: set[str] | None = None,
    exclude_categories: set[str] | None = None,
    travelers: int = 1,
) -> dict:
    """结构化不可行诊断：定位冲突原因并给出可执行的松弛建议，供 Agent 自主修复或诚实解释。"""
    req_interests = set(interests or set())
    excluded_cats = set(exclude_categories or set())
    if req_interests and excluded_cats:
        conflicting = sorted(
            cat
            for interest in req_interests
            for cat in (INTEREST_CATEGORIES.get(interest) or set())
            if cat in excluded_cats
        )
        matched_left = sum(1 for poi in candidates if req_interests & set(poi.get("tags") or []))
        if conflicting and matched_left < free_days_count * min_per_day:
            return {
                "reason_code": "exclude_conflicts_with_interest",
                "message": f"exclude_categories 包含与核心兴趣 {sorted(req_interests)} 重叠的类别 {conflicting}，剩余匹配候选仅 {matched_left} 个",
                "relaxation_hints": [
                    f"从 exclude_categories 中移除 {conflicting}（雨天备选仅建议排除 park）",
                    "放宽 exclude_ids 或扩大候选池",
                ],
            }
    if budget is not None and effective_fixed > int(budget):
        return {
            "reason_code": "fixed_cost_exceeds_budget",
            "message": f"固定费用（含锁定天门票）¥{effective_fixed} 已超过总预算 ¥{int(budget)}",
            "relaxation_hints": ["提高总预算", "降低酒店档次（如改为经济型）", "减少行程天数"],
        }
    if missing_must_visit:
        return {
            "reason_code": "must_visit_not_found",
            "message": f"必去点不在当前城市 POI 库中：{missing_must_visit[:5]}",
            "relaxation_hints": ["先用 search_pois 核实有效 poi_id 后再传入 must_visit_ids"],
        }
    if len(must_visit_ids) > free_days_count * max_per_day:
        return {
            "reason_code": "too_many_must_visit",
            "message": f"必去点数 {len(must_visit_ids)} 超过可排容量（{free_days_count} 天 × 每日最多 {max_per_day} 点）",
            "relaxation_hints": ["减少 must_visit_ids 数量", "调大 max_per_day（最多 4）或增加行程天数"],
        }
    if budget is not None and must_visit_ids:
        headcount = max(int(travelers or 1), 1)
        must_tickets = sum(
            (0 if str(pois[pid].get("category") or "").lower() == "food" else int(round(float(pois[pid].get("ticket_cny") or 0)))) * headcount
            for pid in must_visit_ids
            if pid in pois
        )
        available = max(int(budget) - effective_fixed, 0)
        if must_tickets > available:
            return {
                "reason_code": "must_visit_exceeds_budget",
                "message": f"必去点门票合计 ¥{must_tickets} 超过剩余门票预算 ¥{available}",
                "relaxation_hints": ["移除部分高门票必去点", "提高预算或降低酒店档次"],
            }
    if len(candidates) < free_days_count * min_per_day:
        return {
            "reason_code": "insufficient_candidates",
            "message": f"可用候选点仅 {len(candidates)} 个，不足以安排 {free_days_count} 天 × 每天至少 {min_per_day} 个点",
            "relaxation_hints": ["减少 exclude_ids / exclude_categories 过滤条件", "扩大候选 POI 池"],
        }
    if min_non_food_per_day > 0:
        non_food_count = sum(1 for poi in candidates if poi.get("category") != "food")
        if non_food_count < free_days_count * min_non_food_per_day:
            return {
                "reason_code": "insufficient_non_food_candidates",
                "message": f"非美食候选点仅 {non_food_count} 个，无法满足每天至少 {min_non_food_per_day} 个非美食景点",
                "relaxation_hints": ["补充非美食景点候选或放宽 exclude_categories"],
            }
    closed_conflicts = [
        pois[pid]["name"]
        for pid in must_visit_ids
        if pid in pois and max(earliest_start_min, to_min(pois[pid].get("open", "09:00"))) + int(pois[pid].get("duration_min") or 90) > to_min(pois[pid].get("close", "17:00"))
    ]
    if closed_conflicts:
        return {
            "reason_code": "time_window_conflict",
            "message": f"出发时间 {from_min(earliest_start_min)} 与必去点营业时间冲突：{closed_conflicts[:4]}",
            "relaxation_hints": ["提早 earliest_start（如改为 09:00 或 09:30）", "调整必去点列表"],
        }
    return {
        "reason_code": "constraints_overconstrained",
        "message": "预算、营业时间、出发时间或必去/排除约束组合下无可行解",
        "relaxation_hints": ["放宽 earliest_start", "减少 must_visit_ids 或 exclude_ids", "放宽预算或每日点位上限"],
    }


def schedule(
    request: dict,
    candidates: list[dict],
    pois: dict,
    *,
    solver_options: dict | None = None,
) -> dict:
    """完整排程。支持可选 solver_options（must_visit_ids / exclude_ids / exclude_categories /
    earliest_start / earliest_start_min / max_per_day / min_per_day / min_non_food_per_day / locked_days）。

    返回 {status, itinerary, objective, solve_ms, fallback, reason?, diagnosis?}。
    """
    started = time.time()
    options = dict(solver_options or {})
    days = int(request.get("days") or 1)
    travelers = max(int(request.get("travelers") or 1), 1)
    budget = request.get("budget_cny")
    fixed = fixed_cost(request)

    raw_locked = options.get("locked_days") or {}
    locked_days: dict[int, list[dict]] = {}
    locked_poi_ids: set[str] = set()
    locked_tickets = 0
    for day_key, spots in raw_locked.items():
        try:
            day_no = int(day_key)
        except (TypeError, ValueError):
            continue
        if not (1 <= day_no <= days) or not isinstance(spots, list):
            continue
        normalized_spots = []
        for spot in spots:
            if not isinstance(spot, dict):
                continue
            pid = str(spot.get("poi_id") or "")
            if pid:
                locked_poi_ids.add(pid)
                poi_obj = pois.get(pid) or {}
                if str(poi_obj.get("category") or "").lower() != "food":
                    locked_tickets += int(round(float(poi_obj.get("ticket_cny") or 0))) * travelers
            normalized_spots.append(dict(spot))
        if normalized_spots:
            locked_days[day_no] = normalized_spots

    effective_fixed = fixed + locked_tickets
    free_day_numbers = [day_no for day_no in range(1, days + 1) if day_no not in locked_days]
    if not free_day_numbers:
        days_out = [{"day": day_no, "spots": locked_days[day_no]} for day_no in range(1, days + 1)]
        return {
            "status": "ok",
            "itinerary": {"city": request.get("city"), "days": days_out},
            "objective": 0,
            "solve_ms": int((time.time() - started) * 1000),
            "fallback": False,
        }

    exclude_ids = {str(pid) for pid in (options.get("exclude_ids") or []) if pid} | locked_poi_ids
    exclude_categories = {str(cat) for cat in (options.get("exclude_categories") or []) if cat}
    raw_must_ids = [str(pid) for pid in (options.get("must_visit_ids") or []) if pid]
    missing_must_visit = [pid for pid in raw_must_ids if pid not in pois]
    must_visit_ids = {pid for pid in raw_must_ids if pid in pois and pid not in locked_poi_ids and pid not in exclude_ids}

    earliest_start_min = _parse_start_min(options)
    min_per_day = max(1, min(int(options.get("min_per_day") or MIN_PER_DAY), 4))
    max_per_day_opt = max(min_per_day, min(int(options.get("max_per_day") or MAX_PER_DAY), 4))
    min_non_food_per_day = max(0, min(int(options.get("min_non_food_per_day") or 0), max_per_day_opt))

    # 过滤候选池并确保有效 must_visit_ids 在候选池中
    seen_ids: set[str] = set()
    filtered_candidates: list[dict] = []
    for poi in candidates:
        pid = poi.get("id")
        if not pid or pid not in pois or pid in seen_ids or pid in exclude_ids:
            continue
        if poi.get("category") in exclude_categories and pid not in must_visit_ids:
            continue
        seen_ids.add(pid)
        filtered_candidates.append(poi)
    for pid in must_visit_ids:
        if pid not in seen_ids:
            seen_ids.add(pid)
            filtered_candidates.append(pois[pid])

    def _infeasible(reason: str | None = None) -> dict:
        diagnosis = _diagnose_infeasibility(
            budget=budget,
            effective_fixed=effective_fixed,
            candidates=filtered_candidates,
            free_days_count=len(free_day_numbers),
            min_per_day=min_per_day,
            max_per_day=max_per_day_opt,
            must_visit_ids=must_visit_ids,
            missing_must_visit=missing_must_visit,
            pois=pois,
            earliest_start_min=earliest_start_min,
            min_non_food_per_day=min_non_food_per_day,
            interests=set(request.get("interests") or []),
            exclude_categories=exclude_categories,
            travelers=travelers,
        )
        return {
            "status": "infeasible",
            "itinerary": None,
            "objective": 0,
            "solve_ms": int((time.time() - started) * 1000),
            "fallback": False,
            "reason": reason or diagnosis["message"],
            "diagnosis": diagnosis,
        }

    if budget is not None and effective_fixed > int(budget):
        return _infeasible(f"fixed_cost {effective_fixed} > budget {budget}")
    if missing_must_visit:
        return _infeasible()
    if not filtered_candidates or len(filtered_candidates) < len(free_day_numbers) * min_per_day:
        return _infeasible()

    interests = list(request.get("interests") or [])
    itinerary = None
    objective = 0
    gradual_non_food = max(0, min_non_food_per_day - 1)
    attempt_configs = [
        (max_per_day_opt, True, min_non_food_per_day),
        (min_per_day, True, min(min_non_food_per_day, min_per_day)),
        (max_per_day_opt, True, gradual_non_food),
        (min_per_day, True, min(gradual_non_food, min_per_day)),
        (max_per_day_opt, True, 0),
        (min_per_day, True, 0),
        (max_per_day_opt, False, min_non_food_per_day),
        (min_per_day, False, 0),
    ]
    # 去重避免重复求解
    unique_attempts: list[tuple[int, bool, int]] = []
    for cfg in attempt_configs:
        if cfg not in unique_attempts:
            unique_attempts.append(cfg)

    for attempt_max, enforce_interest, attempt_non_food in unique_attempts:
        model, x = build_selection_model(
            filtered_candidates,
            len(free_day_numbers),
            budget,
            weights={"interests": interests},
            min_per_day=min_per_day,
            max_per_day=attempt_max,
            enforce_interest=enforce_interest,
            fixed_cost=effective_fixed,
            must_visit_ids=must_visit_ids,
            min_non_food_per_day=attempt_non_food,
            travelers=travelers,
        )
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = MAX_SOLVE_SECONDS
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = SOLVER_SEED
        status = solver.Solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            continue
        selected = [
            [filtered_candidates[index]["id"] for index in range(len(filtered_candidates)) if solver.Value(x[index, day_idx])]
            for day_idx in range(len(free_day_numbers))
        ]
        solved_by_day: dict[int, list[dict]] = {}
        feasible = True
        for day_no, poi_ids in zip(free_day_numbers, selected):
            ordered = order_day(poi_ids, pois, start_min=earliest_start_min)
            if ordered is None:
                feasible = False
                break
            solved_by_day[day_no] = ordered["spots"]
        if feasible:
            merged_days = [
                {"day": day_no, "spots": locked_days.get(day_no) or solved_by_day[day_no]}
                for day_no in range(1, days + 1)
            ]
            itinerary = {"city": request.get("city"), "days": merged_days}
            objective = int(solver.ObjectiveValue())
            break

    if itinerary is None:
        # 显式指定了 must_visit_ids 或 locked_days 时不悄悄用贪心丢掉约束，直接返回不可行诊断
        if must_visit_ids or locked_days or options:
            return _infeasible()
        fallback = _fallback(request, filtered_candidates, pois)
        if not fallback:
            return _infeasible()
        return {
            "status": "fallback",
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
