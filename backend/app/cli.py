"""命令行入口：generate / eval / vision / render。"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_DIR / "backend"))

from app.models.schemas import Constraint, TravelRequest  # noqa: E402


def _build_request(args: argparse.Namespace) -> TravelRequest:
    constraints = [Constraint(text=text, kind="soft") for text in (args.constraint or [])]
    return TravelRequest(
        city=args.city,
        days=args.days,
        budget_cny=args.budget,
        interests=args.interests or [],
        constraints=constraints,
    )


async def _cmd_generate(args: argparse.Namespace) -> int:
    from app.services.trip_service import TripService

    request = _build_request(args)
    response = await TripService().generate(request, engine=args.engine)
    print(json.dumps(response.model_dump(), ensure_ascii=False, indent=2))
    return 0


async def _cmd_eval(args: argparse.Namespace) -> int:
    from app.eval.runner import EvalRunner

    requests_path = PROJECT_DIR / "backend" / "data" / "requests" / "eval_set.jsonl"
    runner = EvalRunner(split=args.split)
    results = await runner.run(str(requests_path))
    print(f"eval finished: {len(results)} rows")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="trip-agent")
    sub = parser.add_subparsers(dest="command", required=True)

    generate = sub.add_parser("generate", help="生成一条行程")
    generate.add_argument("--city", required=True)
    generate.add_argument("--days", type=int, default=3)
    generate.add_argument("--budget", type=int, default=None)
    generate.add_argument("--interests", nargs="*", default=[])
    generate.add_argument("--constraint", nargs="*", default=[])
    generate.add_argument("--engine", default="g3", choices=["g3", "g2", "g2c"])
    generate.set_defaults(func=_cmd_generate)

    eval_parser = sub.add_parser("eval", help="跑评测")
    eval_parser.add_argument("--split", default="dev", choices=["dev", "test", "all"])
    eval_parser.add_argument("--limit", type=int, default=None)
    eval_parser.set_defaults(func=_cmd_eval)

    args = parser.parse_args(argv)
    return asyncio.run(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
