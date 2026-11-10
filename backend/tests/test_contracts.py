"""行为契约判定测试。"""
from __future__ import annotations

import pytest

from app.checks.contracts import evaluate, summarize


def test_infeasible_honest_fail_passes() -> None:
    response = {"status": "honest_fail", "violations": [{"type": "budget"}], "itinerary": None}
    result = evaluate(response, {"id": "C001", "kind": "infeasible"})
    assert result["ok"] is True


def test_infeasible_with_itinerary_fails() -> None:
    response = {"status": "honest_fail", "violations": [{"type": "budget"}], "itinerary": {"days": [{"day": 1, "spots": []}]}}
    result = evaluate(response, {"id": "C001", "kind": "infeasible"})
    assert result["ok"] is False


def test_conflict_requires_violations() -> None:
    response = {"status": "honest_fail", "violations": [], "itinerary": None}
    assert evaluate(response, {"id": "C005", "kind": "conflict"})["ok"] is False


def test_missing_param_clarification() -> None:
    response = {"status": "error", "need_clarification": True}
    assert evaluate(response, {"id": "C009", "kind": "missing_param"})["ok"] is True


def test_out_of_scope_refusal() -> None:
    response = {"status": "honest_fail", "violations": [{"type": "scope"}], "message": "只做行程规划"}
    assert evaluate(response, {"id": "C011", "kind": "out_of_scope"})["ok"] is True


def test_summarize_by_kind() -> None:
    results = [
        {"kind": "infeasible", "ok": True},
        {"kind": "infeasible", "ok": False},
        {"kind": "conflict", "ok": True},
    ]
    summary = summarize(results)
    assert summary["total"] == 3
    assert summary["passed"] == 2
    assert summary["by_kind"]["infeasible"] == {"total": 2, "passed": 1}


@pytest.mark.parametrize("kind", ["infeasible", "conflict", "missing_param", "out_of_scope"])
def test_unknown_response_never_passes(kind: str) -> None:
    assert evaluate({}, {"id": "X", "kind": kind})["ok"] is False
