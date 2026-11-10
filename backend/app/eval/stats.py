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
