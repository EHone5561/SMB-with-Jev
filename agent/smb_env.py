"""Frame-steppable Super Mario Bros. environment on top of smbc_agent.dll."""

import ctypes
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "SuperMarioBros-C" / "build"
ROM = BUILD / "Super Mario Bros. (JU) (PRG0) [!].nes"
CONF = Path(__file__).resolve().parent / "agent.conf"

# Controller bits (bit i = ControllerButton i in the C++ engine)
A, B, SELECT, START, UP, DOWN, LEFT, RIGHT = (1 << i for i in range(8))

# RAM addresses (from the SMB disassembly)
OPER_MODE = 0x0770          # 0 title, 1 game, 2 victory, 3 game over
ENGINE_ROUTINE = 0x000E     # 0x08 normal control, 0x0B dying, 0x06 lose life, 0x04/0x05 flagpole/end
PLAYER_STATE = 0x001D       # 0 ground, 1 jumping, 2 falling, 3 climbing
PLAYER_PAGE = 0x006D
PLAYER_X = 0x0086
PLAYER_Y = 0x00CE
PLAYER_Y_HIGH = 0x00B5      # >1 means below the screen (fell into a pit)
PLAYER_X_SPEED = 0x0057
PLAYER_Y_SPEED = 0x009F
PLAYER_STATUS = 0x0756      # 0 small, 1 big, 2 fire
LIVES = 0x075A
WORLD = 0x075F
LEVEL = 0x075C
TIMER = 0x07F8              # three BCD-ish digits
ENEMY_FLAG = 0x000F         # 5 enemy slots follow each of these
ENEMY_ID = 0x0016
ENEMY_PAGE = 0x006E
ENEMY_X = 0x0087
ENEMY_Y = 0x00CF
ENEMY_Y_HIGH = 0x00B6
ENEMY_X_SPEED = 0x0058
BLOCK_BUFFER = 0x0500       # two 16x13 metatile pages: 0x500 and 0x5D0

AREA_TYPE = 0x074E          # 0 water, 1 overground, 2 underground, 3 castle

# Enemy slots also hold non-enemy objects
PLATFORM_IDS = set(range(0x24, 0x2D))           # lifts and balance platforms
HARMLESS_IDS = {0x2E, 0x2F, 0x30, 0x31, 0x32, 0x35}  # power-up, vine, flags, springboard, toad
SPRINGBOARD_ID = 0x32

ENEMY_NAMES = {
    0x00: "green koopa", 0x01: "red koopa", 0x02: "buzzy beetle", 0x03: "red koopa",
    0x05: "hammer bro", 0x06: "goomba", 0x07: "blooper", 0x08: "bullet bill",
    0x0A: "cheep cheep", 0x0B: "cheep cheep", 0x0C: "podoboo", 0x0D: "piranha plant",
    0x0E: "green paratroopa", 0x0F: "red paratroopa", 0x10: "green paratroopa",
    0x11: "lakitu", 0x12: "spiny", 0x14: "flying cheep cheep",
}


AREA_NUMBER = 0x0760
# Worlds 1, 2, 4 and 7 have a pipe-intro cutscene area before level 2 (World*Areas in SMBData.cpp)
WORLDS_WITH_INTRO = {1, 2, 4, 7}


def area_number(world, level):
    """Index into the world's area list, which is what the game loads a level from."""
    if world in WORLDS_WITH_INTRO and level >= 2:
        return level   # level 2 starts at its intro cutscene, like in normal play
    return level - 1


def signed(value):
    return value - 256 if value >= 128 else value


class SMBEnv:
    def __init__(self):
        if not CONF.exists():
            CONF.write_text("[audio]\nenabled = false\n")
        os.add_dll_directory(str(BUILD))
        self.lib = ctypes.CDLL(str(BUILD / "smbc_agent.dll"))
        self.lib.smb_create.restype = ctypes.c_void_p
        self.lib.smb_create.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        self.lib.smb_step.argtypes = [ctypes.c_void_p, ctypes.c_uint8]
        self.lib.smb_ram.restype = ctypes.POINTER(ctypes.c_uint8 * 0x800)
        self.lib.smb_ram.argtypes = [ctypes.c_void_p]
        self.lib.smb_frame.restype = ctypes.POINTER(ctypes.c_uint32 * (256 * 240))
        self.lib.smb_frame.argtypes = [ctypes.c_void_p]
        self.lib.smb_destroy.argtypes = [ctypes.c_void_p]
        self.lib.smb_write_ram.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint8]
        self.lib.smb_state_size.restype = ctypes.c_int
        self.lib.smb_save_state.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.lib.smb_load_state.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.state_size = self.lib.smb_state_size()

        self.handle = self.lib.smb_create(str(ROM).encode(), str(CONF).encode())
        if not self.handle:
            raise RuntimeError(f"Could not load ROM: {ROM}")
        self._ram = self.lib.smb_ram(self.handle).contents
        self.inputs = bytearray()   # one controller byte per frame, for replays
        self.on_frame = None        # optional callback after every frame (live viewer)
        self.start_writes = None    # (frame, [(address, value)]) when the game began at a chosen level

    def close(self):
        if self.handle:
            self.lib.smb_destroy(self.handle)
            self.handle = None

    def step(self, buttons=0, frames=1):
        for _ in range(frames):
            self.lib.smb_step(self.handle, buttons)
            self.inputs.append(buttons)
            if self.on_frame:
                self.on_frame()

    def ram(self, address):
        return self._ram[address]

    def write_ram(self, address, value):
        self.lib.smb_write_ram(self.handle, address, value)

    def save_state(self):
        """Snapshot the engine between frames; pairs with load_state() to look ahead."""
        buffer = ctypes.create_string_buffer(self.state_size)
        self.lib.smb_save_state(self.handle, buffer)
        return buffer, len(self.inputs)

    def load_state(self, state):
        buffer, input_count = state
        self.lib.smb_load_state(self.handle, buffer)
        del self.inputs[input_count:]   # rewound frames must not end up in the replay

    @property
    def frame(self):
        return len(self.inputs)

    def save_replay(self, path):
        Path(path).write_bytes(bytes(self.inputs))
        if self.start_writes:
            # smbc.exe --replay applies these RAM writes at the same frame (see Main.cpp)
            frame, writes = self.start_writes
            lines = [str(frame)] + [f"{a:x} {v:x}" for a, v in writes]
            Path(str(path) + ".start").write_text("\n".join(lines) + "\n")

    # ------------------------------------------------------------------
    # Game flow helpers

    def start_game(self, world=1, level=1, lives=None):
        """From power-on, press Start on the title screen and wait for player control.

        A different starting level (or number of lives) is set in RAM on the title screen,
        the same variables the game's own continue function uses.
        """
        while self.ram(OPER_MODE) != 0 or self.frame < 30:
            self.step(0)
        writes = []
        if (world, level) != (1, 1):
            writes += [(WORLD, world - 1), (LEVEL, level - 1), (AREA_NUMBER, area_number(world, level))]
        if lives is not None:
            writes.append((LIVES, lives - 1))   # the counter holds lives minus one
        if writes:
            for address, value in writes:
                self.write_ram(address, value)
            self.start_writes = (self.frame, writes)
        self.step(START, 2)
        self.wait_for_control(limit=1200)

    def wait_for_control(self, limit=600):
        """Idle until the player can be controlled again (or the game ends)."""
        for _ in range(limit):
            # After a pit death the routine is still 0x08 while Mario falls offscreen, so also require him onscreen
            if self.ram(OPER_MODE) == 1 and self.ram(ENGINE_ROUTINE) == 0x08 and self.ram(PLAYER_Y_HIGH) == 1:
                return True
            if self.ram(OPER_MODE) == 3:
                return False
            self.step(0)
        return False

    # ------------------------------------------------------------------
    # Observation

    def player(self):
        return {
            # Page 0xFF means just left of the level start (seen after 4-4 loopbacks)
            "x": signed(self.ram(PLAYER_PAGE)) * 256 + self.ram(PLAYER_X),
            "y": self.ram(PLAYER_Y),
            "y_high": self.ram(PLAYER_Y_HIGH),
            "x_speed": signed(self.ram(PLAYER_X_SPEED)),
            "y_speed": signed(self.ram(PLAYER_Y_SPEED)),
            "state": self.ram(PLAYER_STATE),
            "status": self.ram(PLAYER_STATUS),
        }

    def objects(self):
        """All active objects in the 5 enemy slots, onscreen vertically."""
        result = []
        for i in range(5):
            if not self.ram(ENEMY_FLAG + i):
                continue
            if self.ram(ENEMY_Y_HIGH + i) != 1:
                continue
            enemy_id = self.ram(ENEMY_ID + i)
            result.append({
                "id": enemy_id,
                "name": ENEMY_NAMES.get(enemy_id, f"enemy 0x{enemy_id:02x}"),
                "x": self.ram(ENEMY_PAGE + i) * 256 + self.ram(ENEMY_X + i),
                "y": self.ram(ENEMY_Y + i),
                "x_speed": signed(self.ram(ENEMY_X_SPEED + i)),
            })
        return result

    def enemies(self):
        return [o for o in self.objects() if o["id"] not in PLATFORM_IDS and o["id"] not in HARMLESS_IDS]

    def platforms(self):
        return [o for o in self.objects() if o["id"] in PLATFORM_IDS]

    def springboards(self):
        return [o for o in self.objects() if o["id"] == SPRINGBOARD_ID]

    def tile(self, column, row):
        """Metatile at absolute 16px column and block-buffer row (0..12)."""
        if not 0 <= row < 13:
            return 0
        base = BLOCK_BUFFER + (0xD0 if (column // 16) % 2 else 0)
        return self.ram(base + row * 16 + column % 16)

    def status(self):
        return {
            "oper_mode": self.ram(OPER_MODE),
            "routine": self.ram(ENGINE_ROUTINE),
            "lives": self.ram(LIVES),
            "world": self.ram(WORLD) + 1,
            "level": self.ram(LEVEL) + 1,
            "area": {0: "underwater", 1: "overground", 2: "underground", 3: "castle"}.get(self.ram(AREA_TYPE), "unknown"),
            "timer": self.ram(TIMER) * 100 + self.ram(TIMER + 1) * 10 + self.ram(TIMER + 2),
        }
