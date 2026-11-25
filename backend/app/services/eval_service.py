"""评测服务：读 results 摘要与 DB run 记录。"""
from __future__ import annotations

import json

from app.config import RESULTS_DIR
from app.db.session import SessionLocal
from app.models.db_models import Run
from app.models.schemas import RunSummary


class EvalService:
    async def summary(self) -> dict:
        candidates = [RESULTS_DIR / "summary_baseline.md", RESULTS_DIR / "summary.md"]
        for path in candidates:
            if path.exists():
                payload = {"ok": True, "file": path.name, "markdown": path.read_text(encoding="utf-8")}
                manifest = RESULTS_DIR / "manifest_baseline.json"
                if manifest.exists():
                    payload["manifest"] = json.loads(manifest.read_text(encoding="utf-8"))
                return payload
        return {"ok": False, "error": "summary 文件不存在；先运行评测：python -m app.eval.runner ..."}

    async def rag_summary(self) -> dict:
        md_path = RESULTS_DIR / "rag_eval.md"
        json_path = RESULTS_DIR / "rag_eval.json"
        if not md_path.exists() and not json_path.exists():
            return {"ok": False, "error": "rag_eval 报告不存在；先运行 python backend/scripts/evaluate_rag.py"}
        payload: dict = {"ok": True}
        if md_path.exists():
            payload["markdown"] = md_path.read_text(encoding="utf-8")
        if json_path.exists():
            payload["metrics"] = json.loads(json_path.read_text(encoding="utf-8"))
        return payload

    async def list_runs(self) -> list[RunSummary]:
        with SessionLocal() as db:
            runs = db.query(Run).order_by(Run.id.desc()).limit(20).all()
            return [
                RunSummary(
                    id=run.id,
                    kind=run.kind,
                    git_sha=run.git_sha,
                    model=run.model,
                    prompt_version=run.prompt_version,
                    metrics=json.loads(run.metrics_json) if run.metrics_json else {},
                    created_at=run.created_at.isoformat(),
                )
                for run in runs
            ]


def get_eval_service() -> EvalService:
    return EvalService()
