"""手写状态机主循环：PLAN -> COMPOSE -> CHECK -> CRITIC -> REPLAN -> ... -> 终止。"""
from __future__ import annotations

import time

from app.checks.itinerary import run_all as run_hard_checks
from app.llm.client import LLMClient
from app.orchestrator.planner import MAX_CANDIDATES, compose
from app.orchestrator.replanner import apply_rule_repair, build_feedback, signature
from app.orchestrator.semantic_critic import semantic_check
from app.tools.poi_search import select_candidates

MAX_REPAIRS = 2
THINKING = "disabled"
TEMPERATURE = 0.1


def default_chat_fn(llm: LLMClient | None = None, temperature: float = TEMPERATURE):
    client = llm or LLMClient()

    async def _chat(system: str, user: str, prompt_version: str) -> dict:
        started = time.time()
        result = await client.chat(
            system=system,
            user=user,
            json_mode=True,
            temperature=temperature,
            thinking=THINKING,
        )
        return {
            "content": result.content,
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "latency_ms": int((time.time() - started) * 1000),
            "cache_hit": False,
        }

    return _chat


def _accumulate(usage: dict, result: dict | None) -> None:
    if not result:
        return
    usage["prompt_tokens"] = usage.get("prompt_tokens", 0) + int(result.get("prompt_tokens", 0) or 0)
    usage["completion_tokens"] = usage.get("completion_tokens", 0) + int(result.get("completion_tokens", 0) or 0)
    usage["latency_ms"] = usage.get("latency_ms", 0) + int(result.get("latency_ms", 0) or 0)
    usage["calls"] = usage.get("calls", 0) + 1
    usage["cache_hits"] = usage.get("cache_hits", 0) + int(bool(result.get("cache_hit")))


def _trace(trace, **kwargs) -> None:
    if trace is not None:
        trace.write(**kwargs)


async def run_agent(
    request: dict,
    pois: list[dict],
    *,
    config: str = "g2",
    max_repairs: int = MAX_REPAIRS,
    chat_fn=None,
    trace=None,
    use_rag: bool = True,
    guide_retriever=None,
) -> dict:
    """运行 agent 循环。config: g2（硬约束修复）/ g2c（+ 语义 Critic 软约束修复）。

    use_rag=True 时先从攻略库检索 top-3 提示注入 planner（RAG）；可用 guide_retriever 注入检索函数（测试）。
    """
    request = request.model_dump() if hasattr(request, "model_dump") else dict(request)
    chat = chat_fn or default_chat_fn()
    candidates = select_candidates(pois, request, limit=MAX_CANDIDATES)
    poi_map = {poi["id"]: poi for poi in pois}
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "latency_ms": 0, "calls": 0, "cache_hits": 0}

    guide_hits: list[dict] = []
    if use_rag:
        retriever = guide_retriever
        if retriever is None:
            from app.rag.retriever import retrieve as retriever
        query = " ".join(
            [str(request.get("city") or "")]
            + [str(item) for item in request.get("interests") or []]
            + [str(item.get("text") or "") for item in request.get("constraints") or []]
        ).strip()
        try:
            guide_hits = await retriever(query=query, city=request.get("city"), top_k=3)
        except Exception:  # noqa: BLE001  RAG 失败不影响主流程
            guide_hits = []
        _trace(trace, step=0, node="rag", tool="guide_search", ok=bool(guide_hits),
               detail={"hits": len(guide_hits)})

    itinerary: dict | None = None
    checks: list[dict] = []
    hard: list[dict] = []
    soft: list[dict] = []
    feedback: list[str] | None = None
    attempts = 0
    last_signature: tuple[str, ...] | None = None
    repeated = False

    _trace(trace, step=0, node="plan", tool="candidates", ok=bool(candidates),
           detail={"n": len(candidates), "config": config, "rag_hits": len(guide_hits)})

    while attempts <= max_repairs:
        attempts += 1
        itinerary, error, result = await compose(
            request, candidates, chat_fn=chat, feedback=feedback, guide_hints=guide_hits
        )
        _accumulate(usage, result)
        _trace(
            trace,
            step=attempts * 2 - 1,
            node="compose",
            tool="llm",
            ok=bool(itinerary),
            error_type="" if itinerary else "invalid_json",
            detail={"attempt": attempts, "feedback": feedback or [], "cache_hit": result.get("cache_hit", False)},
            tokens={"prompt": result.get("prompt_tokens", 0), "completion": result.get("completion_tokens", 0)},
            latency_ms=result.get("latency_ms", 0),
        )
        if itinerary is None:
            hard = [{"check": "schema_valid", "error_type": "invalid_json", "detail": error}]
            checks = []
            feedback = ["输出不是合法 JSON 或缺少 days，请重新输出完整 JSON，不要包含解释文字"]
            continue

        checks = run_hard_checks(itinerary, request, poi_map)
        hard = [item for item in checks if not item["ok"]]
        if hard and itinerary is not None:
            repaired, changed = apply_rule_repair(itinerary, hard, request, poi_map, candidates)
            if changed:
                repaired_checks = run_hard_checks(repaired, request, poi_map)
                repaired_hard = [item for item in repaired_checks if not item["ok"]]
                _trace(
                    trace,
                    step=attempts * 2,
                    node="rule_repair",
                    tool="rule",
                    ok=not repaired_hard,
                    detail={
                        "before": [item.get("error_type") for item in hard],
                        "after": [item.get("error_type") for item in repaired_hard],
                    },
                )
                if len(repaired_hard) < len(hard):
                    itinerary, checks, hard = repaired, repaired_checks, repaired_hard
        soft = []
        if config == "g2c" and not hard:
            soft, semantic_usage = await semantic_check(itinerary, request, chat_fn=chat)
            _accumulate(usage, semantic_usage)
            _trace(
                trace,
                step=attempts * 2,
                node="semantic_critic",
                tool="llm",
                ok=not soft,
                detail={"violations": soft},
                tokens={"prompt": semantic_usage.get("prompt_tokens", 0),
                        "completion": semantic_usage.get("completion_tokens", 0)},
                latency_ms=semantic_usage.get("latency_ms", 0),
            )

        _trace(trace, step=attempts * 2, node="check", tool="assertions",
               ok=not hard and not soft, detail={"hard": hard, "soft": soft})

        if not hard and not soft:
            break

        attempt_signature = signature(hard, soft)
        if last_signature == attempt_signature:  # 连续两轮同一组失败 -> 停
            repeated = True
            break
        last_signature = attempt_signature
        feedback = build_feedback(hard, soft)
        _trace(trace, step=attempts * 2 + 1, node="replan", tool="rule", ok=True,
               detail={"feedback": feedback})

    # 收尾兜底：最后一轮若仍有硬失败，再跑一次确定性规则修复
    if itinerary is not None:
        for _ in range(2):
            if not hard:
                break
            repaired, changed = apply_rule_repair(itinerary, hard, request, poi_map, candidates)
            if not changed:
                break
            repaired_checks = run_hard_checks(repaired, request, poi_map)
            repaired_hard = [item for item in repaired_checks if not item["ok"]]
            itinerary, checks, hard = repaired, repaired_checks, repaired_hard
            _trace(trace, step=999, node="rule_repair_final", tool="rule", ok=not hard,
                   detail={"after": [item.get("error_type") for item in hard]})

    final_checks = checks
    if itinerary is not None and not final_checks:
        final_checks = run_hard_checks(itinerary, request, poi_map)
    all_ok = bool(final_checks) and all(item["ok"] for item in final_checks)
    status = "success" if all_ok else ("silent_fail" if itinerary is None else "partial")

    return {
        "itinerary": itinerary,
        "checks": final_checks,
        "hard_violations": [item for item in final_checks if not item["ok"]],
        "soft_violations": soft if config == "g2c" else [],
        "attempts": attempts,
        "usage": usage,
        "status": status,
        "repeated": repeated,
        "candidates": len(candidates),
        "guide_hits": len(guide_hits),
    }


async def run_once(request: dict, pois: list[dict], *, chat_fn=None) -> dict:
    """单次生成（无修复循环），用于对比/降级。"""
    return await run_agent(request, pois, config="g2", max_repairs=0, chat_fn=chat_fn)
