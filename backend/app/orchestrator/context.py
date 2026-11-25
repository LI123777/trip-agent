"""Context Engineering 与行程 Diff 工具：紧凑上下文视图、多轮摘要、历史 observation 折叠、结构化 Diff。"""
from __future__ import annotations

import json
import re
from typing import Any

MAX_CONTEXT_CHARS = 16000
COMPRESS_THRESHOLD_CHARS = 350


def compact_itinerary_for_context(itinerary: dict | None, scope: str = "") -> dict:
    """剥离图片/地址/嵌套费用等非决策字段，输出供 LLM 修订用的紧凑行程结构。"""
    if not isinstance(itinerary, dict):
        return {}
    days_out: list[dict] = []
    for index, day in enumerate(itinerary.get("days") or [], start=1):
        if not isinstance(day, dict):
            continue
        day_no = int(day.get("day") or index)
        spots_out = []
        for spot in day.get("spots") or []:
            if not isinstance(spot, dict):
                continue
            spots_out.append(
                {
                    "poi_id": spot.get("poi_id"),
                    "name": spot.get("name"),
                    "category": spot.get("category") or "",
                    "start": spot.get("start") or "",
                    "end": spot.get("end") or "",
                    "ticket_cny": spot.get("ticket_cny", 0),
                }
            )
        days_out.append({"day": day_no, "spots": spots_out})
    result: dict[str, Any] = {"city": itinerary.get("city"), "days": days_out}
    if scope and scope != "全部行程":
        result["target_scope"] = scope
    return result


def parse_scope_days(scope: str, total_days: int) -> set[int]:
    """把前端 scope（如 '第1天' / '第2天'）解析为目标天号集合；全部行程返回空集表示全改。"""
    text = str(scope or "").strip()
    if not text or text == "全部行程":
        return set()
    matched = {int(num) for num in re.findall(r"第\s*(\d+)\s*天", text) if 1 <= int(num) <= total_days}
    return matched


def locked_days_from_scope(current_itinerary: dict | None, scope: str, total_days: int) -> dict[int, list[dict]]:
    """根据 scope 返回应锁定的非目标天（用于局部修订传给 CP-SAT 求解器）。"""
    target_days = parse_scope_days(scope, total_days)
    if not target_days or not isinstance(current_itinerary, dict):
        return {}
    locked: dict[int, list[dict]] = {}
    for index, day in enumerate(current_itinerary.get("days") or [], start=1):
        if not isinstance(day, dict):
            continue
        day_no = int(day.get("day") or index)
        if day_no not in target_days and 1 <= day_no <= total_days:
            locked[day_no] = [
                {
                    "poi_id": spot.get("poi_id"),
                    "name": spot.get("name"),
                    "start": spot.get("start") or "",
                    "end": spot.get("end") or "",
                }
                for spot in (day.get("spots") or [])
                if isinstance(spot, dict) and spot.get("poi_id")
            ]
    return locked


def _total_cost(itinerary: dict | None) -> float:
    if not isinstance(itinerary, dict):
        return 0.0
    if itinerary.get("total_cost_cny") is not None:
        return float(itinerary.get("total_cost_cny") or 0.0)
    breakdown = itinerary.get("budget_breakdown") or {}
    return float(breakdown.get("total") or 0.0)


def compute_itinerary_diff(before: dict | None, after: dict | None) -> dict:
    """计算两版行程的结构化 Diff（按天新增/移除/时间调整 + 费用差额 + 中文摘要）。"""
    before_days = {
        int(day.get("day") or idx): day.get("spots") or []
        for idx, day in enumerate((before or {}).get("days") or [], start=1)
        if isinstance(day, dict)
    }
    after_days = {
        int(day.get("day") or idx): day.get("spots") or []
        for idx, day in enumerate((after or {}).get("days") or [], start=1)
        if isinstance(day, dict)
    }
    all_day_nos = sorted(set(before_days) | set(after_days))

    day_diffs: list[dict] = []
    added_count = 0
    removed_count = 0
    time_changed_count = 0
    summary_parts: list[str] = []

    for day_no in all_day_nos:
        old_spots = [spot for spot in before_days.get(day_no, []) if isinstance(spot, dict) and spot.get("poi_id")]
        new_spots = [spot for spot in after_days.get(day_no, []) if isinstance(spot, dict) and spot.get("poi_id")]
        old_map = {str(spot["poi_id"]): spot for spot in old_spots}
        new_map = {str(spot["poi_id"]): spot for spot in new_spots}

        added = [
            {"poi_id": str(spot["poi_id"]), "name": spot.get("name") or "", "start": spot.get("start") or "", "end": spot.get("end") or ""}
            for spot in new_spots
            if str(spot["poi_id"]) not in old_map
        ]
        removed = [
            {"poi_id": str(spot["poi_id"]), "name": spot.get("name") or "", "start": spot.get("start") or "", "end": spot.get("end") or ""}
            for spot in old_spots
            if str(spot["poi_id"]) not in new_map
        ]
        time_changed = []
        for spot in new_spots:
            pid = str(spot["poi_id"])
            if pid in old_map:
                old = old_map[pid]
                if (old.get("start") or "") != (spot.get("start") or "") or (old.get("end") or "") != (spot.get("end") or ""):
                    time_changed.append(
                        {
                            "poi_id": pid,
                            "name": spot.get("name") or old.get("name") or "",
                            "before_start": old.get("start") or "",
                            "before_end": old.get("end") or "",
                            "after_start": spot.get("start") or "",
                            "after_end": spot.get("end") or "",
                        }
                    )

        added_count += len(added)
        removed_count += len(removed)
        time_changed_count += len(time_changed)
        if added or removed or time_changed:
            day_diffs.append(
                {
                    "day": day_no,
                    "added": added,
                    "removed": removed,
                    "time_changed": time_changed,
                }
            )
            pieces = []
            if added:
                pieces.append("新增 " + "、".join(item["name"] for item in added[:3]))
            if removed:
                pieces.append("移除 " + "、".join(item["name"] for item in removed[:3]))
            if time_changed:
                first = time_changed[0]
                pieces.append(f"时间调整（如 {first['name']} {first['before_start']}→{first['after_start']}）")
            summary_parts.append(f"第{day_no}天" + "，".join(pieces))

    cost_before = round(_total_cost(before), 2)
    cost_after = round(_total_cost(after), 2)
    cost_delta = round(cost_after - cost_before, 2)
    if cost_delta != 0:
        sign = "+" if cost_delta > 0 else "-"
        summary_parts.append(f"总费用 {sign}¥{abs(cost_delta):.0f}")

    summary = "；".join(summary_parts) if summary_parts else "行程点位与时间无明显变化"
    return {
        "changed": bool(day_diffs or cost_delta != 0),
        "added_count": added_count,
        "removed_count": removed_count,
        "time_changed_count": time_changed_count,
        "cost_before_cny": cost_before,
        "cost_after_cny": cost_after,
        "cost_delta_cny": cost_delta,
        "days": day_diffs,
        "summary": summary,
    }


def format_revision_history(revisions: list[dict], limit: int = 3) -> str:
    """把同会话最近几轮修订整理为紧凑文本，避免 Agent 改回用户之前明确删除的点位。"""
    notes = [item for item in revisions if item.get("revision_note")]
    if not notes:
        return ""
    lines = []
    for item in notes[-limit:]:
        version = item.get("version") or item.get("id")
        note = str(item.get("revision_note") or "").strip()
        diff_summary = str((item.get("diff") or {}).get("summary") or item.get("diff_summary") or "").strip()
        lines.append(f"- v{version} 要求「{note}」→ {diff_summary or '已完成修订'}")
    return "\n".join(lines)


def summarize_tool_observation(tool_name: str, raw_content: str) -> str:
    """把早期轮次较长的 tool observation 折叠为紧凑摘要，保留关键 ID 与结论。"""
    try:
        payload = json.loads(raw_content)
    except (TypeError, ValueError):
        return raw_content[:260] + ("...(compressed)" if len(raw_content) > 260 else "")

    if not isinstance(payload, dict):
        return raw_content[:260]

    if tool_name == "search_pois":
        pois = payload.get("pois") or []
        compact = [
            {"poi_id": item.get("poi_id"), "name": item.get("name"), "category": item.get("category")}
            for item in pois[:4]
        ]
        return json.dumps(
            {"compressed": True, "ok": payload.get("ok"), "count": payload.get("count"), "sample_pois": compact},
            ensure_ascii=False,
        )
    if tool_name == "search_guides":
        guides = payload.get("guides") or []
        titles = [item.get("title") or str(item.get("text") or "")[:36] for item in guides[:3]]
        return json.dumps(
            {"compressed": True, "ok": payload.get("ok"), "count": payload.get("count"), "titles": titles},
            ensure_ascii=False,
        )
    if tool_name == "optimize_schedule":
        return json.dumps(
            {
                "compressed": True,
                "ok": payload.get("ok"),
                "solve_ms": payload.get("solve_ms"),
                "checks_passed": payload.get("checks_passed"),
                "diagnosis": payload.get("diagnosis"),
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {"compressed": True, "ok": payload.get("ok"), "keys": list(payload.keys())[:6]},
        ensure_ascii=False,
    )


def _messages_char_size(messages: list[dict]) -> int:
    total = 0
    for msg in messages:
        total += len(str(msg.get("content") or ""))
        if msg.get("tool_calls"):
            total += len(json.dumps(msg["tool_calls"], ensure_ascii=False))
    return total


def trim_agent_messages(
    messages: list[dict],
    *,
    max_chars: int = MAX_CONTEXT_CHARS,
    keep_recent_turns: int = 2,
) -> tuple[list[dict], dict]:
    """上下文窗口预算管控：保留 system/首轮 user/最近 N 轮完整交互，折叠更早的大型 tool observation。"""
    chars_before = _messages_char_size(messages)
    if chars_before <= max_chars:
        return messages, {"trimmed": False, "compressed_count": 0, "chars_before": chars_before, "chars_after": chars_before}

    assistant_indices = [idx for idx, msg in enumerate(messages) if idx >= 2 and msg.get("role") == "assistant"]
    protected_from = assistant_indices[-keep_recent_turns] if len(assistant_indices) >= keep_recent_turns else 2

    trimmed: list[dict] = []
    compressed_count = 0
    for idx, msg in enumerate(messages):
        if idx < protected_from and msg.get("role") == "tool" and len(str(msg.get("content") or "")) > COMPRESS_THRESHOLD_CHARS:
            new_msg = dict(msg)
            new_msg["content"] = summarize_tool_observation(str(msg.get("name") or ""), str(msg.get("content") or ""))
            trimmed.append(new_msg)
            compressed_count += 1
        else:
            trimmed.append(msg)

    chars_after = _messages_char_size(trimmed)
    return trimmed, {
        "trimmed": compressed_count > 0,
        "compressed_count": compressed_count,
        "chars_before": chars_before,
        "chars_after": chars_after,
    }
