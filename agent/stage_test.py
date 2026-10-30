"""Test Jev on individual levels, each started directly from the title screen.

    python stage_test.py 3-1 3-2 5-4          # specific levels
    python stage_test.py 3-1..4-4             # a range (in game order)
    python stage_test.py 2-3..8-3 --parallel 6 --lives 3

Each level runs in its own process (jev_agent.py --start W-L --levels 1) and writes to
runs/stage-<batch>/<W-L>/. A summary table is printed and saved as summary.json.
Every run makes paid TypeSafe calls.
"""

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALL_LEVELS = [f"{w}-{l}" for w in range(1, 9) for l in range(1, 5)]


def expand(specs):
    levels = []
    for spec in specs:
        if ".." in spec:
            first, last = spec.split("..")
            levels += ALL_LEVELS[ALL_LEVELS.index(first):ALL_LEVELS.index(last) + 1]
        else:
            levels.append(spec)
    return levels


def run_level(level, batch_dir, args):
    run_dir = batch_dir / level
    command = [sys.executable, str(HERE / "jev_agent.py"), "--start", level, "--levels", "1",
               "--lives", str(args.lives), "--max-decisions", str(args.max_decisions), "--run-dir", str(run_dir)]
    started = time.time()
    with open(batch_dir / f"{level}.log", "w", encoding="utf-8") as out:
        subprocess.run(command, cwd=HERE, stdout=out, stderr=subprocess.STDOUT)
    summary_file = run_dir / "summary.json"
    summary = json.loads(summary_file.read_text()) if summary_file.exists() else {"result": "crashed"}
    summary["level"] = level
    summary["seconds"] = round(time.time() - started)
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("levels", nargs="+")
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--lives", type=int, default=3)
    parser.add_argument("--max-decisions", type=int, default=800)
    args = parser.parse_args()

    levels = expand(args.levels)
    batch_dir = HERE / "runs" / f"stage-{time.strftime('%Y%m%d-%H%M%S')}"
    batch_dir.mkdir(parents=True)
    print(f"Testing {len(levels)} levels -> {batch_dir}")

    with ThreadPoolExecutor(args.parallel) as pool:
        results = list(pool.map(lambda level: run_level(level, batch_dir, args), levels))

    print(f"\n{'level':6} {'result':10} {'deaths':>6} {'best_x':>6} {'decisions':>9} {'frames':>7}")
    for r in results:
        cleared = r.get("cleared") == [r["level"]]
        print(f"{r['level']:6} {('CLEARED' if cleared else r.get('result', '?')):10} {r.get('deaths', '-'):>6} "
              f"{r.get('best_x', '-'):>6} {r.get('decisions', '-'):>9} {r.get('frames', '-'):>7}")
    (batch_dir / "summary.json").write_text(json.dumps(results, indent=2))
    print(f"\ncleared {sum(r.get('cleared') == [r['level']] for r in results)}/{len(results)}")


if __name__ == "__main__":
    main()
