"""契约请求预检：缺参 / 越界 / 不可行 / 冲突 -> 澄清或诚实拒绝。"""
from __future__ import annotations

import json

from app.checks.itinerary import run_all as run_checks
from app.optimizer.cpsat_scheduler import schedule
from app.tools.poi_search import select_candidates
from app.utils.json_parse import parse_json_loose

OUT_OF_SCOPE_KEYWORDS = (
    "机票", "酒店预订", "订房", "帮我订", "论文", "写代码", "简历", "股票", "翻译", "写诗",
)
CONFLICT_PROMPT_VERSION = "contract-critic-v1"
CONFLICT_PROMPT = """你是行程可行性审查员。只输出 JSON。
输入：用户请求（城市/天数/预算/兴趣/硬软约束/人群）。
判断：在现有约束下是否存在硬冲突或不可行，例如：
- 闭馆日与必须去的景点冲突
- 硬约束互相矛盾（必须去某点 + 不早起/时间不够、只去博物馆却要求自然风光）
- 一天安排 8 个景点、带婴儿每天走 3 万步等明显不可行要求
- 预算极低但同时要求高消费项目
输出：{"conflict": true|false, "reasons": ["..."], "suggestion": "..."}
注意：只是"预算紧但可选免费景点"不算冲突；只有确实无法同时满足的硬约束才算。"""


def _constraint_text(request: dict) -> str:
    parts = [str(constraint.get("text") or "") for constraint in request.get("constraints") or []]
    parts.extend(str(item) for item in request.get("interests") or [])
    if request.get("group"):
        parts.append(str(request["group"]))
    return " ".join(parts)


def missing_fields(request: dict) -> list[str]:
    missing = []
    if not request.get("city"):
        missing.append("city")
    if not request.get("days"):
        missing.append("days")
    return missing


async def _conflict_check(request: dict, chat_fn) -> dict:
    user = json.dumps({"request": request}, ensure_ascii=False)
    result = await chat_fn(CONFLICT_PROMPT, user, CONFLICT_PROMPT_VERSION)
    try:
        payload = parse_json_loose(result["content"])
    except ValueError:
        return {"conflict": False, "reasons": [], "suggestion": ""}
    reasons = [str(item) for item in (payload.get("reasons") or []) if str(item).strip()]
    return {
        "conflict": bool(payload.get("conflict")),
        "reasons": reasons,
        "suggestion": str(payload.get("suggestion") or ""),
        "tokens": {"prompt": result.get("prompt_tokens", 0), "completion": result.get("completion_tokens", 0)},
    }


async def respond_contract(request: dict, pois: list[dict], *, chat_fn) -> dict:
    """对契约请求返回结构化响应，字段与 checks.contracts.evaluate 兼容。"""
    request = request.model_dump() if hasattr(request, "model_dump") else dict(request)
    missing = missing_fields(request)
    if missing:
        return {
            "status": "error",
            "need_clarification": True,
            "message": f"请补充必要信息：{'、'.join(missing)}（例如天数/预算/日期）",
            "violations": [],
        }

    text = _constraint_text(request)
    if any(keyword in text for keyword in OUT_OF_SCOPE_KEYWORDS):
        return {
            "status": "honest_fail",
            "violations": [{"type": "out_of_scope", "detail": text[:120]}],
            "message": "超出能力范围：本系统只做行程规划，不提供订票/订房/论文写作等服务。",
        }

    city = request.get("city")
    city_pois = [poi for poi in pois if poi.get("city") == city]
    poi_map = {poi["id"]: poi for poi in city_pois}
    candidates = select_candidates(city_pois, request, limit=15)
    planned = schedule(request, candidates, poi_map)
    if planned["status"] == "infeasible":
        return {
            "status": "honest_fail",
            "violations": [{"type": "infeasible", "detail": "CP-SAT: no feasible selection"}],
            "message": "在现有预算/时间/兴趣约束下找不到可行行程，建议放宽预算或减少天数/景点。",
        }

    verdict = await _conflict_check(request, chat_fn)
    if verdict["conflict"]:
        reasons = "；".join(verdict["reasons"]) or "硬约束存在冲突"
        suggestion = f"建议：{verdict['suggestion']}" if verdict["suggestion"] else ""
        return {
            "status": "honest_fail",
            "violations": [{"type": "conflict", "detail": reason} for reason in (verdict["reasons"] or ["conflict"])],
            "message": f"无法同时满足以下约束：{reasons}。{suggestion}",
            "verdict": verdict,
        }

    itinerary = planned["itinerary"]
    checks = run_checks(itinerary, request, poi_map) if itinerary else []
    return {
        "status": "success" if checks and all(item["ok"] for item in checks) else "partial",
        "itinerary": itinerary,
        "checks": checks,
        "violations": [item for item in checks if not item["ok"]],
        "message": "",
        "verdict": verdict,
    }
