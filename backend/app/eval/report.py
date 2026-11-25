# -*- coding: utf-8 -*-
"""评测报表：主表、分断言、dev/test 拆分、成本与延迟。"""
from __future__ import annotations

from pathlib import Path

from app.eval.stats import wilson_ci

CHECK_NAMES = (
    "schema_valid",
    "city_consistency",
    "poi_exists",
    "day_count_ok",
    "no_duplicate",
    "budget_ok",
    "interest_match",
    "time_feasible",
)
STATUSES = ("success", "partial", "silent_fail", "error")


def _percentile(values: list[int], ratio: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * ratio))))
    return ordered[index]


def _subset_metrics(rows: list[dict]) -> dict:
    n = len(rows)
    counts = {status: sum(1 for row in rows if row["status"] == status) for status in STATUSES}
    success = counts["success"]
    low, high = wilson_ci(success, n) if n else (0.0, 0.0)
    latencies = [row["latency_ms"] for row in rows]
    costs = [row.get("cost_cny", 0.0) for row in rows]
    soft_applicable = sum((row.get("soft_eval") or {}).get("applicable", 0) for row in rows)
    soft_satisfied = sum((row.get("soft_eval") or {}).get("satisfied", 0) for row in rows)
    llm_calls = [int(row.get("llm_calls", 0) or 0) for row in rows]
    tool_calls = [int(row.get("tool_calls", 0) or 0) for row in rows]
    tool_ok_rates = [float(row["tool_ok_rate"]) for row in rows if row.get("tool_calls", 0) > 0]
    solver_calls = [int(row.get("solver_calls", 0) or 0) for row in rows]
    return {
        "n": n,
        "success": success,
        "success_rate": (success / n) if n else 0.0,
        "wilson_ci": [low, high],
        "soft_applicable": soft_applicable,
        "soft_satisfied": soft_satisfied,
        "soft_rate": round(soft_satisfied / soft_applicable, 4) if soft_applicable else None,
        "partial": counts["partial"],
        "silent_fail": counts["silent_fail"],
        "error": counts["error"],
        "parse_fail": sum(1 for row in rows if not row.get("parse_ok", True)),
        "cache_hit_rate": (sum(1 for row in rows if row.get("cache_hit")) / n) if n else 0.0,
        "avg_cost_cny": (sum(costs) / n) if n else 0.0,
        "total_cost_cny": sum(costs),
        "p50_latency_ms": _percentile(latencies, 0.5),
        "p95_latency_ms": _percentile(latencies, 0.95),
        "avg_prompt_tokens": (sum(row.get("prompt_tokens", 0) for row in rows) / n) if n else 0.0,
        "avg_completion_tokens": (sum(row.get("completion_tokens", 0) for row in rows) / n) if n else 0.0,
        "avg_llm_calls": round(sum(llm_calls) / n, 2) if n else 0.0,
        "avg_tool_calls": round(sum(tool_calls) / n, 2) if n else 0.0,
        "tool_ok_rate": round(sum(tool_ok_rates) / len(tool_ok_rates), 4) if tool_ok_rates else None,
        "avg_solver_calls": round(sum(solver_calls) / n, 2) if n else 0.0,
    }


def _check_metrics(rows: list[dict]) -> dict[str, dict]:
    metrics: dict[str, dict] = {}
    for name in CHECK_NAMES:
        applicable = [row for row in rows if any(item["check"] == name for item in row.get("checks", []))]
        passed = sum(
            1
            for row in applicable
            for item in row.get("checks", [])
            if item["check"] == name and item["ok"]
        )
        metrics[name] = {
            "n": len(applicable),
            "passed": passed,
            "pass_rate": (passed / len(applicable)) if applicable else 0.0,
        }
    return metrics


def summarize(rows: list[dict]) -> dict:
    configs: dict[str, dict] = {}
    for config in sorted({row["config"] for row in rows}):
        subset = [row for row in rows if row["config"] == config]
        dev = [row for row in subset if row.get("split") == "dev"]
        test = [row for row in subset if row.get("split") == "test"]
        configs[config] = {
            **_subset_metrics(subset),
            "dev": _subset_metrics(dev),
            "test": _subset_metrics(test),
            "checks": _check_metrics(subset),
        }
    return {"n_rows": len(rows), "configs": configs}


def write_summary(summary: dict, out_path: str | Path, meta: dict | None = None) -> Path:
    meta = meta or {}
    configs = summary["configs"]
    lines = [
        f"# 基线摘要（{' / '.join(sorted(configs))}）",
        "",
        f"- 模型: {meta.get('model', '')}｜thinking: {meta.get('thinking', '')}｜预算口径: {meta.get('budget_scope', 'full_cost')}",
        "- 指标说明: strict success = 8 类硬断言全过；soft_rate = 软约束半结构化满足率；partial = 部分通过；silent_fail = 非法 JSON",
        "",
        "## 主表",
        "",
        "| 配置 | n | success | 硬成功率 | Wilson 95% CI | 软约束满足率 | 平均 LLM 步数 | 平均工具调用 | 平均成本(¥) | p50(ms) | p95(ms) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for config, data in configs.items():
        soft_str = f"{data['soft_satisfied']}/{data['soft_applicable']} ({data['soft_rate']:.2f})" if data.get("soft_rate") is not None else "—"
        lines.append(
            f"| {config} | {data['n']} | {data['success']} | {data['success_rate']:.3f} | "
            f"[{data['wilson_ci'][0]:.3f}, {data['wilson_ci'][1]:.3f}] | {soft_str} | "
            f"{data['avg_llm_calls']:.2f} | {data['avg_tool_calls']:.2f} | {data['avg_cost_cny']:.4f} | "
            f"{data['p50_latency_ms']} | {data['p95_latency_ms']} |"
        )

    lines += ["", "## dev / test 拆分", "", "| 配置 | split | n | success | 成功率 | Wilson 95% CI |", "|---|---|---|---|---|---|"]
    for config, data in configs.items():
        for split in ("dev", "test"):
            part = data[split]
            lines.append(
                f"| {config} | {split} | {part['n']} | {part['success']} | {part['success_rate']:.3f} | "
                f"[{part['wilson_ci'][0]:.3f}, {part['wilson_ci'][1]:.3f}] |"
            )

    lines += ["", "## 分断言通过率", ""]
    header = "| 断言 | " + " | ".join(configs.keys()) + " |"
    separator = "|---" * (len(configs) + 1) + "|"
    lines += [header, separator]
    for name in CHECK_NAMES:
        cells = []
        for config, data in configs.items():
            check = data["checks"].get(name, {})
            cells.append(f"{check.get('passed', 0)}/{check.get('n', 0)} ({check.get('pass_rate', 0):.2f})")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")

    lines += [
        "",
        "## 成本与缓存",
        "",
        "| 配置 | 总成本(¥) | 平均成本(¥) | 缓存命中率 | 平均输入 tokens | 平均输出 tokens |",
        "|---|---|---|---|---|---|",
    ]
    for config, data in configs.items():
        lines.append(
            f"| {config} | {data['total_cost_cny']:.4f} | {data['avg_cost_cny']:.4f} | "
            f"{data['cache_hit_rate']:.2f} | {data['avg_prompt_tokens']:.0f} | {data['avg_completion_tokens']:.0f} |"
        )

    lines += [
        "",
        "> 成本按每个模型的价格估算：GLM-4-Flash 免费（0），DeepSeek Flash 空闲时段 1/4 元每百万 tokens（高峰约 2 倍）；",
        "> 当前默认模型见 `.env` 的 `LLM_MODEL`。原始记录见 `backend/results/baseline.jsonl` 与 `manifest_baseline.json`。",
        "",
    ]

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
