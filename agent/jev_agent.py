"""Play Super Mario Bros. 1-1 with TypeSafe's Jev choosing one macro action per decision.

The game is paused while Jev decides, so network latency does not affect play.
Every decision is logged to runs/<timestamp>/decisions.jsonl and the inputs are
saved as a replay for `smbc.exe --replay`.
"""

import argparse
import json
import math
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from game import Game

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
API_URL = "https://api.typesafe.ai/v1/systemone"

GOAL = ("Guide Mario to the end of the current level without losing a life. Overground levels end at a "
        "flagpole on the far right; underground levels end at a sideways pipe on the far right that Mario enters by running into it.")

RULES = [
    "Every option ends with a PREDICTED result, found by actually simulating that option in the game engine from the current moment. It is reliable for the next couple of seconds. Never pick an option predicted to kill Mario (or to leave him where every next action kills him) while any option is predicted safe; among safe options prefer the one that makes the most progress to the right.",
    "The level scrolls to the right; moving right is progress. Choose RUN_RIGHT whenever the path ahead is safe.",
    "Small Mario dies if an enemy touches him from the side. Defeat goombas and koopas by landing on top of them, or jump over them.",
    "Falling into a gap kills Mario. Walls and pipes block him unless he jumps over them.",
    "hazards_ahead lists what Mario will reach if he keeps running; run_steps_until_reached is how many RUN_RIGHT steps that takes.",
    "Each hazard has a timing label. 'in jump range' or 'very close' means jump now: SHORT_HOP over a goomba or a 1-tile step, HIGH_JUMP over gaps, pipes, walls of 2+ tiles and koopas.",
    "If every hazard is 'far', keep running. Jumping while the nearest hazard is 'far' lands Mario right in front of it.",
    "If Mario is stopped and a gap is close ahead, a jump from standing may fall short; step BACK_LEFT once to get a run-up.",
    "AMBUSH (offered when an enemy walks toward Mario) waits for it and jumps straight up from where Mario stands. Use it when the jump would go under a low ceiling (headroom warnings) or when an enemy comes from behind.",
    "STOMP (offered when a stompable enemy is close) aims the landing onto the enemy. Prefer it when another enemy or group follows close behind the first one.",
    "Over a group of several enemies a SHORT_HOP lands among them; clear the whole group with a HIGH_JUMP when headroom allows, otherwise wait (WAIT or BACK_LEFT) and take them one at a time.",
    "Enemies on a ledge above Mario are not jumped over: jumping under them can bump into them as they drop. Run past underneath quickly or wait for them to come down first.",
    "A piranha plant rises out of a pipe and sinks back periodically. While one is above its pipe, do not jump onto or over that pipe; wait a few tiles away until it has sunk, then cross quickly.",
    "Mario can only start a jump while on the ground; in the air the choices only steer where he lands.",
    "An enemy below Mario is dangerous where he will land: when on a platform or in the air, do not drop right beside it. Landing on top of it is fine; otherwise wait for it to pass or steer away.",
    "Underwater levels (area 'underwater'): Mario swims instead of running and jumping. Strokes push him up, without them he sinks; sideways movement is slow. Bloopers (squids) chase Mario, cheep cheeps swim in straight lines; touching either hurts. Seafloor holes are only deadly if Mario sinks out of the bottom of the screen. Coral and blocks are solid.",
    "In 8-4 (exit_pipe is set) walking on only loops back; the way forward is the pipe exit_pipe points to: get on top of it and use PIPE_DOWN.",
    "Maze castles (maze_checkpoint is set): the castle loops Mario back to repeat a section unless, when the check point is reached, he is standing on solid ground on the required path. Before tiles_of_scrolling_until_check reaches 0, get onto the required path and stay standing there.",
    "Moving platforms ('=' in the grid, listed in moving_platforms) carry Mario across pits; jump onto one when it is level with or slightly below Mario, then jump off when it reaches the far side.",
    "headroom_tiles / headroom_ahead_tiles are the empty tiles above Mario before a block or ceiling. A HIGH_JUMP needs about 4 or more; with less it bumps Mario's head and drops him short, often onto the enemy he was jumping over. With low headroom use SHORT_HOP (it stomps goombas and koopas) or wait for the enemy where headroom is higher.",
    "When sideways_pipe_entrance_ahead is set, that is the level exit: Mario enters by pushing right into the opening at its height (tiles_above_mario 0 = his level). On land RUN_RIGHT into it and do not jump onto or over it; underwater, swim up or sink until level with it, then swim right into it.",
    "time_left counts down; Mario dies at 0. Waiting costs time.",
    "A wall reaching the ceiling cannot be jumped over. Find another route: if DROP_DOWN is offered, use it to get off the raised ledge; the lower floor may continue underneath.",
    "no_progress_steps counts recent decisions in which Mario did not move forward. If it is 3 or more, the current approach is failing: choose a different kind of action.",
    "Use recent_actions: if Mario is not making progress, try a different action.",
]

GRID_LEGEND = "M Mario, E enemy, = moving platform, # solid block, ? question block, P pipe, D sideways pipe entrance, J springboard, H hidden block (invisible and passable until hit from below), o coin, . empty. Columns go left to right; Mario's column is the 3rd."


def load_api_key():
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "TYPESAFE_API_KEY" and value.strip():
            return value.strip()
    raise SystemExit(f"TYPESAFE_API_KEY is missing from {ENV_FILE}")


def post_json(body, api_key):
    data = json.dumps(body).encode()
    for attempt in range(3):
        request = urllib.request.Request(API_URL, data=data, method="POST", headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        })
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            if error.code in (429, 500, 502, 503, 504, 529) and attempt < 2:
                time.sleep(0.5 * 2 ** attempt)
                continue
            detail = error.read().decode(errors="replace")[:500]
            raise RuntimeError(f"TypeSafe returned HTTP {error.code}: {detail}") from None
    raise RuntimeError("TypeSafe unavailable")


def validate_choice(answer, ids):
    probabilities = answer["probabilities"]
    numbers = [*probabilities.values(), answer["confidence"]]
    valid = (
        answer["choice"] in ids
        and set(probabilities) == set(ids)
        and all(isinstance(n, (int, float)) and math.isfinite(n) and 0 <= n <= 1 for n in numbers)
        and abs(sum(probabilities.values()) - 1) < 0.02
    )
    if not valid:
        raise ValueError(f"Invalid TypeSafe answer: {answer}")
    return answer


def no_progress_steps(history):
    count = 0
    for h in reversed(history):
        if h["moved_tiles"] >= 0.3 or h["result"] != "ok":
            break
        count += 1
    return count


def choose(game, history, api_key, model):
    macros = game.available_macros()
    predictions = game.preview(macros)
    # Like jev-ultrafast offering only operations that can succeed: while some option keeps
    # Mario alive, do not offer the ones predicted to kill or trap him (Jev still picked one
    # at p=0.46 in 8-1 with four safe options available)
    fatal = {name for name, p in predictions.items() if p.startswith("Mario dies") or "a trap" in p}
    if len(fatal) < len(predictions):
        macros = {name: text for name, text in macros.items() if name not in fatal}
    macros = {name: f"{text} PREDICTED (simulated in the game engine): {predictions[name]}"
              for name, text in macros.items()}
    body = {
        "model": model,
        "state": {
            "game": f"Super Mario Bros. (NES), World {game.level_name()}, side view",
            **game.features(),
            "grid_legend": GRID_LEGEND,
            "grid": game.grid(),
            "recent_actions": history[-6:],
            "no_progress_steps": no_progress_steps(history),
            "predicted_outcomes": predictions,
        },
        "questions": {
            "action": {
                "type": "choice",
                "criteria": macros,
                "instructions": {"goal": GOAL, "rules": RULES},
            }
        },
    }
    started = time.perf_counter()
    result = post_json(body, api_key)
    answer = validate_choice(result["answers"]["action"], macros)
    return {
        "choice": answer["choice"],
        "confidence": answer["confidence"],
        "probabilities": answer["probabilities"],
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "model": result.get("model"),
        "usage": result.get("usage", {}),
        "state": body["state"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-decisions", type=int, default=1500)
    parser.add_argument("--levels", type=int, default=0, help="stop after clearing this many levels (0 = keep going)")
    parser.add_argument("--model", default="jev-latest")
    parser.add_argument("--live", action="store_true", help="show the game in a window while Jev plays")
    parser.add_argument("--from-replay", type=Path, help="fast-forward through a saved replay before Jev takes over")
    parser.add_argument("--start", default="1-1", help="level to start at, e.g. 3-2 (set on the title screen)")
    parser.add_argument("--lives", type=int, help="lives at the start, e.g. for testing one level")
    parser.add_argument("--run-dir", type=Path, help="where to write the log and replay (default: runs/<time>-<start>-<pid>)")
    args = parser.parse_args()
    world, level = (int(n) for n in args.start.split("-"))

    api_key = load_api_key()
    run_dir = args.run_dir or (Path(__file__).resolve().parent / "runs"
                               / f"{time.strftime('%Y%m%d-%H%M%S')}-{args.start}-{os.getpid()}")
    run_dir.mkdir(parents=True, exist_ok=True)
    log = (run_dir / "decisions.jsonl").open("w", encoding="utf-8")

    viewer = None
    if args.live:
        from viewer import Viewer

        def attach_viewer(env):
            nonlocal viewer
            viewer = Viewer(env)

        game = Game(on_env=attach_viewer, world=world, level=level, lives=args.lives)
    else:
        game = Game(world=world, level=level, lives=args.lives)

    history = []
    latencies = []
    cleared = []
    event = "ok"

    if args.from_replay:
        # Replays start from power-on; skip the inputs start_game() already played
        inputs = args.from_replay.read_bytes()[game.env.frame:]
        on_frame, game.env.on_frame = game.env.on_frame, None
        for buttons in inputs:
            game.env.step(buttons)
        game.env.on_frame = on_frame
        if game.level_finished():
            cleared.append(game.level_name())
            game.next_level()
        print(f"Fast-forwarded {len(inputs)} frames; Jev starts at {game.level_name()}")

    try:
        for step in range(args.max_decisions):
            if viewer and viewer.closed:
                event = "stopped"
                print("Viewer closed; stopping.")
                break
            x_before = game.env.player()["x"]
            if viewer:
                viewer.set_status(f"#{step}  Jev is thinking...")
            decision = choose(game, history, api_key, args.model)
            if viewer:
                viewer.set_status(f"#{step}  {decision['choice']}  "
                                  f"p={decision['probabilities'][decision['choice']]:.2f}  {decision['latency_ms']}ms")
            latencies.append(decision["latency_ms"])

            event = game.act(decision["choice"])
            x_after = game.env.player()["x"]
            history.append({"action": decision["choice"], "result": event, "moved_tiles": round((x_after - x_before) / 16, 1)})

            log.write(json.dumps({"step": step, "frame": game.env.frame, "x": x_before, "event": event, **decision}) + "\n")
            log.flush()
            print(f"{step:3d} {decision['state']['level']} x={x_before:4d} {decision['choice']:<13} "
                  f"p={decision['probabilities'][decision['choice']]:.2f} {decision['latency_ms']:4d}ms -> {event}")

            if event == "finished":
                cleared.append(decision["state"]["level"])
                print(f"=== Cleared {cleared[-1]} ===")
                if args.levels and len(cleared) >= args.levels:
                    break
                history.clear()
                if not game.next_level():
                    event = "game_over"
                    break
            if event == "game_over":
                break
    finally:
        game.env.save_replay(run_dir / "run.replay")
        summary = {
            "result": event,
            "cleared": cleared,
            "reached": game.level_name(),
            "best_x": game.best_x,
            "deaths": game.deaths,
            "decisions": len(latencies),
            "frames": game.env.frame,
            "median_latency_ms": sorted(latencies)[len(latencies) // 2] if latencies else None,
        }
        (run_dir / "summary.json").write_text(json.dumps(summary, indent=2))
        print(json.dumps(summary))
        print("replay:", run_dir / "run.replay")
        if viewer:
            if not viewer.closed:
                # Leave the final frame up briefly so the result is visible
                viewer.set_status(f"Done: {event}  cleared={','.join(cleared) or '-'}  deaths={game.deaths}")
                end = time.perf_counter() + 3
                while time.perf_counter() < end and not viewer.closed:
                    viewer.pump()
                    time.sleep(0.02)
            viewer.close()
        game.env.close()
        log.close()


if __name__ == "__main__":
    main()
