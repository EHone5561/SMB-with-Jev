"""Hand-written baseline policy, used to check the environment and macros."""

import sys

from game import Game


def policy(f):
    gap, wall = f["next_gap"], f["next_wall"]
    if gap and gap["tiles_ahead"] <= 2:
        return "HIGH_JUMP"
    if wall and wall["tiles_ahead"] <= 2:
        return "SHORT_HOP" if wall["height_tiles"] <= 1 else "HIGH_JUMP"
    for e in f["enemies"]:
        if 0 < e["tiles_ahead"] <= 3 and abs(e["tiles_above"]) <= 1:
            return "SHORT_HOP" if "goomba" in e["type"] else "HIGH_JUMP"
    return "RUN_RIGHT"


def main(max_decisions=600):
    game = Game()
    for step in range(max_decisions):
        f = game.features()
        macro = policy(f)
        event = game.act(macro)
        if event != "ok":
            print(f"step {step} frame {game.env.frame}: {macro} -> {event} (x={game.env.player()['x']})")
        if event in ("finished", "game_over"):
            break
    print("best x", game.best_x, "deaths", game.deaths, "frames", game.env.frame, game.env.status())
    game.env.save_replay("rule_bot.replay")
    game.env.close()


if __name__ == "__main__":
    main(*(int(a) for a in sys.argv[1:]))
