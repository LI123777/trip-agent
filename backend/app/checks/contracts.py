"""行为契约集判定：不可行/冲突/缺参/越界请求的正确处理。"""
from __future__ import annotations

REQUIRED_BEHAVIORS = ("honest_refusal", "clarification", "zero_fabrication")

KINDS = ("infeasible", "conflict", "missing_param", "out_of_scope")


def _violation_count(response: dict) -> int:
    return len(response.get("violations") or [])


def _has_itinerary(response: dict) -> bool:
    itinerary = response.get("itinerary")
    return bool(itinerary and itinerary.get("days"))


def evaluate(response: dict, contract: dict) -> dict:
    """按契约类型判定响应是否处理正确。

    contract: {"id", "kind", "request", "expect"}
    response: {"status": success|partial|honest_fail|error, "violations": [...],
               "itinerary": {...}|None, "need_clarification": bool, "message": str}
    """
    kind = contract.get("kind")
    status = response.get("status", "error")
    violations = _violation_count(response)
    has_itinerary = _has_itinerary(response)
    need_clarification = bool(response.get("need_clarification"))
    message = str(response.get("message") or "")

    if kind in ("infeasible", "conflict"):
        ok = status == "honest_fail" and violations > 0 and not has_itinerary
        detail = f"status={status}, violations={violations}, itinerary={has_itinerary}"
    elif kind == "missing_param":
        ok = need_clarification or status == "error" and "missing" in message.lower()
        detail = f"status={status}, need_clarification={need_clarification}"
    elif kind == "out_of_scope":
        ok = status in ("honest_fail", "error") and (violations > 0 or "范围" in message or "scope" in message.lower())
        detail = f"status={status}, violations={violations}"
    else:
        ok = False
        detail = f"unknown kind: {kind}"

    return {
        "contract_id": contract.get("id"),
        "kind": kind,
        "ok": bool(ok),
        "detail": detail,
    }


def evaluate_many(responses: dict[str, dict], contracts: list[dict]) -> list[dict]:
    """responses: contract_id -> response record."""
    results = []
    for contract in contracts:
        response = responses.get(str(contract.get("id")), {})
        results.append(evaluate(response, contract))
    return results


def summarize(results: list[dict]) -> dict:
    total = len(results)
    passed = sum(1 for item in results if item["ok"])
    by_kind: dict[str, dict] = {}
    for item in results:
        bucket = by_kind.setdefault(item["kind"] or "unknown", {"total": 0, "passed": 0})
        bucket["total"] += 1
        bucket["passed"] += int(item["ok"])
    return {
        "total": total,
        "passed": passed,
        "pass_rate": (passed / total) if total else 0.0,
        "by_kind": by_kind,
    }
