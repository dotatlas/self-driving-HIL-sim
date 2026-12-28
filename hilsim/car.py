"""The car: it moves only from gas, brake and steering, by the kinematic bicycle model (D13)."""

import math
from dataclasses import dataclass, field

from hilsim.geometry import Point, rect_corners


@dataclass(frozen=True)
class CarParams:
    """The car's size and limits, in SI units."""

    length: float = 4.5
    width: float = 1.8
    wheelbase: float = 2.7
    rear_axle: float = 1.35  # m behind the car's centre
    top_speed: float = 20.0  # m/s at full gas
    max_accel: float = 3.0  # m/s^2 from the engine
    accel_time: float = 2.0  # s, how fast the speed closes in on gas x top speed
    max_brake: float = 8.0  # m/s^2 at full brake
    rolling_drag: float = 0.3  # m/s^2 while moving
    max_steer: float = 0.6  # rad of front wheel angle
    steer_rate: float = 0.6  # rad/s the front wheel can turn
    max_side_accel: float = 8.0  # m/s^2 the tyres hold in a turn, the same as at full brake


@dataclass(frozen=True)
class Controls:
    """What every driver gives the car each step: gas and brake in [0, 1], steering in rad."""

    gas: float = 0.0
    brake: float = 0.0
    steering: float = 0.0


def clamp(value: float, low: float, high: float) -> float:
    """Return value limited to the range [low, high]."""
    return min(high, max(low, value))


def roll(pose: tuple[float, float, float], distance: float, turn: float, rear_axle: float):
    """Return the (x, y, heading) of the car's centre after it rolls distance m and turns.

    The rear axle goes where the nose points, and swings the centre round in a turn.
    Car.step moves the real car with it, and Estimate.update moves the car's own guess.
    """
    x, y, before = pose
    heading = before + turn
    x += distance * math.cos(heading) + rear_axle * (math.cos(heading) - math.cos(before))
    y += distance * math.sin(heading) + rear_axle * (math.sin(heading) - math.sin(before))
    return x, y, heading


@dataclass
class Car:
    """The ego car: its pose, its motion and its stats, updated by step()."""

    x: float
    y: float
    heading: float
    speed: float = 0.0
    steer: float = 0.0  # front wheel angle now, rad (left is positive)
    accel: float = 0.0
    yaw_rate: float = 0.0
    gas: float = 0.0
    brake: float = 0.0
    odometer: float = 0.0
    params: CarParams = field(default_factory=CarParams)
    sensors: list = field(default_factory=list)  # Sensor objects, read by World.sense

    def corners(self) -> list[Point]:
        """Return the car's footprint corners, for collisions and the road check."""
        return rect_corners(self.x, self.y, self.heading, self.params.length, self.params.width)

    def step(self, controls: Controls, dt: float) -> None:
        """Move the car by one time step from the given controls. World.step calls it."""
        p = self.params
        self.gas = clamp(controls.gas, 0.0, 1.0)
        self.brake = clamp(controls.brake, 0.0, 1.0)

        # Gas closes in on gas x top speed (a first-order lag); the brake removes a fixed m/s^2.
        push = min(p.max_accel, max(0.0, self.gas * p.top_speed - self.speed) / p.accel_time)
        slow = self.brake * p.max_brake + (p.rolling_drag if self.speed > 0 else 0.0)
        new_speed = max(0.0, self.speed + (push - slow) * dt)
        self.accel = (new_speed - self.speed) / dt
        self.speed = new_speed

        # The wheel turns toward the command at a limited rate, like a real steering wheel.
        target = clamp(controls.steering, -p.max_steer, p.max_steer)
        self.steer += clamp(target - self.steer, -p.steer_rate * dt, p.steer_rate * dt)

        # Speed x yaw rate is the sideways pull. Past what the tyres hold, the car runs wide.
        # shortcut: braking does not use up any of it; share it once the ECU brakes in turns.
        limit = p.max_side_accel / self.speed if self.speed > 0 else 0.0
        self.yaw_rate = clamp(self.speed * math.tan(self.steer) / p.wheelbase, -limit, limit)
        pose = (self.x, self.y, self.heading)
        self.x, self.y, self.heading = roll(pose, self.speed * dt, self.yaw_rate * dt, p.rear_axle)
        self.odometer += self.speed * dt
