"""Robustness check: run the synthetic demo over many seeds and extra noise levels.

Usage (from the repo root):
    python bench/robustness.py --seeds 100

For each noise level it rebuilds the demo with a different seed, multiplies every budget
cell by a random factor around 1 (standard deviation = the noise level), runs the checks and
counts planted errors caught and clean lines wrongly flagged as an Error.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from budget_check.core import Settings, check  # noqa: E402
from budget_check.demo import make, score  # noqa: E402


def run(seeds: int, noises: list[float], settings: Settings) -> list[dict]:
    rows = []
    for noise in noises:
        planted = caught = false = 0
        for seed in range(1, seeds + 1):
            df, truth = make(seed=seed)
            if noise:
                rng = np.random.default_rng(seed + 1000)
                df["Budget"] = (df["Budget"] * rng.normal(1, noise, len(df))).round(2)
            sc = score(check(df, settings), truth)
            planted += sc["planted"]
            caught += sc["caught"]
            false += sc["false_error_lines"]
        clean = seeds * (240 - 40)
        rows.append({"noise": noise, "planted": planted, "caught": caught, "clean_lines": clean,
                     "false_error_lines": false})
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=100)
    ap.add_argument("--noise", type=float, nargs="+", default=[0.0, 0.1, 0.2, 0.3])
    ap.add_argument("--band", type=float, nargs=2, metavar=("LOW", "HIGH"))
    a = ap.parse_args()
    st = Settings() if not a.band else Settings(zero_band_low=a.band[0], zero_band_high=a.band[1])
    print(f"Seeds 1-{a.seeds}, extra-zero band {st.zero_band_low:g}x-{st.zero_band_high:g}x\n")
    print("| Extra noise | Planted | Caught | Recall | Clean lines | Clean lines flagged Error |")
    print("|---|---|---|---|---|---|")
    for r in run(a.seeds, a.noise, st):
        print(f"| {r['noise']:.0%} | {r['planted']} | {r['caught']} | {r['caught'] / r['planted']:.1%} "
              f"| {r['clean_lines']} | {r['false_error_lines']} |")


if __name__ == "__main__":
    main()
