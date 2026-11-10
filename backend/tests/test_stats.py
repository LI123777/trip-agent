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
