"""Live game window for watching an agent play (no sound)."""

import ctypes
import time
import tkinter as tk

FRAME_SECONDS = 1 / 60
SCALE = 3


class Viewer:
    def __init__(self, env, title="Super Mario Bros. - Jev"):
        self.env = env
        self.title = title
        self.closed = False
        self.root = tk.Tk()
        self.root.title(title)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.photo = tk.PhotoImage(width=256, height=240)
        self.scaled = self.photo.zoom(SCALE)
        self.label = tk.Label(self.root, image=self.scaled, bg="black")
        self.label.pack()
        self.status = tk.Label(self.root, text="Starting...", font=("Consolas", 12), anchor="w")
        self.status.pack(fill="x")
        self.rgb = bytearray(256 * 240 * 3)
        self.next_frame = time.perf_counter()
        env.on_frame = self.draw

    def _on_close(self):
        self.closed = True
        self.root.destroy()

    def set_status(self, text):
        if not self.closed:
            self.status.configure(text=text)
            self.pump()

    def pump(self):
        """Keep the window responsive while the game is paused (e.g. waiting for Jev)."""
        if not self.closed:
            self.root.update()

    def draw(self):
        if self.closed:
            return
        # The engine frame is ARGB8888, i.e. bytes B, G, R, A in memory
        raw = ctypes.string_at(self.env.lib.smb_frame(self.env.handle), 256 * 240 * 4)
        self.rgb[0::3] = raw[2::4]
        self.rgb[1::3] = raw[1::4]
        self.rgb[2::3] = raw[0::4]
        self.photo.configure(data=b"P6 256 240 255\n" + bytes(self.rgb), format="PPM")
        self.scaled = self.photo.zoom(SCALE)
        self.label.configure(image=self.scaled)

        # Pace to 60 fps; after a pause (Jev thinking) resume without fast-forwarding
        now = time.perf_counter()
        if self.next_frame > now:
            time.sleep(self.next_frame - now)
            self.next_frame += FRAME_SECONDS
        else:
            self.next_frame = now + FRAME_SECONDS
        self.pump()

    def close(self):
        if not self.closed:
            self._on_close()
