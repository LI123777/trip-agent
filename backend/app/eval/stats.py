"""统计工具：Wilson CI / 配对 bootstrap / McNemar / 噪声底。"""
from __future__ import annotations

import math
import random


def wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def paired_bootstrap(diffs: list[float], iterations: int = 2000, seed: int = 42) -> tuple[float, float, float]:
    """输入逐条差值（如 0/1 或分数差），返回 (mean, low95, high95)。"""
    if not diffs:
        return (0.0, 0.0, 0.0)
    rng = random.Random(seed)
    n = len(diffs)
    means = []
    for _ in range(iterations):
        sample = [diffs[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    mean = sum(diffs) / n
    return (mean, means[int(0.025 * iterations)], means[int(0.975 * iterations) - 1])


def mcnemar_exact(b: int, c: int) -> float:
    """b/c 为两种方向的不一致对数量，返回双侧 exact p 值。"""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(0, k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def noise_floor(outcomes: list[list[bool]]) -> dict:
    """outcomes: 10 条 x 3 次的布尔结果，报翻转率（多数派 vs 少数派的条数占比）。"""
    flips = 0
    for runs in outcomes:
        if len(set(runs)) > 1:
            flips += 1
    return {"flip_rate": flips / len(outcomes) if outcomes else 0.0, "n": len(outcomes)}


def _average_ranks(values: list[float]) -> list[float]:
    n = len(values)
    indexed = sorted(enumerate(values), key=lambda item: item[1])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and indexed[j + 1][1] == indexed[i][1]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0
        for pos in range(i, j + 1):
            ranks[indexed[pos][0]] = avg_rank
        i = j + 1
    return ranks


def spearman_rho(xs: list[float], ys: list[float]) -> float:
    """Spearman 等级相关系数（平均秩处理并列），用于 Judge 与人工评分校准。"""
    n = min(len(xs), len(ys))
    if n < 2:
        return 0.0
    rx = _average_ranks([float(v) for v in xs[:n]])
    ry = _average_ranks([float(v) for v in ys[:n]])
    mx = sum(rx) / n
    my = sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    var_x = sum((a - mx) ** 2 for a in rx)
    var_y = sum((b - my) ** 2 for b in ry)
    if var_x <= 0 or var_y <= 0:
        return 0.0
    return round(cov / math.sqrt(var_x * var_y), 4)


def cohen_kappa(
    y_true: list[int],
    y_pred: list[int],
    *,
    weighted: bool = True,
    labels: list[int] | None = None,
) -> float:
    """Cohen's Kappa（默认线性加权，适用于 1–5 序数 Rubric 打分校准）。"""
    n = min(len(y_true), len(y_pred))
    if n == 0:
        return 0.0
    a_list = [int(v) for v in y_true[:n]]
    b_list = [int(v) for v in y_pred[:n]]
    cats = sorted(labels if labels is not None else (set(a_list) | set(b_list)))
    k = len(cats)
    if k <= 1:
        return 1.0 if a_list == b_list else 0.0
    idx_of = {label: i for i, label in enumerate(cats)}
    matrix = [[0] * k for _ in range(k)]
    for a, b in zip(a_list, b_list):
        if a in idx_of and b in idx_of:
            matrix[idx_of[a]][idx_of[b]] += 1

    row_sums = [sum(row) for row in matrix]
    col_sums = [sum(matrix[r][c] for r in range(k)) for c in range(k)]
    total = sum(row_sums)
    if total == 0:
        return 0.0

    observed = 0.0
    expected = 0.0
    max_dist = max(k - 1, 1)
    for i in range(k):
        for j in range(k):
            if weighted:
                weight = abs(i - j) / max_dist
            else:
                weight = 0.0 if i == j else 1.0
            observed += weight * (matrix[i][j] / total)
            expected += weight * ((row_sums[i] / total) * (col_sums[j] / total))
    if expected <= 0:
        return 1.0 if observed == 0 else 0.0
    return round(1.0 - (observed / expected), 4)
