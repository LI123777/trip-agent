from app.eval import stats


def test_wilson_interval_known_values() -> None:
    # p=0.9, n=60 -> Wilson 95% CI ≈ [0.7985, 0.9537]
    low, high = stats.wilson_ci(54, 60)
    assert 0.79 < low < 0.81
    assert 0.94 < high < 0.96


def test_mcnemar_exact_six_discordant() -> None:
    assert abs(stats.mcnemar_exact(6, 0) - 0.03125) < 1e-9


def test_paired_bootstrap_positive() -> None:
    mean, low, high = stats.paired_bootstrap([1] * 12 + [0] * 48, iterations=500)
    assert mean > 0
    assert low <= mean <= high


def test_noise_floor() -> None:
    outcomes = [[True, True, True], [True, False, True], [False, False, False]]
    assert abs(stats.noise_floor(outcomes)["flip_rate"] - 1 / 3) < 1e-9


def test_spearman_rho_perfect_and_ties() -> None:
    assert stats.spearman_rho([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]) == 1.0
    assert stats.spearman_rho([1, 2, 3, 4, 5], [5, 4, 3, 2, 1]) == -1.0
    rho_tied = stats.spearman_rho([1, 2, 2, 4, 5], [1, 2, 3, 4, 5])
    assert rho_tied > 0.9


def test_cohen_kappa_exact_and_weighted() -> None:
    assert stats.cohen_kappa([1, 2, 3, 4, 5], [1, 2, 3, 4, 5], weighted=True) == 1.0
    # 相邻差 1 分时，线性加权 Kappa 显著高于精确 Kappa
    y_true = [1, 2, 3, 4, 5, 2, 4, 3]
    y_pred = [2, 2, 4, 4, 5, 3, 5, 3]
    weighted = stats.cohen_kappa(y_true, y_pred, weighted=True, labels=[1, 2, 3, 4, 5])
    exact = stats.cohen_kappa(y_true, y_pred, weighted=False, labels=[1, 2, 3, 4, 5])
    assert weighted > exact > 0.2
