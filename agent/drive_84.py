import time, sys
sys.path.insert(0, ".")
from game import Game
g=Game(world=8, level=4, lives=5); t0=time.perf_counter(); events=[]
ok=lambda v: v.startswith(("Safe","Clears","Enters"))
for step in range(700):
    m=g.available_macros(); pred=g.preview(m)
    good={k:v for k,v in pred.items() if ok(v) and "no progress" not in v}
    if "ROUTE_AHEAD" in good: c="ROUTE_AHEAD"
    elif any(v.startswith("Enters the pipe and comes out somewhere new") for v in good.values()):
        c=next(k for k,v in good.items() if v.startswith("Enters the pipe and comes out somewhere new"))
    else:
        safe={k:v for k,v in good.items() if v.startswith("Safe")}
        gain=lambda k: float(pred[k].split("moves ")[1].split(" tiles")[0])
        c=max(safe, key=gain) if safe else "WAIT"
    x=g.env.player()['x']; a=g.env.ram(0x0750); ev=g.act(c)
    if ev!="ok" or g.env.player()['x'] < x-300: events.append((step, c, ev if ev!="ok" else "loop", hex(a), x, "->", hex(g.env.ram(0x0750)), g.env.player()['x'], g.env.status()['area'], g.env.status()['timer']))
    if ev in ("finished","game_over"): break
for e in events: print(e)
print("end", ev, g.env.status(), "x", g.env.player()['x'], f"{time.perf_counter()-t0:.0f}s")
