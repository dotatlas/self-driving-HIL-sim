"""Where the car thinks it is, worked out from its sensors and never from the simulator's truth.

Dead reckoning (speed and turning rate, added up) is smooth but drifts away; GNSS never drifts
but jumps about. So each GNSS fix pulls the estimate a little toward it.
"""

import math
from dataclasses import dataclass

from hilsim.car import CarParams, roll
from hilsim.world import DT

GNSS_PULL = 0.05  # how far each new fix pulls the position: 5 % of the way


@dataclass
class Estimate:
    """The car's own idea of its pose and motion, updated from the sensors.

    It starts at the run's start pose, as a car that knows where it is parked.
    shortcut: a fixed pull, not a Kalman filter; upgrade when the sensors get bias or drift.
    """

    x: float
    y: float
    heading: float
    speed: float = 0.0
    yaw_rate: float = 0.0
    accel: float = 0.0
    steer: float = 0.0  # rad of front wheel angle; the car measures its own, the driver copies it
    step: int = 0  # the simulation step this is the pose of

    def update(self, sensors: list) -> None:
        """Move the estimate on to the time of the latest readings."""
        by_name = {sensor.name: sensor for sensor in sensors}
        self.speed = sum(by_name["wheels"].reading.values()) / 4  # the mean cancels out a turn
        self.yaw_rate = by_name["imu"].reading["yaw_rate"]
        self.accel = by_name["imu"].reading["forward_accel"]
        before, self.step = self.step, by_name["imu"].last_step  # the IMU measures every step
        dt = (self.step - before) * DT
        pose = (self.x, self.y, self.heading)
        self.x, self.y, self.heading = roll(
            pose, self.speed * dt, self.yaw_rate * dt, CarParams.rear_axle
        )
        gnss = by_name["gnss"]
        if gnss.last_step > before:  # an old fix would pull the car back to where it was
            self.x += GNSS_PULL * (gnss.reading["x"] - self.x)
            self.y += GNSS_PULL * (gnss.reading["y"] - self.y)

    def to_car(self, x: float, y: float) -> tuple[float, float]:
        """Return a map point as (metres ahead, metres to the left) of the car."""
        dx, dy = x - self.x, y - self.y
        c, s = math.cos(self.heading), math.sin(self.heading)
        return c * dx + s * dy, c * dy - s * dx
