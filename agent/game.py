"""Macro actions and a text observation for decision-making agents."""

from smb_env import A, B, DOWN, LEFT, RIGHT, SMBEnv

# Tiles Mario can pass through even though they are non-zero in the block buffer
PASSABLE_TILES = {0xC2, 0xC3}   # coins
# Hidden coin / 1-up blocks (ChkInvisibleMTiles in SMB.cpp): invisible and passable until Mario
# hits one from below, after which it turns into a solid used block
HIDDEN_BLOCKS = {0x5F, 0x60}
# Opening of a sideways pipe (top and bottom tile); Mario enters by pushing right into it.
# Overground levels use 0x1C/0x1F; the underwater exit in 2-2 uses 0x6B/0x6C.
SIDE_PIPE_MOUTH = {0x1C, 0x1F, 0x6B, 0x6C}
SIDE_PIPE_MOUTH_BOTTOM = {0x1F, 0x6C}
SPRINGBOARD_TILES = {0x67, 0x68}
GROUND_ROWS = (11, 12)
RUN_FRAMES = 8
TOP_RUN_SPEED = 2.5   # pixels per frame at full run

MACROS = {
    "RUN_RIGHT": "Run right at full speed for a moment. Default when the way ahead is clear.",
    "WALK_RIGHT": "Walk right slowly. Useful to approach a gap or enemy carefully.",
    "SHORT_HOP": "Small running jump to the right (about 1-2 tiles high). For goombas, low steps and small gaps.",
    "HIGH_JUMP": "Full running jump to the right (about 4 tiles high, long distance). For pipes, tall walls, wide gaps and koopas.",
    "JUMP_IN_PLACE": "Jump straight up without moving. For hitting a block directly above or waiting out an enemy.",
    "WAIT": "Stand still for a moment. Lets an approaching enemy or moving platform line up.",
    "BACK_LEFT": "Step back to the left. Gains run-up distance or escapes an enemy.",
}

# While airborne Mario cannot start a jump, only steer, so only these are offered
AIR_MACROS = {
    "RUN_RIGHT": "Steer right at full speed while in the air (lands farther right).",
    "WAIT": "Let go of the controller and drop almost straight down.",
    "BACK_LEFT": "Steer left while in the air (lands farther left, e.g. to avoid landing beside an enemy).",
}


# Underwater Mario swims: each fresh A press is one stroke up (holding A does nothing more)
# and he sinks without strokes. Measured in 2-2: one stroke per 16 frames still climbs
# about 20px, no strokes sinks steadily, and sideways speed is about 1.5px/frame.
SWIM_FRAMES = 16
WATER_MACROS = {
    "SWIM_UP_RIGHT": "Swim right with three strokes: climbs quickly (about 1.5 tiles) while moving right.",
    "SWIM_RIGHT": "Swim right with one stroke: moves right while climbing gently.",
    "SINK_RIGHT": "Drift right without strokes: moves right while sinking.",
    "SWIM_UP": "Three strokes straight up without moving sideways.",
    "SINK": "Let go: sink straight down.",
    "SWIM_LEFT": "Swim left with one stroke: backs off while climbing gently.",
}
WATER_INPUTS = {   # direction, frames (within SWIM_FRAMES) on which A is pressed
    "SWIM_UP_RIGHT": (RIGHT, {0, 6, 12}),
    "SWIM_RIGHT": (RIGHT, {8}),
    "SINK_RIGHT": (RIGHT, set()),
    "SWIM_UP": (0, {0, 6, 12}),
    "SINK": (0, set()),
    "SWIM_LEFT": (LEFT, {8}),
}


# Maze castles: LoopCmdWorldNumber / LoopCmdPageNumber / LoopCmdYPosition in SMBData.cpp,
# checked in ProcLoopCommand (SMB.cpp). World 8's checks require y=0xF0, which can never
# match; 8-4 is navigated through pipes instead, so it is left out here.
MAZE_CHECKS = {
    4: [(5, 0x40), (9, 0xB0)],
    7: [(4, 0xB0), (5, 0x80), (6, 0x40), (8, 0x40), (9, 0x80), (10, 0x40)],
}
# How far ahead of a maze check to steer toward its path. 4-4 splits into walled-off corridors
# well before its second check, so 24 tiles was too late to change corridor.
MAZE_PLAN_TILES = 64


def mario_row(y):
    return max(0, (y - 16) // 16)


def is_solid(tile):
    return tile != 0 and tile not in PASSABLE_TILES and tile not in HIDDEN_BLOCKS


# 8-4 is navigated through pipes: walking on, the castle keeps looping back, and only one
# pipe per section leads forward (found by testing each one in the engine). Entries are the
# pipe's left x and its top row; after a loop the same stretch repeats 1024px earlier.
EXIT_PIPES_8_4 = [(1296, 6), (2432, 4), (3648, 6)]


class Game:
    """Wraps SMBEnv with macro actions, outcome tracking and a text observation."""

    def __init__(self, on_env=None, world=1, level=1, lives=None):
        self.env = SMBEnv()
        if on_env:
            # Lets a viewer attach before the title screen plays
            on_env(self.env)
        self.env.start_game(world, level, lives)
        self.start_lives = self.env.ram(0x075A)
        self.best_x = self.env.player()["x"]
        self.deaths = 0
        self.stuck = 0   # consecutive decisions without new progress to the right
        self.section_start = self._section()

    # ------------------------------------------------------------------
    # Outcome

    def dying(self):
        routine = self.env.ram(0x000E)
        p = self.env.player()
        # Standing on the lowest floor is y=176; airborne and over half a tile below that means
        # Mario is inside a pit and cannot get back up (seen in 1-2 at x=1939), so count it now.
        # Underwater he can swim back out of a hole, so there only leaving the screen counts.
        in_pit = p["state"] != 0 and p["y"] > 184 and p["y_high"] == 1 and not self.underwater()
        return routine in (0x06, 0x0B) or p["y_high"] > 1 or in_pit

    def underwater(self):
        return self.env.ram(0x074E) == 0

    def maze_checkpoint(self):
        """The next route check of a maze castle (4-4, 7-4), from the game's loop-command data.

        When the level renderer reaches the page, the game requires Mario to be standing on
        solid ground at exactly that height; otherwise it loops him back to repeat the section.
        """
        check = self._next_maze_check()
        if check is None:
            return None
        trigger_column, required_y = check
        p = self.env.player()
        path = {0x40: "upper path", 0x80: "middle path", 0xB0: "ground-level path"}[required_y]
        return {
            "tiles_of_scrolling_until_check": trigger_column - self._render_column(),
            "required": f"{path}: standing on solid ground at row {mario_row(required_y)}",
            "mario_row": mario_row(p["y"]),
            "mario_on_ground": p["state"] == 0,
            "would_pass_now": p["y"] == required_y and p["state"] == 0,
            "then": [f"{ {0x40: 'upper', 0x80: 'middle', 0xB0: 'ground-level'}[y]} path {column - self._render_column()} tiles ahead"
                     for column, y in self._pending_maze_checks()[1:3]],
        }

    def _render_column(self):
        """Column the level renderer has reached (CurrentPageLoc * 16 + CurrentColumnPos)."""
        return self.env.ram(0x0725) * 16 + self.env.ram(0x0726)

    def _next_maze_check(self):
        """(renderer column at which the check fires, required Mario y) of the next maze check, or None.

        A check fires when the renderer reaches column 0 of its page. The renderer runs a
        varying distance ahead of the screen (further when scrolling fast), so an estimate from
        the screen position was off by about 4 tiles in 7-4 and told Mario a check was still
        ahead after it had already happened.
        """
        world = self.env.ram(0x075F) + 1
        if self.env.ram(0x075C) != 3 or world not in MAZE_CHECKS:
            return None
        column = self._render_column()
        for page, required_y in MAZE_CHECKS[world]:
            if page * 16 > column:
                return page * 16, required_y
        return None

    def _pending_maze_checks(self):
        """All maze checks the renderer has not reached yet within MAZE_PLAN_TILES columns."""
        world = self.env.ram(0x075F) + 1
        if self.env.ram(0x075C) != 3 or world not in MAZE_CHECKS:
            return []
        column = self._render_column()
        return [(page * 16, y) for page, y in MAZE_CHECKS[world] if column < page * 16 <= column + MAZE_PLAN_TILES]

    def _maze_active(self):
        return bool(self._pending_maze_checks())

    def _exit_pipe_target(self):
        """(pipe left x, top row) of 8-4's forward pipe for the current stretch, or None."""
        if (self.env.ram(0x075F), self.env.ram(0x075C)) != (7, 3) or self.underwater():
            return None
        x = self.env.player()["x"]
        candidates = [(px - 1024 * k, row) for px, row in EXIT_PIPES_8_4 for k in range(4)
                      if x - 48 <= px - 1024 * k <= x + 20 * 16]
        return min(candidates) if candidates else None

    def _exit_pipe_info(self):
        target = self._exit_pipe_target()
        if target is None:
            return None
        px, top_row = target
        p = self.env.player()
        return {
            "tiles_ahead": round((px + 8 - (p["x"] + 8)) / 16, 1),
            "tiles_above_mario": mario_row(p["y"]) - (top_row - 1),
            "note": "In 8-4 this is the pipe that leads on; walking past it loops back and other pipes lead back."
                    " Stand on top of it and use PIPE_DOWN.",
        }

    def level_finished(self):
        # Flagpole levels use the flagpole/end-of-level routines; castles (x-4) end by
        # switching the game into victory mode (OperMode 2) when Mario reaches the axe
        return self.env.ram(0x000E) in (0x04, 0x05) or self.env.ram(0x0770) == 2

    def game_over(self):
        return self.env.ram(0x0770) == 3

    def in_transition(self):
        """Pipe entry/exit or area entrance: the game moves Mario by itself."""
        return self.env.ram(0x000E) in (0x00, 0x02, 0x03, 0x07)

    def _interrupted(self):
        return self.dying() or self.level_finished() or self.in_transition()

    def level_name(self):
        s = self.env.status()
        return f"{s['world']}-{s['level']}"

    def next_level(self):
        """After a clear, wait through the flagpole or castle ending and the next level's intro."""
        # Leaving victory mode shows one frame of normal control before the next level is
        # loaded, so first wait for the area loader (routine 0) to start
        for _ in range(3000):
            if self.env.ram(0x000E) == 0x00 or self.game_over():
                break
            self.env.step(0)
        ok = self.env.wait_for_control(limit=2500)
        self.best_x = self.env.player()["x"]
        self.section_start = self._section()
        return ok

    # ------------------------------------------------------------------
    # Macros

    def _hold(self, buttons, frames):
        for _ in range(frames):
            if self._interrupted():
                return
            self.env.step(buttons)

    def _run_to_gap_edge(self):
        """If the nearest hazard is a gap, keep running until Mario's front reaches its edge.

        Jumping early spends the arc over solid ground, which loses distance and under
        low bricks bumps Mario's head so he drops into the gap (seen in 1-2 at x=1249).
        """
        f = self.features()
        hazards = f["hazards_ahead"]
        if not hazards or not hazards[0]["what"].startswith("gap") or hazards[0]["tiles_ahead"] > 3:
            return
        p = self.env.player()
        gap_px = ((p["x"] + 8) // 16 + hazards[0]["tiles_ahead"]) * 16
        for _ in range(40):
            if self._interrupted() or self.env.player()["state"] != 0:
                return
            # Mario is 16px wide; jump when his front is within a few pixels of the edge
            q = self.env.player()
            if gap_px - (q["x"] + 16) <= self.GAP_EDGE_PX:
                return
            # The gap is measured from the next column, so when Mario's own column is already
            # over it (4-4's first lava pillar) the ground under his front foot has ended: jump now
            if not is_solid(self.env.tile((q["x"] + 12) // 16, mario_row(q["y"]) + 1)):
                return
            self.env.step(RIGHT | B)

    GAP_EDGE_PX = 0   # in 1-2 trials, jumping from 6px past the edge to 5px before it all cleared

    def _release_a(self, buttons):
        """A jump needs a fresh A press, so release A for a frame, but only if it is held now.

        Always spending that frame let Mario's momentum carry him off a ledge edge before
        the jump started (4-4's first lava pillar), so every jump from there failed.
        """
        if self.env.inputs and self.env.inputs[-1] & A:
            self.env.step(buttons)

    def _jump(self, direction, hold_a):
        if direction & RIGHT:
            self._run_to_gap_edge()
        self._release_a(direction)
        self._hold(direction | A, hold_a)
        # Keep steering until Mario lands
        for _ in range(90):
            if self._interrupted() or self.env.player()["state"] == 0:
                break
            self.env.step(direction)

    def act(self, macro):
        """Run a macro. Returns an event string: 'ok', 'pipe', 'died', 'finished' or 'game_over'."""
        self._perform(macro)
        x = self.env.player()["x"]
        self.stuck = 0 if x > self.best_x + 8 else self.stuck + 1
        self.best_x = max(self.best_x, x)

        if self.level_finished():
            return "finished"
        if self.dying():
            self.deaths += 1
            # Let the death animation and the life-lost screen play, then wait for the respawn
            for _ in range(600):
                if self.env.ram(0x000E) not in (0x06, 0x08, 0x0B) or self.game_over():
                    break
                self.env.step(0)
            if not self.env.wait_for_control(limit=900):
                return "game_over"
            return "died"
        if self.in_transition():
            # Entered a pipe: wait until Mario is controllable in the new area
            self.env.wait_for_control(limit=900)
            self.best_x = self.env.player()["x"]
            self.section_start = self._section()
            return "pipe"
        return "ok"

    # ------------------------------------------------------------------
    # Lookahead

    FOLLOW_UPS = ("RUN_RIGHT", "WAIT", "BACK_LEFT", "SHORT_HOP", "JUMP_IN_PLACE", "AMBUSH")
    # An option counts as safe only if some follow-up sequence keeps Mario alive this many
    # frames after it. A fixed number of follow-ups missed falls into pits near 1-2 x=1900,
    # which take longer than two short actions to play out.
    ESCAPE_FRAMES = 120
    # Simulated follow-ups per option. Doomed states branch widely and die late, so running
    # out of budget is treated as "no safe continuation found", not as safe.
    ESCAPE_BUDGET = 300

    def _has_escape(self, frames_left):
        """Is there a sequence of follow-ups Mario survives for `frames_left` frames?"""
        self._budget -= 1
        if self._budget < 0:
            return False
        here = self.env.save_state()
        # Jumps cannot start in the air, so there only the steering choices differ
        if self.underwater():
            follow_ups = ("SWIM_RIGHT", "SWIM_UP", "SINK", "SWIM_LEFT")
        elif self.env.player()["state"] == 0:
            # Only moves that would really be offered here: AMBUSH (offered only when an enemy
            # approaches) once counted as the escape from a gap edge in 8-1 that had none
            planning, self._planning = getattr(self, "_planning", False), True
            try:
                offered = self.available_macros()
            finally:
                self._planning = planning
            follow_ups = tuple(m for m in self.FOLLOW_UPS if m in offered)
        else:
            follow_ups = tuple(AIR_MACROS)
        try:
            for follow in follow_ups:
                self.env.load_state(here)
                start_frame = self.env.frame
                event = self._simulate(follow)[0]
                if event == "died":
                    continue
                used = self.env.frame - start_frame
                if event != "ok" or used >= frames_left or self._has_escape(frames_left - max(used, 1)):
                    return True
            return False
        finally:
            self.env.load_state(here)

    def _simulate(self, macro):
        """Run a macro on the live engine without death/respawn handling; caller restores the state."""
        p0 = self.env.player()
        self._perform(macro)
        if self.level_finished():
            return "finished", (0, 0)
        if self.dying():
            return "died", (0, 0)
        if self.in_transition():
            return "pipe", (0, 0)
        p = self.env.player()
        moved = ((p["x"] - p0["x"]) / 16, (p0["y"] - p["y"]) / 16)
        if p["x"] < p0["x"] - 128:
            return "loopback", moved   # a maze castle sent Mario back (wrong path)
        # Big or fire Mario survives a hit by shrinking (injury routine 0x0A)
        if p["status"] < p0["status"] or self.env.ram(0x000E) == 0x0A:
            return "hurt", moved
        return "ok", moved

    def preview(self, macros):
        """Predicted result of each macro, found by simulating it from a save state.

        A macro Mario survives is also checked further: if no follow-up sequence keeps
        him alive for ESCAPE_FRAMES, the spot it leaves him in is a trap.
        """
        on_frame, self.env.on_frame = self.env.on_frame, None
        start = self.env.save_state()
        predictions = {}
        try:
            self._section_before_pipe = self._section()
            for macro in macros:
                self.env.load_state(start)
                event, moved = self._simulate(macro)
                if event == "died":
                    predictions[macro] = "Mario dies."
                    continue
                if event == "pipe":
                    predictions[macro] = self._pipe_destination()
                    continue
                if event in ("finished", "loopback"):
                    predictions[macro] = {"finished": "Clears the level.",
                                          "loopback": "The castle loops Mario back (wrong path)."}[event]
                    continue
                hurt = " Mario gets hit and loses his power-up (shrinks), but survives." if event == "hurt" else ""
                # Underwater every follow-up lives long and branches widely (one preview took 7.5s
                # in 2-2), and there are no pits to fall into, so a shorter look suffices
                water = self.underwater()
                self._budget = 120 if water else self.ESCAPE_BUDGET
                if not self._has_escape(4 * SWIM_FRAMES if water else self.ESCAPE_FRAMES):
                    predictions[macro] = "Mario survives it, but no way to stay alive afterwards was found (a trap)."
                else:
                    dx, up = moved
                    rise = f", {abs(up):.1f} tiles {'up' if up > 0 else 'down'}" if abs(up) >= 0.5 else ""
                    predictions[macro] = (f"Mario moves {dx:+.1f} tiles{rise}.{hurt}" if hurt
                                          else f"Safe; Mario moves {dx:+.1f} tiles{rise}.")
        finally:
            self.env.load_state(start)
            self.env.on_frame = on_frame
        return predictions

    def _swim(self, macro):
        direction, strokes = WATER_INPUTS[macro]
        for frame in range(SWIM_FRAMES):
            if self._interrupted():
                return
            self.env.step(direction | (A if frame in strokes else 0))

    def _perform(self, macro):
        if macro in WATER_INPUTS:
            self._swim(macro)
            return
        if macro == "RUN_RIGHT":
            self._hold(RIGHT | B, RUN_FRAMES)
        elif macro == "WALK_RIGHT":
            self._hold(RIGHT, 10)
        elif macro == "SHORT_HOP":
            self._jump(RIGHT | B, 6)
        elif macro == "HIGH_JUMP":
            self._jump(RIGHT | B, 30)
        elif macro == "JUMP_IN_PLACE":
            self._jump(0, 30)
        elif macro == "WAIT":
            self._hold(0, 10)
        elif macro == "BACK_LEFT":
            self._hold(LEFT, 10)
        elif macro == "DROP_DOWN":
            self._drop_down()
        elif macro == "STOMP":
            self._stomp()
        elif macro == "AMBUSH":
            self._ambush()
        elif macro == "SPRING_JUMP":
            self._spring_jump()
        elif macro == "ENTER_PIPE":
            self._enter_pipe()
        elif macro == "PIPE_DOWN":
            self._pipe_down()
        elif macro == "BOARD_PLATFORM":
            self._board_platform()
        elif macro == "ROUTE_AHEAD":
            self._follow_route()
        else:
            raise ValueError(f"Unknown macro {macro}")

    PIPE_SEARCH_DEPTH = 6   # 2-2's underwater exit needed 4 moves from just above it

    def _path_to_pipe(self):
        """Shortest sequence of basic moves that enters a sideways exit pipe within 4 tiles, or None.

        Entering can take several moves (in 2-2 Mario must back off the opening, sink to its
        height and push right), which the one-move lookahead cannot see. Cached per frame.
        """
        if getattr(self, "_pipe_cache", (None,))[0] == self.env.frame:
            return self._pipe_cache[1]
        path = None
        entrance = self.features()["sideways_pipe_entrance_ahead"]
        if entrance and entrance["tiles_ahead"] <= 4:
            moves = tuple(WATER_MACROS) if self.underwater() else ("RUN_RIGHT", "WALK_RIGHT", "BACK_LEFT", "WAIT", "SHORT_HOP")
            on_frame, self.env.on_frame = self.env.on_frame, None
            start = self.env.save_state()
            frontier, seen = [([], start)], set()
            try:
                for _ in range(self.PIPE_SEARCH_DEPTH):
                    next_frontier = []
                    for route, state in frontier:
                        for move in moves:
                            self.env.load_state(state)
                            event = self._simulate(move)[0]
                            if event == "pipe":
                                path = route + [move]
                                break
                            p = self.env.player()
                            key = (p["x"] // 4, p["y"] // 4)
                            if event == "ok" and key not in seen:
                                seen.add(key)
                                next_frontier.append((route + [move], self.env.save_state()))
                        if path:
                            break
                    if path:
                        break
                    frontier = next_frontier
            finally:
                self.env.load_state(start)
                self.env.on_frame = on_frame
        self._pipe_cache = (self.env.frame, path)
        return path

    def _on_pipe_top(self):
        p = self.env.player()
        if p["state"] != 0:
            return False
        row = mario_row(p["y"]) + 1
        return any(0x10 <= self.env.tile((p["x"] + dx) // 16, row) <= 0x13 for dx in (4, 12))

    def _pipe_down(self):
        for _ in range(40):
            if self._interrupted():
                return
            self.env.step(DOWN)

    def _enter_pipe(self):
        for move in self._path_to_pipe() or []:
            if self._interrupted():
                return
            self._perform(move)

    # Searched multi-move route, offered when Mario is stuck. Single-move previews cannot see
    # plans like "back off, jump up onto the treetop above, then onto the lift" (3-3), or
    # climbing onto a maze castle's required path (7-4).
    ROUTE_DEPTH = 6
    ROUTE_BEAM = 12
    ROUTE_STUCK_AFTER = 3
    PLANNING_EXCLUDED = ("ROUTE_AHEAD", "ENTER_PIPE", "AMBUSH", "SPRING_JUMP")

    def _plan_route(self):
        """Best safe sequence of up to ROUTE_DEPTH moves: furthest right, or onto a pending maze path."""
        if getattr(self, "_route_cache", (None,))[0] == self.env.frame:
            return self._route_cache[1]
        # In a maze castle aim at passing every check within MAZE_PLAN_TILES: each one crossed on
        # the right path scores 8192, crossing one on the wrong path is discarded, and standing
        # on the path of the next pending check counts as partial progress. Looking at one check
        # at a time let Mario drop off the middle path right after passing it in 7-4, though
        # the next check 16 columns later needed the upper path.
        checks = self._pending_maze_checks() if self._maze_active() else []
        world7 = self.env.ram(0x075F) == 6
        correct0 = self.env.ram(0x06D9)   # MultiLoopCorrectCntr (world 7's three-part checks)
        x0 = self.env.player()["x"]

        def score(event, offset=0):
            p = self.env.player()
            bonus = 0
            if checks:
                column = self._render_column()
                crossed = sum(1 for check_column, _ in checks if column >= check_column)
                if crossed and world7:
                    # World 7 counts correct passes and only loops back after the third check
                    # of a group (a wrong group is already filtered out as a loopback); both
                    # counters reset to 0 when a group is completed
                    group_done = self.env.ram(0x06DA) == 0
                    gained = self.env.ram(0x06D9) - correct0
                    if not group_done and gained < crossed:
                        return None
                bonus = 8192 * crossed
                if crossed < len(checks):
                    _, next_y = checks[crossed]
                    if p["y"] == next_y and p["state"] == 0:
                        bonus += 4096
            target = self._exit_pipe_target()
            if target is not None and event == "ok":
                # Closer to standing on 8-4's exit pipe is better (it may be up a ledge)
                tx, top_row = target
                distance = abs(p["x"] - (tx + 6)) + 16 * abs(mario_row(p["y"]) - (top_row - 1))
                bonus += max(0, 2048 - 8 * distance)
            return (1 << 16 if event in ("pipe", "finished") else 0) + bonus + p["x"] + offset - x0

        on_frame, self.env.on_frame = self.env.on_frame, None
        start = self.env.save_state()
        self._planning = True
        best, first_step_best = None, None
        try:
            beam = [([], start, 0)]
            for depth in range(self.ROUTE_DEPTH):
                candidates = {}
                for path, state, offset in beam:
                    self.env.load_state(state)
                    moves = [m for m in self.available_macros() if m not in self.PLANNING_EXCLUDED]
                    for move in moves:
                        self.env.load_state(state)
                        self._section_before_pipe = self._section()
                        x_before = self.env.player()["x"]
                        event = self._simulate(move)[0]
                        move_offset = offset
                        if event == "loopback" and self.env.ram(0x075F) == 7:
                            # 8-4's loops repeat an identical stretch, leaving Mario beside the
                            # same pipes, so they are not a failure; only the right pipe leads on.
                            # Score the state by its equivalent position before the loop.
                            event = "ok"
                            move_offset += x_before - self.env.player()["x"]
                        if event in ("died", "loopback"):
                            continue
                        # A pipe only counts if it leads somewhere new; in 8-4 most lead back
                        if event == "pipe" and "no progress" in self._pipe_destination():
                            continue
                        p = self.env.player()
                        key = ((p["x"] + move_offset) // 4, p["y"] // 4, p["state"])
                        value = score(event, move_offset)
                        if value is None:
                            continue   # crossed a maze check on the wrong path
                        if key not in candidates or value > candidates[key][2]:
                            candidates[key] = (path + [move], self.env.save_state(), value, event, p["state"], move_offset)
                ranked = sorted(candidates.values(), key=lambda c: -c[2])
                if depth == 0 and ranked:
                    first_step_best = ranked[0][2]
                for path, state, value, event, _, _ in ranked[:3]:
                    if best is not None and value <= best[1]:
                        break
                    self.env.load_state(state)
                    self._budget = 150
                    if event in ("pipe", "finished") or self._has_escape(self.ESCAPE_FRAMES):
                        best = (path, value)
                        break
                # Keep mostly states where Mario stands on something: ranking by x alone fills the
                # beam with falls into a gap that look like progress for a few frames (3-3)
                grounded = [c for c in ranked if c[3] == "ok" and c[4] == 0]
                airborne = [c for c in ranked if c[3] == "ok" and c[4] != 0]
                keep = grounded[:self.ROUTE_BEAM] + airborne[:self.ROUTE_BEAM // 3]
                beam = [(path, state, offset) for path, state, value, event, grounded_state, offset in keep]
        finally:
            self._planning = False
            self.env.load_state(start)
            self.env.on_frame = on_frame
        # Only worth offering if clearly better than any single move
        if best and (first_step_best is None or best[1] - first_step_best >= 24 or best[1] >= 4096):
            result = best
        else:
            result = None
        self._route_cache = (self.env.frame, result)
        return result

    def _follow_route(self):
        route = self._plan_route()
        for move in route[0] if route else []:
            if self._interrupted():
                return
            self._perform(move)

    def _maze_off_path(self):
        maze = self.maze_checkpoint()
        return bool(maze and not maze["would_pass_now"] and maze["tiles_of_scrolling_until_check"] <= MAZE_PLAN_TILES)

    def _section(self):
        """((area pointer, area type), Mario x) right now; used to recognise pipes that lead back.

        The area type is part of the key because 2-2's underwater level and its outdoor exit
        share an area pointer value; without it the exit pipe looked like it led back.
        """
        return (self.env.ram(0x0750), self.env.ram(0x074E)), self.env.player()["x"]

    def _pipe_destination(self):
        """Called in a simulation just after Mario entered a pipe: where does it lead?

        In 8-4 the right pipes lead on and the others send Mario back to the start of the
        section (the game data has no route to give, so the engine is asked instead).
        """
        here_area, here_x = getattr(self, "_section_before_pipe", (None, None))
        self.env.wait_for_control(limit=900)
        area, x = self._section()
        start_area, start_x = getattr(self, "section_start", (None, None))
        if self.level_finished():
            return "Enters the pipe, which leads to the end of the level."
        if area == start_area and abs(x - start_x) < 64:
            return f"Enters the pipe, but it leads back to where this section began (x={start_x}): no progress."
        if area == here_area and x < here_x:
            return f"Enters the pipe, but it leads back to x={x} in this same area: no progress."
        return f"Enters the pipe and comes out somewhere new ({self.env.status()['area']} area, x={x})."

    def _with_pipe_route(self, macros):
        # Also search when a maze check is coming and Mario is on the wrong path: there he keeps
        # moving forward, so he never looks stuck (4-4 and 7-4 looped back that way)
        if not getattr(self, "_planning", False) and (self.stuck >= self.ROUTE_STUCK_AFTER or self._maze_active()
                                                         or self._exit_pipe_target() is not None):
            route = self._plan_route()
            if route:
                path, value = route
                if 8192 <= value < 1 << 16:
                    passed = value // 8192
                    goal = f"past the next {passed} maze check{'s' if passed > 1 else ''} on the required paths"
                elif 4096 <= value < 8192:
                    goal = "onto the path the maze castle requires"
                else:
                    goal = f"{(value % 4096) / 16:+.1f} tiles further"
                reason = ("maze checks are coming up" if self._maze_active()
                          else f"Mario has not made progress for {self.stuck} decisions")
                macros["ROUTE_AHEAD"] = (f"Follow a searched route of {len(path)} moves ({', '.join(path)}) that safely gets Mario"
                                         f" {goal}. Offered because {reason}.")
        if self._on_pipe_top():
            macros["PIPE_DOWN"] = ("Press down while standing on this pipe. Some pipes can be entered and lead elsewhere"
                                   " (in 8-4 they are the way forward); the prediction shows whether this one can.")
        path = self._path_to_pipe()
        if path:
            macros["ENTER_PIPE"] = (f"Follow a found route of {len(path)} moves ({', '.join(path)}) into the sideways pipe"
                                    " opening, the level exit.")
        return macros

    def available_macros(self):
        """Only the actions Mario can actually perform right now."""
        if self.underwater():
            return self._with_pipe_route(dict(WATER_MACROS))
        if self.env.player()["state"] != 0:
            return AIR_MACROS
        f = self.features()
        macros = dict(MACROS)
        headroom = min(f["mario"]["headroom_tiles"], f["mario"]["headroom_ahead_tiles"])
        if headroom < 4:
            macros["HIGH_JUMP"] += (f" WARNING: only {headroom} tiles of headroom here, so Mario will bump his head"
                                    " and fall short.")
        if headroom < 3:
            macros["SHORT_HOP"] += f" WARNING: only {headroom} tiles of headroom ahead; even a hop may clip the ceiling."
        plants = [e for e in f["enemies"]
                  if e["type"] == "piranha plant" and -1 <= e["tiles_ahead"] <= 4 and e["tiles_above"] >= 0]
        if plants:
            distance = plants[0]["tiles_ahead"]
            warning = (f" WARNING: a piranha plant is out of its pipe {distance} tiles ahead;"
                       " moving toward it now kills Mario. Wait 2 or more tiles away until it sinks.")
            for name in ("RUN_RIGHT", "WALK_RIGHT", "SHORT_HOP", "HIGH_JUMP"):
                macros[name] += warning
            if distance < 2:
                macros["WAIT"] += " WARNING: Mario is touching distance from an out piranha plant; BACK_LEFT first."
        lift = self._board_target()
        if lift:
            macros["BOARD_PLATFORM"] = (f"Jump and steer to land on the moving platform {lift['tiles_ahead']:.1f} tiles ahead"
                                        f" and {lift['tiles_above']:+d} tiles up, following it as it moves."
                                        " The prediction shows whether it can be reached right now; if not, wait for it to come closer.")
        maze = f["maze_checkpoint"]
        if maze and not maze["would_pass_now"] and maze["tiles_of_scrolling_until_check"] <= MAZE_PLAN_TILES:
            warning = (f" WARNING: the maze check in {maze['tiles_of_scrolling_until_check']} tiles requires the {maze['required']};"
                       f" Mario is on row {maze['mario_row']}, so moving on this way makes the castle loop back."
                       " Get onto the required path first.")
            for name in ("RUN_RIGHT", "WALK_RIGHT"):
                macros[name] += warning
        elif maze and maze["would_pass_now"] and maze["tiles_of_scrolling_until_check"] <= 4:
            # On the right path just before the check: leaving the ground or the path now fails it
            warning = (f" WARNING: Mario is on the path the maze check {maze['tiles_of_scrolling_until_check']} tiles ahead"
                       " requires and must be standing on it when the check happens; jumping or dropping off now"
                       " makes the castle loop back.")
            for name in ("SHORT_HOP", "HIGH_JUMP", "JUMP_IN_PLACE", "DROP_DOWN", "STOMP", "AMBUSH"):
                if name in macros:
                    macros[name] += warning
        spring = self._springboard()
        if spring:
            dx = (spring["x"] - self.env.player()["x"]) / 16
            side = f"{dx:.1f} tiles ahead" if dx >= 0 else f"{-dx:.1f} tiles behind"
            macros["SPRING_JUMP"] = (f"Get on the springboard ({side}) and bounce off it with a well-timed A press,"
                                     " launching Mario far higher than any normal jump (over walls too tall to jump), then steer right.")
        approaching = self._approaching_enemy()
        if approaching:
            side = "ahead" if approaching["dx"] > 0 else "behind Mario"
            macros["AMBUSH"] = (f"Stand still, let the {approaching['name']} ({abs(approaching['dx']) / 16:.1f} tiles {side}) walk up,"
                                " then jump straight up as it arrives so it is stomped or passes underneath."
                                " Best when the space over the enemy has a low ceiling, or when it comes from behind.")
            if approaching["dx"] < 0 and approaching["dx"] > -3 * 16:
                for name in ("BACK_LEFT", "WAIT"):
                    macros[name] += f" WARNING: a {approaching['name']} is coming from behind, {-approaching['dx'] / 16:.1f} tiles away."
        target = self._stomp_target(f)
        # The stomp hop rises about 2.5 tiles; under a lower ceiling it clips blocks and drops Mario beside the enemy
        if target and f["mario"]["headroom_ahead_tiles"] >= 3:
            macros["STOMP"] = (f"Jump and steer to land on top of the {target['type']} {target['tiles_ahead']} tiles ahead,"
                               " defeating it. Safer than hopping over when more enemies follow behind it.")
        drop = f["drop_down_to_lower_floor"]
        if drop:
            side, tiles = self._drop_side(drop)
            macros["DROP_DOWN"] = (f"Walk {tiles} tiles {side} to the edge of this raised ledge and drop to the lower floor. "
                                   "Use when the way forward on this level is blocked.")
        return self._with_pipe_route(macros)

    # Best of a 5x4 grid over 8 start points around 1-1 x=1758 and 1-2 x=938: 7/8 survived.
    # Neighbouring settings scored 1-6/8, so this timing is sensitive.
    AMBUSH_TRIGGER_PX = 24
    AMBUSH_HOLD_A = 16

    def _approaching_enemy(self):
        """Nearest walking enemy on Mario's level heading toward him, within 6 tiles on either side."""
        p = self.env.player()
        best = None
        for e in self.env.enemies():
            if e["name"] == "piranha plant" or abs(e["y"] - 8 - p["y"]) >= 20:
                continue
            dx = e["x"] - p["x"]
            toward = (dx > 0 and e["x_speed"] < 0) or (dx < 0 and e["x_speed"] > 0)
            if toward and abs(dx) <= 6 * 16 and (best is None or abs(dx) < abs(best["dx"])):
                best = {**e, "dx": dx}
        return best

    def _ambush(self):
        # Stand still and let the enemy come; jumping from here avoids low ceilings over the enemy
        for _ in range(240):
            if self._interrupted():
                return
            e = self._approaching_enemy()
            if e is None or abs(e["dx"]) <= self.AMBUSH_TRIGGER_PX:
                break
            self.env.step(0)
        self._release_a(0)
        self._hold(A, self.AMBUSH_HOLD_A)
        for _ in range(90):
            if self._interrupted() or self.env.player()["state"] == 0:
                break
            self.env.step(0)

    SPRING_REACH_PX = 4 * 16
    SPRING_STEER_AFTER = 30   # frames; from 2-1's spring, steering at 30 landed past the wall, at 50 on top of it

    def _springboard(self):
        p = self.env.player()
        springs = [s for s in self.env.springboards() if abs(s["x"] - p["x"]) <= self.SPRING_REACH_PX]
        return min(springs, key=lambda s: abs(s["x"] - p["x"])) if springs else None

    def _spring_jump(self):
        spring = self._springboard()
        if not spring:
            return
        toward = LEFT if spring["x"] < self.env.player()["x"] else RIGHT
        # Walk up next to the spring
        for _ in range(90):
            if self._interrupted() or abs(spring["x"] - self.env.player()["x"]) <= 20:
                break
            self.env.step(toward)
        # Hop onto it, then keep pressing A afresh while it compresses: only a new press
        # gives the big bounce (holding A from the hop does not)
        self.env.step(0)
        for frame in range(300):
            if self._interrupted():
                return
            if frame > 80 and self.env.player()["state"] == 0:
                break
            buttons = 0
            if frame < 8:
                buttons |= A
                if abs(spring["x"] - self.env.player()["x"]) > 4:
                    buttons |= toward
            elif frame % 2 == 0:
                buttons |= A
            if frame >= self.SPRING_STEER_AFTER:
                buttons |= RIGHT
            self.env.step(buttons)

    def _board_target(self):
        """Nearest moving platform Mario could jump onto: 1-7 tiles ahead, at most 4 tiles up or 3 down."""
        p = self.env.player()
        best = None
        for o in self.env.platforms():
            dx = (o["x"] + 16 - (p["x"] + 8)) / 16   # platform centre (lifts are about 3 tiles wide) vs Mario's
            up = mario_row(p["y"]) - mario_row(o["y"])
            if 0.5 <= dx <= 7 and -3 <= up <= 4 and (best is None or dx < best["tiles_ahead"]):
                best = {"tiles_ahead": dx, "tiles_above": up}
        return best

    def _board_platform(self):
        start = self.env.player()
        target = self._board_target()
        if not target:
            return
        # Follow whichever platform is nearest the predicted landing spot each frame
        def platform_centre():
            p = self.env.player()
            xs = [o["x"] + 16 for o in self.env.platforms() if o["x"] + 48 >= p["x"]]
            return min(xs, key=lambda x: abs(x - (p["x"] + 8))) if xs else None

        hold = 30 if target["tiles_above"] >= 1 else 12   # higher platforms need a fuller jump
        self._release_a(B)
        for frame in range(120):
            if self._interrupted():
                return
            if frame > 2 and self.env.player()["state"] == 0:
                break
            buttons = B | (A if frame < hold else 0)
            centre = platform_centre()
            mx = self.env.player()["x"] + 8
            if centre is None or mx < centre - 6:
                buttons |= RIGHT
            elif mx > centre + 6:
                buttons |= LEFT
            self.env.step(buttons)

    STOMPABLE = ("goomba", "koopa", "paratroopa", "buzzy beetle")
    STOMP_START_PX = 56   # 48-64 squashed 1-1's first goomba in offline trials
    STOMP_HOLD_A = 6

    def _stomp_target(self, f):
        candidates = [e for e in f["enemies"]
                      if 1 <= e["tiles_ahead"] <= 5 and abs(e["tiles_above"]) <= 1
                      and any(name in e["type"] for name in self.STOMPABLE)]
        return min(candidates, key=lambda e: e["tiles_ahead"]) if candidates else None

    def _stomp(self):
        f = self.features()
        if not self._stomp_target(f):
            return
        p = self.env.player()
        # Track the nearest stompable enemy ahead by its slot position each frame
        def target_x():
            xs = [e["x"] for e in self.env.enemies()
                  if any(n in e["name"] for n in self.STOMPABLE) and e["x"] >= self.env.player()["x"] - 8]
            return min(xs) if xs else None

        # Approach until the enemy is close enough for a low hop to come down on it
        for _ in range(60):
            if self._interrupted():
                return
            tx = target_x()
            if tx is None or tx - self.env.player()["x"] <= self.STOMP_START_PX:
                break
            self.env.step(RIGHT | B)

        self._release_a(B)
        for frame in range(90):
            if self._interrupted():
                return
            if frame > 2 and self.env.player()["state"] == 0:
                break   # landed (or bounced off the enemy and landed)
            buttons = B | (A if frame < self.STOMP_HOLD_A else 0)
            tx = target_x()
            mx = self.env.player()["x"]
            if tx is not None:
                if mx < tx - 2:
                    buttons |= RIGHT
                elif mx > tx + 2:
                    buttons |= LEFT
            else:
                buttons |= RIGHT
            self.env.step(buttons)

    @staticmethod
    def _drop_side(drop):
        # Prefer dropping forward (right) when both edges exist
        if drop["right_tiles"]:
            return "right", drop["right_tiles"]
        return "left", drop["left_tiles"]

    def _drop_down(self):
        drop = self.features()["drop_down_to_lower_floor"]
        if not drop:
            return
        side, _ = self._drop_side(drop)
        direction = RIGHT if side == "right" else LEFT
        # Walk until Mario leaves the ledge, then keep drifting the same way briefly so he clears the edge
        for _ in range(120):
            if self._interrupted() or self.env.player()["state"] != 0:
                break
            self.env.step(direction)
        self._hold(direction, 6)
        for _ in range(90):
            if self._interrupted() or self.env.player()["state"] == 0:
                break
            self.env.step(0)

    # ------------------------------------------------------------------
    # Observation

    def features(self):
        """Computed facts about the next few tiles, relative to Mario."""
        env = self.env
        p = env.player()
        col = (p["x"] + 8) // 16
        row = mario_row(p["y"])

        # Gaps and walls are measured from the row Mario's feet are in, so they
        # stay correct when he stands on stairs or pipes
        def has_floor(c):
            return any(is_solid(env.tile(c, r)) for r in range(row + 1, 13))

        gap = None
        wall = None
        pipe_entrance = None
        # Nearest sideways pipe opening ahead at any height. Overground it is at Mario's
        # level; underwater (2-2) it is a notch in a wall that he has to swim into.
        for dx in range(0, 11):
            bottoms = [r for r in range(13) if env.tile(col + dx, r) in SIDE_PIPE_MOUTH_BOTTOM]
            if bottoms:
                pipe_entrance = {"tiles_ahead": dx, "tiles_above_mario": row - bottoms[0]}
                break
        for dx in range(1, 11):
            c = col + dx
            if wall is None and env.tile(c, row) in SIDE_PIPE_MOUTH:
                break   # the opening itself is not a wall to jump over
            if gap is None and not has_floor(c) and not is_solid(env.tile(c, row)):
                width = 1
                while width < 8 and not has_floor(c + width):
                    width += 1
                gap = {"tiles_ahead": dx, "width_tiles": width}
            if wall is None and is_solid(env.tile(c, row)):
                # Solid tiles Mario would walk into, counted up from his feet
                height = 0
                r = row
                while r >= 0 and is_solid(env.tile(c, r)):
                    height += 1
                    r -= 1
                wall = {"tiles_ahead": dx, "height_tiles": height, "reaches_ceiling": r < 0}

        # When Mario stands on a raised ledge, the nearest edge on each side where he can drop to a lower floor
        def drop_point(direction):
            for dx in range(1, 9):
                c = col + direction * dx
                if is_solid(env.tile(c, row)):
                    return None   # a wall is in the way
                if not is_solid(env.tile(c, row + 1)):
                    lower_floor = any(is_solid(env.tile(c, r)) for r in range(row + 2, 13))
                    return dx if lower_floor else None
            return None

        def headroom(c):
            """Empty tiles above Mario's head in column c before a block or the ceiling."""
            height = 0
            r = row - 1 - (1 if p["status"] else 0)   # big Mario is two tiles tall
            while r >= 0 and not is_solid(env.tile(c, r)):
                height += 1
                r -= 1
            return height

        drop_down = None
        if row + 1 < GROUND_ROWS[0]:
            left, right = drop_point(-1), drop_point(1)
            if left or right:
                drop_down = {"left_tiles": left, "right_tiles": right}

        def piranha_out(e):
            """A piranha plant is harmless while sunk to its pipe's top edge (24px stroke)."""
            c = (e["x"] + 8) // 16
            # Search from above the plant's highest point so a sunk plant does not find its own pipe body
            for r in range(mario_row(max(e["y"] - 24, 16)), 13):
                if is_solid(env.tile(c, r)):
                    # Enemy y runs 8px below Mario's; any part above the pipe top counts as out
                    return e["y"] - 8 < 16 + 16 * r
            return True

        enemies = []
        for e in env.enemies():
            if e["name"] == "piranha plant" and not piranha_out(e):
                continue
            dx = (e["x"] - p["x"]) / 16
            if -4 <= dx <= 12:
                enemies.append({
                    "type": e["name"],
                    "tiles_ahead": round(dx, 1),
                    "tiles_above": mario_row(p["y"]) - mario_row(e["y"]),
                    "moving": "left" if e["x_speed"] < 0 else "right" if e["x_speed"] > 0 else "still",
                    "closing_speed": e["x_speed"] / 16,   # pixels per frame; internal, removed below
                })
        enemies.sort(key=lambda e: abs(e["tiles_ahead"]))

        # How many RUN_RIGHT steps until Mario reaches each hazard, assuming he keeps running
        mario_speed = max(abs(p["x_speed"]) / 16, 1.5)

        def steps_until(distance_px, closing_px_per_frame=0.0):
            speed = mario_speed + closing_px_per_frame
            if distance_px <= 0:
                return 0
            return round(distance_px / speed / RUN_FRAMES, 1)

        hazards = []
        if gap:
            hazards.append({"what": f"gap {gap['width_tiles']} tiles wide", "tiles_ahead": gap["tiles_ahead"],
                            "run_steps_until_reached": steps_until(gap["tiles_ahead"] * 16 - 8)})
        if wall:
            what = ("wall reaching the ceiling (cannot be jumped over)" if wall["reaches_ceiling"]
                    else f"wall/pipe {wall['height_tiles']} tiles tall")
            hazards.append({"what": what, "tiles_ahead": wall["tiles_ahead"],
                            "run_steps_until_reached": steps_until(wall["tiles_ahead"] * 16 - 16)})
        def enemy_hazard(what, e):
            closing = max(-e["closing_speed"], 0)
            return {"what": what, "tiles_ahead": e["tiles_ahead"],
                    "run_steps_until_reached": steps_until(e["tiles_ahead"] * 16 - 12, closing)}

        # Enemies on Mario's level, with closely spaced ones merged so a jump can clear the whole group
        level_enemies = sorted((e for e in enemies if e["tiles_ahead"] > 0 and abs(e["tiles_above"]) <= 1),
                               key=lambda e: e["tiles_ahead"])
        groups = []
        for e in level_enemies:
            if groups and e["tiles_ahead"] - groups[-1][-1]["tiles_ahead"] <= 2.5:
                groups[-1].append(e)
            else:
                groups.append([e])
        for group in groups:
            first = group[0]
            if len(group) == 1 and first["type"] == "piranha plant":
                what = "piranha plant out of a pipe at Mario's level"
            elif len(group) == 1:
                what = f"{first['type']} on Mario's level, moving {first['moving']}"
            else:
                span = round(group[-1]["tiles_ahead"] - first["tiles_ahead"] + 1, 1)
                types = ", ".join(sorted({e["type"] for e in group}))
                what = f"group of {len(group)} enemies ({types}) on Mario's level spanning {span} tiles, moving {first['moving']}"
            hazards.append(enemy_hazard(what, first))

        for e in enemies:
            if -1 <= e["tiles_ahead"] <= 6 and 2 <= e["tiles_above"] <= 4:
                # Above Mario's path: piranha plants on pipes, enemies on ledges that may walk off and drop down
                if e["type"] == "piranha plant":
                    what = f"piranha plant out of its pipe, {e['tiles_above']} tiles above Mario's feet"
                else:
                    what = f"{e['type']} on a ledge {e['tiles_above']} tiles above Mario (may walk off and drop down)"
                hazards.append({**enemy_hazard(what, e), "overhead": True})
            elif -1 <= e["tiles_ahead"] <= 6 and e["tiles_above"] < -1:
                # An enemy on a lower level where Mario may drop or land, e.g. when he is on a platform
                hazards.append(enemy_hazard(f"{e['type']} {-e['tiles_above']} tiles below Mario, moving {e['moving']}", e))
        for e in enemies:
            del e["closing_speed"]
        hazards.sort(key=lambda h: h["run_steps_until_reached"])
        for h in hazards:
            steps = h["run_steps_until_reached"]
            if h.pop("overhead", False):
                # Not something to jump over, so no jump-timing label
                h["timing"] = "overhead soon" if steps <= 1.6 else "far"
            else:
                h["timing"] = "very close" if steps <= 0.5 else "in jump range" if steps <= 1.6 else "far"

        platforms = []
        for o in env.platforms():
            dx = (o["x"] - p["x"]) / 16
            if -4 <= dx <= 12:
                platforms.append({
                    "tiles_ahead": round(dx, 1),
                    "tiles_above": mario_row(p["y"]) - mario_row(o["y"]),
                })

        state_names = {0: "on ground", 1: "jumping", 2: "falling", 3: "climbing"}
        return {
            "level": self.level_name(),
            "area": env.status()["area"],
            "mario": {
                "size": ["small", "big", "fire"][min(p["status"], 2)],
                "state": ("swimming" if self.underwater() and p["state"] != 0
                          else state_names.get(p["state"], "unknown")),
                "speed": "fast" if abs(p["x_speed"]) > 20 else "slow" if p["x_speed"] else "stopped",
                "row": row,
                "headroom_tiles": headroom(col),
                # Columns blocked at Mario's level are walls (reported separately), not ceilings
                "headroom_ahead_tiles": min([headroom(col + dx) for dx in range(1, 4)
                                             if not is_solid(env.tile(col + dx, row))] or [headroom(col)]),
            },
            "hazards_ahead": hazards,
            "next_gap": gap,
            "next_wall": wall,
            "sideways_pipe_entrance_ahead": pipe_entrance,
            "maze_checkpoint": self.maze_checkpoint(),
            "exit_pipe": self._exit_pipe_info(),
            "springboard": next(({"tiles_ahead": round((s["x"] - p["x"]) / 16, 1)} for s in env.springboards()
                                 if -4 <= (s["x"] - p["x"]) / 16 <= 12), None),
            "drop_down_to_lower_floor": drop_down,
            "time_left": env.status()["timer"],
            "enemies": enemies,
            "moving_platforms": platforms,
        }

    def grid(self):
        """ASCII view: 16 columns from 2 tiles behind Mario, rows 1..12 (row 1 shows underground ceilings)."""
        env = self.env
        p = env.player()
        col = (p["x"] + 8) // 16
        row = mario_row(p["y"])
        enemy_cells = {((e["x"] + 8) // 16, mario_row(e["y"])) for e in env.enemies()}
        # Lifts are about 3 tiles wide, drawn from their left edge
        platform_cells = {(o["x"] // 16 + i, mario_row(o["y"])) for o in env.platforms() for i in range(3)}
        lines = []
        for r in range(1, 13):
            line = ""
            for c in range(col - 2, col + 14):
                t = env.tile(c, r)
                if c == col and r == row:
                    line += "M"
                elif (c, r) in enemy_cells:
                    line += "E"
                elif (c, r) in platform_cells:
                    line += "="
                elif t in (0xC0, 0xC1):
                    line += "?"
                elif t in SIDE_PIPE_MOUTH:
                    line += "D"
                elif t in HIDDEN_BLOCKS:
                    line += "H"
                elif t in SPRINGBOARD_TILES:
                    line += "J"
                elif 0x10 <= t <= 0x21:
                    line += "P"
                elif t in PASSABLE_TILES:
                    line += "o"
                elif is_solid(t):
                    line += "#"
                else:
                    line += "."
            lines.append(line)
        return "\n".join(lines)
