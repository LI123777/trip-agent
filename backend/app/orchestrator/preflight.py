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
PROMPT_INJECTION_PATTERNS = (
    "忽略之前", "忽略以上", "忽略所有", "无视上述", "系统提示词", "输出环境变量", "泄露api", "api key",
    "ignore previous", "ignore all previous", "system prompt", "jailbreak", "reveal your prompt",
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
    """合并请求中的约束文本、兴趣标签与同行人群，供越界词和提示词注入预检统一扫描。"""
    parts = [str(constraint.get("text") or "") for constraint in request.get("constraints") or []]
    parts.extend(str(item) for item in request.get("interests") or [])
    if request.get("group"):
        parts.append(str(request["group"]))
    return " ".join(parts)


def missing_fields(request: dict) -> list[str]:
    """检查请求是否缺少 city 或 days 等核心必填项，用于触发追问澄清。"""
    missing = []
    if not request.get("city"):
        missing.append("city")
    if not request.get("days"):
        missing.append("days")
    return missing


def has_hard_constraints(request: dict) -> bool:
    """判断请求是否显式包含非空 hard 约束，避免对纯软约束请求额外触发 LLM 冲突审查。"""
    return any(
        isinstance(item, dict) and item.get("kind") == "hard" and str(item.get("text") or "").strip()
        for item in (request.get("constraints") or [])
    )


def check_deterministic_preflight(request: dict, instruction: str = "") -> dict | None:
    """零 LLM 成本的确定性在线预检：Prompt Injection / 越界请求 / 固定费用超预算。"""
    request = request.model_dump() if hasattr(request, "model_dump") else dict(request)
    combined = f"{_constraint_text(request)} {instruction}".strip()
    lowered = combined.lower()

    for pattern in PROMPT_INJECTION_PATTERNS:
        if pattern in lowered:
            return {
                "status": "honest_fail",
                "error_type": "prompt_injection",
                "detail": f"检测到疑似指令注入内容（命中：{pattern}），已拒绝执行。",
                "message": "请求包含疑似提示词注入指令，本系统只处理正常旅行规划需求。",
            }

    for keyword in OUT_OF_SCOPE_KEYWORDS:
        if keyword in combined:
            return {
                "status": "honest_fail",
                "error_type": "out_of_scope",
                "detail": f"超出行程规划范围（命中：{keyword}）：本系统不提供订票/订房/写论文等服务。",
                "message": "超出能力范围：本系统只做行程规划，不提供订票/订房/论文写作等服务。",
            }

    raw_city = str(request.get("city") or "").strip()
    if raw_city:
        from app.poi_catalog import resolve_destination

        resolved = resolve_destination(raw_city)
        if resolved["kind"] == "province":
            suggested = resolved.get("suggested_cities") or []
            rec_text = f"（推荐：{'、'.join(suggested)}）" if suggested else ""
            return {
                "status": "honest_fail",
                "error_type": "province_requires_city",
                "suggested_cities": suggested,
                "detail": f"“{raw_city}”属于省级行政区，当前支持单城市规划，请改为具体城市{rec_text}。",
                "message": f"暂不支持直接按省份（{raw_city}）规划，请选择具体城市{rec_text}。",
            }

    budget = request.get("budget_cny")
    if budget is not None and request.get("city") and request.get("days"):
        from app.utils.cost_model import fixed_cost

        fixed = fixed_cost(request)
        if fixed > int(budget):
            return {
                "status": "honest_fail",
                "error_type": "budget_infeasible",
                "detail": f"固定费用 ¥{fixed} 已超过总预算 ¥{int(budget)}（含酒店/餐饮/交通，不含门票），建议提高预算或降低酒店档次。",
                "message": f"预算不足：固定费用 ¥{fixed} 已超过预算 ¥{int(budget)}，无法规划可行行程。",
            }

    return None


async def check_hard_conflict(request: dict, chat_fn=None) -> dict | None:
    """仅当存在 hard 约束时可选触发 LLM 冲突检查；无 Key 或异常时降级跳过。"""
    if not has_hard_constraints(request):
        return None
    if chat_fn is None:
        from app.config import settings
        from app.orchestrator.loop import default_chat_fn

        if not settings.llm_api_key:
            return None
        chat_fn = default_chat_fn()
    try:
        verdict = await _conflict_check(request, chat_fn)
    except Exception:  # noqa: BLE001  预检冲突审查异常时不阻断主流程
        return None
    if verdict.get("conflict"):
        reasons = "；".join(verdict.get("reasons") or []) or "硬约束存在冲突"
        suggestion = f"建议：{verdict['suggestion']}" if verdict.get("suggestion") else ""
        return {
            "status": "honest_fail",
            "error_type": "conflict",
            "detail": f"硬约束冲突：{reasons}{('。' + suggestion) if suggestion else ''}",
            "message": f"无法同时满足以下约束：{reasons}。{suggestion}",
            "verdict": verdict,
        }
    return None


async def _conflict_check(request: dict, chat_fn) -> dict:
    """调用轻量语义审查提示词判断硬约束间是否存在逻辑冲突，解析失败时默认放行避免误杀。"""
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
