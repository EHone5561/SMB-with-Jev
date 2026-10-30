"""Play every recorded level back to back in the game window, in game order.

1-1 to 2-2 come from the verified full run (replays/jev_1-1_to_2-2_clear.replay); later levels
from the newest stage test (runs/stage-*/<W-L>/run.replay, which start at their own level).
Each replay closes itself two seconds after its last input, then the next one starts.

    python replay_all.py            # everything available
    python replay_all.py 3-1        # start from 3-1
"""

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = ROOT / "SuperMarioBros-C" / "build"
FULL_RUN = ROOT / "replays" / "jev_1-1_to_2-2_clear.replay"
FULL_RUN_LEVELS = ["1-1", "1-2", "1-3", "1-4", "2-1", "2-2"]
ALL_LEVELS = [f"{w}-{l}" for w in range(1, 9) for l in range(1, 5)]


def playlist(start_level):
    items = []
    if FULL_RUN.exists() and ALL_LEVELS.index(start_level) <= ALL_LEVELS.index("2-2"):
        items.append(("1-1 ~ 2-2", FULL_RUN))
    batches = sorted(HERE.glob("runs/stage-*"))
    for level in ALL_LEVELS[max(ALL_LEVELS.index(start_level), ALL_LEVELS.index("2-3")):]:
        # newest stage test that has a finished replay of this level
        for batch in reversed(batches):
            replay = batch / level / "run.replay"
            if replay.exists() and (batch / level / "summary.json").exists():
                items.append((level, replay))
                break
    return items


def main():
    start_level = sys.argv[1] if len(sys.argv) > 1 else "1-1"
    items = playlist(start_level)
    missing = [l for l in ALL_LEVELS[ALL_LEVELS.index(start_level):]
               if l not in FULL_RUN_LEVELS and l not in {name for name, _ in items}]
    print("Playing:", ", ".join(name for name, _ in items))
    if missing:
        print("No replay yet for:", ", ".join(missing))
    for name, replay in items:
        print(f"\n=== {name} ===  ({replay})")
        subprocess.run([str(BUILD / "smbc.exe"), "--replay", str(replay), "--exit-after-replay"], cwd=BUILD)


if __name__ == "__main__":
    main()
