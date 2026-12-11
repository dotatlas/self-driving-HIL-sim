"""Drivers that are not learned. Every driver gives the same Controls from the same world."""

import math
from dataclasses import dataclass

from hilsim.car import Car, Controls, clamp
from hilsim.path import Path

COMFORT_DECEL = 2.0  # m/s^2 the scripted driver plans to stop with


@dataclass
class ScriptedDriver:
    """Follows the route with pure pursuit and holds a cruise speed, stopping at the route's end.

    It exists to exercise the world before any learning; it does not look at sensors.
    """

    route: Path
    cruise_speed: float = 8.0  # m/s
    lookahead: float = 6.0  # m ahead on the route to steer toward

    def controls(self, car: Car) -> Controls:
        """Return the gas, brake and steering for this step."""
        along, _ = self.route.project((car.x, car.y))
        return Controls(*self.pedals(car, self.route.length - along), self.steering(car, along))

    def steering(self, car: Car, along: float) -> float:
        """Return the wheel angle whose arc passes a point ahead on the route (pure pursuit)."""
        tx, ty, _ = self.route.at(along + self.lookahead)
        bearing = math.atan2(ty - car.y, tx - car.x) - car.heading
        bearing = math.atan2(math.sin(bearing), math.cos(bearing))
        return math.atan2(2 * car.params.wheelbase * math.sin(bearing), self.lookahead)

    def pedals(self, car: Car, remaining: float) -> tuple[float, float]:
        """Return (gas, brake) to hold the cruise speed, slowing so it stops at the route's end."""
        target = min(self.cruise_speed, math.sqrt(2 * COMFORT_DECEL * max(0.0, remaining - 1.0)))
        if car.speed > target + 0.5:
            return 0.0, clamp((car.speed - target) / 4, 0.0, 1.0)
        steady_gas = (target + 0.6) / car.params.top_speed  # gas that holds target against drag
        return clamp(steady_gas + 0.1 * (target - car.speed), 0.0, 1.0), 0.0
