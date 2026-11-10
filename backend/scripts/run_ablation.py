"""全量消融：G0/G0+/G1/G2/G2c/G3/G2-bon3/G4。TODO(D6)。"""
from __future__ import annotations

import argparse
import asyncio


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="all")
    args = parser.parse_args()
    print("TODO: 运行消融 -> backend/results/ablation.jsonl", args.split)


if __name__ == "__main__":
    main()
