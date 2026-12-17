"""How many simulation ticks the window runs each frame: the owner's D10 accumulator.

The simulation never reads the clock. The window measures real time between frames and asks
the pacer how many fixed ticks that is worth at the chosen playback speed.
"""

import math
from dataclasses import dataclass

SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0, 8.0, math.inf)  # math.inf plays as fast as possible
MAX_FRAME_S = 0.1  # a frame never counts more real time than this, so a stall can't spiral
MAX_SPEED_TICKS = 100  # shortcut: "max" runs a fixed batch per frame, not timed to fit it


@dataclass
class Pacer:
    """Turns real seconds between frames into a whole number of ticks, carrying the leftover."""

    dt: float = 0.01  # s of simulated time per tick
    speed: float = 1.0
    paused: bool = False
    owed: float = 0.0  # s of simulated time not yet run
    actual_speed: float = 0.0  # simulated seconds per real second, smoothed

    def ticks_for(self, real_seconds: float) -> int:
        """Return the ticks to run for a frame that took real_seconds. The window calls it."""
        real_seconds = min(real_seconds, MAX_FRAME_S)
        if self.paused:
            ticks = 0
        elif self.speed == math.inf:
            ticks = MAX_SPEED_TICKS
        else:
            self.owed += real_seconds * self.speed
            ticks = int(self.owed / self.dt + 1e-9)
            self.owed -= ticks * self.dt
        if real_seconds > 0:
            now = ticks * self.dt / real_seconds
            self.actual_speed = 0.9 * self.actual_speed + 0.1 * now
        return ticks

    def faster(self) -> None:
        """Move to the next playback speed up."""
        self.speed = SPEEDS[min(SPEEDS.index(self.speed) + 1, len(SPEEDS) - 1)]

    def slower(self) -> None:
        """Move to the next playback speed down."""
        self.speed = SPEEDS[max(SPEEDS.index(self.speed) - 1, 0)]

    def toggle_pause(self) -> None:
        """Pause or resume. Time spent paused is never run later."""
        self.paused = not self.paused
        self.owed = 0.0
