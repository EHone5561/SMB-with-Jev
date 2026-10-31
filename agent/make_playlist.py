"""Write a playlist of one deathless cleared replay per level, 1-1 to 8-4, for smbc.exe --playlist.

Picks, for each level, the shortest recorded run (runs/stage-*/<W-L>/) that cleared it with no deaths.

    python make_playlist.py [out_file]
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEVELS = [f"{w}-{l}" for w in range(1, 9) for l in range(1, 5)]


def best_runs():
    best = {}
    for summary_file in HERE.glob("runs/stage-*/*/summary.json"):
        run = summary_file.parent
        level = run.name
        summary = json.loads(summary_file.read_text())
        replay = run / "run.replay"
        if summary.get("cleared") == [level] and summary.get("deaths") == 0 and replay.exists():
            if level not in best or replay.stat().st_size < best[level].stat().st_size:
                best[level] = replay
    return best


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "all_levels.playlist"
    best = best_runs()
    missing = [level for level in LEVELS if level not in best]
    lines = [f"# {level}\n{best[level]}" for level in LEVELS if level in best]
    out.write_text("\n".join(lines) + "\n")
    frames = sum(best[level].stat().st_size for level in best)
    print(f"{len(best)} levels -> {out} (about {frames / 60 / 60:.1f} minutes of play)")
    if missing:
        print("No deathless clear yet for:", ", ".join(missing))


if __name__ == "__main__":
    main()
