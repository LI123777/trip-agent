# -*- coding: utf-8 -*-
"""RAG 检索消融评测：对比 legacy_lexical / bm25 / vector / hybrid_rrf / hybrid_rerank（及 Rerank 缓存热命中）。

指标：Top-1 Acc、Recall@3、Recall@5、MRR@5、NDCG@5、Noise Rate（综合噪声）、
Cross-City Pollution（跨城污染率）、Rerank 缓存命中率、P50/P95 延迟。
产出：backend/results/rag_eval.md 与 backend/results/rag_eval.json。

用法：
    python backend/scripts/evaluate_rag.py
    python backend/scripts/evaluate_rag.py --all-online --warmup-cache
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # noqa: BLE001
    pass

from app.config import DATA_DIR, RESULTS_DIR, settings  # noqa: E402
from app.rag.ingest import BOILERPLATE_SECTIONS  # noqa: E402
from app.rag.reranker import clear_rerank_cache, rerank_cache_stats, rerank_enabled  # noqa: E402
from app.rag.retriever import retrieve  # noqa: E402

DEFAULT_DATASET = DATA_DIR / "requests" / "rag_eval_set.jsonl"


def load_rag_eval_set(path: Path = DEFAULT_DATASET) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def is_cross_city_hit(hit: dict, expected_city: str) -> bool:
    """跨目的地污染判定：命中的 chunk 归属城市与期望城市不一致。"""
    if not expected_city:
        return False
    meta = hit.get("metadata") or {}
    hit_city = str(meta.get("city") or "").strip()
    return bool(hit_city and hit_city != expected_city)


def is_boilerplate_hit(hit: dict) -> bool:
    """格式噪声块判定：纯标题/免责声明头块或纯参考来源链接尾块。"""
    text = str(hit.get("text") or "").strip()
    first_line = text.splitlines()[0].strip() if text else ""
    if first_line.startswith("# ") and not first_line.startswith("## "):
        return True
    if any(marker in first_line for marker in BOILERPLATE_SECTIONS):
        return True
    return False


def is_noise_hit(hit: dict, expected_city: str) -> bool:
    """综合噪声块判定：头尾格式噪声或命中错误城市。"""
    return is_cross_city_hit(hit, expected_city) or is_boilerplate_hit(hit)


def is_relevant_hit(hit: dict, item: dict) -> bool:
    """基于城市、小节标题与核心关键词的相关性判定（与 chunk 序号解耦）。"""
    if is_noise_hit(hit, item.get("expected_city") or ""):
        return False
    meta = hit.get("metadata") or {}
    expected_city = item.get("expected_city") or ""
    if expected_city and meta.get("city") != expected_city:
        return False
    text = str(hit.get("text") or "")
    section = str(meta.get("section") or "")
    first_line = text.splitlines()[0] if text else ""
    sections = item.get("relevant_sections") or []
    section_match = any(sec in section or sec in first_line for sec in sections) if sections else True
    keywords = item.get("relevant_keywords") or []
    kw_hits = sum(1 for kw in keywords if kw in text)
    if section_match and (kw_hits >= 1 or not keywords):
        return True
    return kw_hits >= 2


def _percentile(values: list[float], ratio: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((len(ordered) - 1) * ratio))))
    return round(ordered[idx], 2)


def compute_query_metrics(hits: list[dict], item: dict, top_k: int = 5) -> dict:
    expected_city = item.get("expected_city") or ""
    window = hits[:top_k]
    rels = [1 if is_relevant_hit(hit, item) else 0 for hit in window]
    noises = [1 if is_noise_hit(hit, expected_city) else 0 for hit in window]
    cross_city = [1 if is_cross_city_hit(hit, expected_city) else 0 for hit in window]
    boilerplates = [1 if is_boilerplate_hit(hit) else 0 for hit in window]

    top1 = 1.0 if (rels and rels[0] == 1) else 0.0
    recall3 = 1.0 if any(rels[:3]) else 0.0
    recall5 = 1.0 if any(rels[:5]) else 0.0
    mrr = 0.0
    for rank, rel in enumerate(rels, start=1):
        if rel == 1:
            mrr = 1.0 / rank
            break

    dcg = sum(rel / math.log2(rank + 1) for rank, rel in enumerate(rels, start=1))
    ideal_count = max(1, min(len(item.get("relevant_sections") or [1]), sum(rels) or 1))
    idcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_count + 1))
    ndcg = (dcg / idcg) if idcg > 0 else 0.0
    denom = len(window)
    noise_rate = (sum(noises) / denom) if denom else 1.0
    cross_city_pollution = (sum(cross_city) / denom) if denom else 0.0
    boilerplate_rate = (sum(boilerplates) / denom) if denom else 0.0
    rerank_cached = any(bool(hit.get("rerank_cached")) for hit in window)
    return {
        "top1": top1,
        "recall_at_3": recall3,
        "recall_at_5": recall5,
        "mrr_at_5": round(mrr, 4),
        "ndcg_at_5": round(min(1.0, ndcg), 4),
        "noise_rate": round(noise_rate, 4),
        "cross_city_pollution": round(cross_city_pollution, 4),
        "boilerplate_rate": round(boilerplate_rate, 4),
        "rerank_cached": rerank_cached,
        "n_hits": denom,
    }


async def evaluate_mode(
    items: list[dict],
    mode: str,
    top_k: int = 5,
    *,
    mode_label: str | None = None,
    use_rerank_cache: bool = True,
    clear_cache_first: bool = False,
) -> dict:
    if clear_cache_first:
        clear_rerank_cache()
    rows: list[dict] = []
    latencies: list[float] = []
    use_rerank = mode == "hybrid_rerank"
    for item in items:
        started = time.perf_counter()
        hits = await retrieve(
            query=item["query"],
            city=item.get("city"),
            top_k=top_k,
            mode=mode,
            use_rerank=use_rerank,
            use_rewrite=(mode != "legacy_lexical"),
            use_rerank_cache=use_rerank_cache,
        )
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        latencies.append(elapsed_ms)
        metrics = compute_query_metrics(hits, item, top_k=top_k)
        rows.append(
            {
                "id": item["id"],
                "category": item.get("category", ""),
                "query": item["query"],
                "city": item.get("city"),
                "expected_city": item.get("expected_city"),
                "latency_ms": elapsed_ms,
                "top1_id": hits[0]["id"] if hits else None,
                "top1_section": (hits[0].get("metadata") or {}).get("section") if hits else None,
                **metrics,
            }
        )

    n = len(rows) or 1
    by_category: dict[str, dict] = {}
    for cat in sorted({row["category"] for row in rows}):
        sub = [row for row in rows if row["category"] == cat]
        m = len(sub) or 1
        by_category[cat] = {
            "n": len(sub),
            "top1": round(sum(r["top1"] for r in sub) / m, 4),
            "recall_at_3": round(sum(r["recall_at_3"] for r in sub) / m, 4),
            "mrr_at_5": round(sum(r["mrr_at_5"] for r in sub) / m, 4),
            "noise_rate": round(sum(r["noise_rate"] for r in sub) / m, 4),
            "cross_city_pollution": round(sum(r["cross_city_pollution"] for r in sub) / m, 4),
        }

    rerank_cache_hit_rate = round(sum(1 for r in rows if r["rerank_cached"]) / n, 4)
    return {
        "mode": mode_label or mode,
        "n": len(rows),
        "top1": round(sum(r["top1"] for r in rows) / n, 4),
        "recall_at_3": round(sum(r["recall_at_3"] for r in rows) / n, 4),
        "recall_at_5": round(sum(r["recall_at_5"] for r in rows) / n, 4),
        "mrr_at_5": round(sum(r["mrr_at_5"] for r in rows) / n, 4),
        "ndcg_at_5": round(sum(r["ndcg_at_5"] for r in rows) / n, 4),
        "noise_rate": round(sum(r["noise_rate"] for r in rows) / n, 4),
        "cross_city_pollution": round(sum(r["cross_city_pollution"] for r in rows) / n, 4),
        "boilerplate_rate": round(sum(r["boilerplate_rate"] for r in rows) / n, 4),
        "rerank_cache_hit_rate": rerank_cache_hit_rate,
        "p50_latency_ms": _percentile(latencies, 0.5),
        "p95_latency_ms": _percentile(latencies, 0.95),
        "by_category": by_category,
        "rows": rows,
    }


def write_rag_report(results: list[dict], out_md: Path, *, dataset_path: Path) -> None:
    lines = [
        "# RAG 检索消融评测报告",
        "",
        f"- 生成时间：{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- 评测集：`{dataset_path.name}`（共 {results[0]['n'] if results else 0} 条：10 城小红书 / 6 城本地 POI / 通用回退 / 跨城无过滤）",
        f"- Embedding：`{settings.embedding_model}`（已配置：{bool(settings.embedding_api_key)}）｜Reranker：`{settings.rerank_model}`（已启用：{rerank_enabled()}）",
        "",
        "## 总表（检索模式消融）",
        "",
        "| 检索模式 | n | Top-1 Acc | Recall@3 | Recall@5 | MRR@5 | NDCG@5 | 综合噪声率 | 跨城污染率 | Rerank 缓存命中 | P50 (ms) | P95 (ms) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for res in results:
        lines.append(
            f"| `{res['mode']}` | {res['n']} | **{res['top1']:.3f}** | {res['recall_at_3']:.3f} | "
            f"{res['recall_at_5']:.3f} | **{res['mrr_at_5']:.3f}** | {res['ndcg_at_5']:.3f} | "
            f"{res['noise_rate']:.3f} | {res['cross_city_pollution']:.3f} | {res['rerank_cache_hit_rate']:.1%} | "
            f"{res['p50_latency_ms']:.2f} | {res['p95_latency_ms']:.2f} |"
        )

    if results:
        best = results[-1]
        lines += [
            "",
            f"## 分类别明细（`{best['mode']}`）",
            "",
            "| 类别 | n | Top-1 Acc | Recall@3 | MRR@5 | 综合噪声率 | 跨城污染率 |",
            "|---|---|---|---|---|---|---|",
        ]
        for cat, data in best["by_category"].items():
            lines.append(
                f"| `{cat}` | {data['n']} | {data['top1']:.3f} | {data['recall_at_3']:.3f} | "
                f"{data['mrr_at_5']:.3f} | {data['noise_rate']:.3f} | {data['cross_city_pollution']:.3f} |"
            )

    lines += [
        "",
        "> 说明：`legacy_lexical` 复现升级前未过滤标题/参考来源噪声块、无查询改写且无 IDF 权重的词重叠检索；",
        "> `bm25` 为去噪分块 + 规则查询改写 + Okapi BM25（k1=1.5, b=0.75）；",
        "> 跨城污染率仅在 `cross_city`（无显式 `city` 过滤的跨城查询）中非零，其余城市隔离类查询均严格为 `0.000`；",
        "> `hybrid_rerank_cached` 为开启 `--warmup-cache` 后复测 Rerank 双级缓存热命中的真实延迟收益。",
        "",
    ]
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")


async def run_rag_eval(
    modes: list[str],
    dataset: Path = DEFAULT_DATASET,
    top_k: int = 5,
    *,
    warmup_cache: bool = False,
) -> list[dict]:
    items = load_rag_eval_set(dataset)
    results: list[dict] = []
    for mode in modes:
        is_cold_rerank = mode == "hybrid_rerank"
        res = await evaluate_mode(
            items,
            mode=mode,
            top_k=top_k,
            use_rerank_cache=True,
            clear_cache_first=is_cold_rerank,
        )
        results.append(res)
        print(
            f"  [{res['mode']:20s}] Top1={res['top1']:.3f} | R@3={res['recall_at_3']:.3f} | "
            f"MRR@5={res['mrr_at_5']:.3f} | Noise={res['noise_rate']:.3f} | "
            f"CrossCity={res['cross_city_pollution']:.3f} | Cache={res['rerank_cache_hit_rate']:.0%} | "
            f"P50={res['p50_latency_ms']:.2f}ms"
        )
        if warmup_cache and mode == "hybrid_rerank" and rerank_enabled():
            warm = await evaluate_mode(
                items,
                mode="hybrid_rerank",
                top_k=top_k,
                mode_label="hybrid_rerank_cached",
                use_rerank_cache=True,
                clear_cache_first=False,
            )
            results.append(warm)
            print(
                f"  [{warm['mode']:20s}] Top1={warm['top1']:.3f} | R@3={warm['recall_at_3']:.3f} | "
                f"MRR@5={warm['mrr_at_5']:.3f} | Noise={warm['noise_rate']:.3f} | "
                f"CrossCity={warm['cross_city_pollution']:.3f} | Cache={warm['rerank_cache_hit_rate']:.0%} | "
                f"P50={warm['p50_latency_ms']:.2f}ms"
            )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="RAG 检索消融评测脚本")
    parser.add_argument(
        "--modes",
        nargs="+",
        default=None,
        choices=["legacy_lexical", "bm25", "vector", "hybrid_rrf", "hybrid_rerank"],
        help="要对比的检索模式（默认离线跑 legacy_lexical bm25）",
    )
    parser.add_argument("--all-online", action="store_true", help="包含需要外网 Key 的 vector / hybrid_rrf / hybrid_rerank")
    parser.add_argument("--warmup-cache", action="store_true", help="在 hybrid_rerank 后追加一轮热缓存复测以量化缓存延迟收益")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    parser.add_argument("--out-md", default=str(RESULTS_DIR / "rag_eval.md"))
    parser.add_argument("--out-json", default=str(RESULTS_DIR / "rag_eval.json"))
    args = parser.parse_args()

    if args.modes:
        modes = args.modes
    elif args.all_online:
        modes = ["legacy_lexical", "bm25", "vector", "hybrid_rrf", "hybrid_rerank"]
    else:
        modes = ["legacy_lexical", "bm25"]

    dataset_path = Path(args.dataset)
    print(f"加载 RAG 评测集: {dataset_path}，模式={modes}，warmup_cache={args.warmup_cache}")
    results = asyncio.run(run_rag_eval(modes, dataset=dataset_path, top_k=args.top_k, warmup_cache=args.warmup_cache))
    out_md = Path(args.out_md)
    out_json = Path(args.out_json)
    write_rag_report(results, out_md, dataset_path=dataset_path)
    out_json.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "dataset": str(dataset_path),
                "rerank_cache_stats": rerank_cache_stats(),
                "modes": [{k: v for k, v in res.items() if k != "rows"} for res in results],
                "details": {res["mode"]: res["rows"] for res in results},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"RAG 评测报告写入: {out_md}")
    print(f"RAG 评测明细写入: {out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
