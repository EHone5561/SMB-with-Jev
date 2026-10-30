"""Find 8-4's forward pipes, section by section (offline, no API calls).

Drives right with the preview-based chooser; whenever new pipe tops come into view, tests
each one in a simulation by placing Mario on top and pressing down, and records where it
leads. When a forward pipe is found it is taken (the same way), and the next section is
explored. Prints one line per tested pipe.
"""

from game import Game
from smb_env import DOWN

g = Game(world=8, level=4, lives=9)
tested = {}
ok = lambda v: v.startswith(("Safe", "Clears", "Enters"))


def try_pipe(col, top_row):
    """Place Mario on the pipe whose top-left tile is (col, top_row) and press down.

    Tries several positions and waits, since a piranha plant may be up at first. Only a real
    pipe entry counts (routine 0x02/0x03), not a death and respawn.
    """
    s = g.env.save_state()
    on_frame, g.env.on_frame = g.env.on_frame, None
    result = None
    for wait in (0, 40, 80, 120):
        for dx in (4, 8, 2, 6, 10):
            g.env.load_state(s)
            g.env.step(0, wait)
            x = col * 16 + dx
            g.env.write_ram(0x6D, x // 256)
            g.env.write_ram(0x86, x % 256)
            g.env.write_ram(0xCE, 16 * (top_row - 1))
            g.env.write_ram(0x1D, 0)
            g.env.step(0, 2)
            entered = False
            for _ in range(40):
                g.env.step(DOWN)
                if g.dying():
                    break
                if g.env.ram(0x000E) in (0x02, 0x03):
                    entered = True
                    break
            if entered:
                g.env.wait_for_control(limit=900)
                if not g.dying():
                    result = (g.env.ram(0x0750), g.env.player()["x"], g.env.status()["area"], g.env.save_state())
                    break
        if result:
            break
    g.env.load_state(s)
    g.env.on_frame = on_frame
    return result


for step in range(600):
    p = g.env.player()
    area = g.env.ram(0x0750)
    col0 = (p["x"] + 8) // 16
    forward = None
    screen_left = g.env.ram(0x071A) * 256 + g.env.ram(0x071C)
    for c in range(col0 - 2, col0 + 15):
        # Placing Mario only works on the visible screen; off-screen pipes are tested later
        if not 16 <= c * 16 - screen_left <= 224:
            continue
        for r in range(1, 12):
            if g.env.tile(c, r) == 0x10 and g.env.tile(c, r - 1) not in (0x10, 0x11, 0x14, 0x15):
                key = (area, c * 16)
                if key in tested:
                    continue
                dest = try_pipe(c, r)
                tested[key] = dest and dest[:3]
                verdict = "not enterable" if dest is None else (
                    f"-> area {dest[0]:#04x} x={dest[1]} ({dest[2]})")
                print(f"step {step}: area {area:#04x} pipe x={c * 16} top row {r}: {verdict}", flush=True)
                if dest and (dest[0] != area or dest[1] > p["x"] + 200):
                    forward = dest
    if forward:
        print(f"   taking it: now at area {forward[0]:#04x} x={forward[1]}", flush=True)
        g.env.load_state(forward[3])
        # Save the arrival point so later probes can start from this section directly
        buffer, count = g.env.save_state()
        n = sum(1 for k, v in tested.items() if v and (v[0] != k[0] or v[1] > k[1] + 200))
        open(f"84_section{n + 1}.state", "wb").write(buffer.raw)
        open(f"84_section{n + 1}.inputs", "wb").write(bytes(g.env.inputs[:count]))
        continue
    m = g.available_macros()
    pred = g.preview(m)
    safe = {k: v for k, v in pred.items() if v.startswith("Safe") and k != "ROUTE_AHEAD"}
    gain = lambda k: float(pred[k].split("moves ")[1].split(" tiles")[0])
    choice = max(safe, key=gain) if safe else "WAIT"
    event = g.act(choice)
    if event in ("finished", "game_over"):
        print("end:", event, flush=True)
        break
    if g.env.player()["x"] < p["x"] - 300:
        print(f"step {step}: looped back from x={p['x']} to x={g.env.player()['x']} (area {g.env.ram(0x0750):#04x})", flush=True)
print("final:", g.env.status(), "x", g.env.player()["x"], "area", hex(g.env.ram(0x0750)))
