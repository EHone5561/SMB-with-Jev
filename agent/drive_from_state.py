"""Drive from a saved state (e.g. 84_section4) with the preview-based chooser; offline, no API calls.

    python drive_from_state.py 84_section4 [steps]
"""

import ctypes
import sys

from game import Game
from smb_env import SMBEnv

name = sys.argv[1]
steps = int(sys.argv[2]) if len(sys.argv) > 2 else 300
g = Game.__new__(Game)
g.env = SMBEnv()
g.deaths = 0
g.best_x = 0
g.stuck = 0
buffer = ctypes.create_string_buffer(open(f"{name}.state", "rb").read(), g.env.state_size)
g.env.inputs = bytearray(open(f"{name}.inputs", "rb").read())
g.env.load_state((buffer, len(g.env.inputs)))
g.section_start = g._section()
g.best_x = g.env.player()["x"]

ok = lambda v: v.startswith(("Safe", "Clears", "Enters")) and "no progress" not in v
for step in range(steps):
    macros = g.available_macros()
    pred = g.preview(macros)
    good = {k: v for k, v in pred.items() if ok(v)}
    if any(v.startswith(("Clears", "Enters the pipe and comes out")) for v in good.values()):
        choice = next(k for k, v in good.items() if v.startswith(("Clears", "Enters the pipe and comes out")))
    elif "ROUTE_AHEAD" in good:
        choice = "ROUTE_AHEAD"
    else:
        safe = {k: v for k, v in good.items() if v.startswith("Safe")}
        gain = lambda k: float(pred[k].split("moves ")[1].split(" tiles")[0])
        choice = max(safe, key=gain) if safe else next(iter(macros))
    x = g.env.player()["x"]
    event = g.act(choice)
    q = g.env.player()
    if event != "ok" or q["x"] < x - 300 or step % 25 == 0:
        print(f"step {step}: {choice} -> {event}; x {x}->{q['x']} y {q['y']} {g.env.status()['area']} "
              f"timer {g.env.status()['timer']} lives {g.env.status()['lives'] + 1}", flush=True)
    if event in ("finished", "game_over"):
        break
print("end:", g.env.status(), "x", g.env.player()["x"], flush=True)
