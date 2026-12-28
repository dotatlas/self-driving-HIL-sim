"""Drivers: a planner that says where to go, and the shared tracker that makes the car go there.

Every planner, scripted or learned, has plan(estimate, sensors) and returns a Plan (tracker.py).
"""

import math
from dataclasses import dataclass

from hilsim.car import Car, Controls
from hilsim.estimate import Estimate
from hilsim.path import Path
from hilsim.tracker import PLAN_POINTS, PLAN_STEP_S, Plan, track
from hilsim.world import World

COMFORT_DECEL = 2.0  # m/s^2 the scripted planner plans to stop with


class Driver:
    """Drives the car with a planner, from the sensors only. It keeps the estimate and the plan."""

    def __init__(self, planner, world: World) -> None:
        """Start at the car's start pose, with the first sensor readings taken."""
        world.sense()
        car = world.car
        self.planner = planner
        self.estimate = Estimate(car.x, car.y, car.heading, step=world.steps)
        self.plan: Plan = []  # the latest one; the window draws it

    def controls(self, car: Car) -> Controls:
        """Return the controls for this step: update the estimate, plan, then track the plan."""
        self.estimate.update(car.sensors)
        self.estimate.steer = car.steer  # a real car measures its own steering angle
        self.plan = self.planner.plan(self.estimate, car.sensors)
        return track(self.plan, self.estimate, car.params)


@dataclass
class ScriptedPlanner:
    """Plans along the route at a cruise speed, slowing to stop at the route's end.

    It exists to exercise the world before any learning; it does not look at what is around it.
    """

    route: Path
    cruise_speed: float = 8.0  # m/s

    def plan(self, estimate: Estimate, sensors: list) -> Plan:
        """Return the points the car would reach every PLAN_STEP_S along the route."""
        along, _ = self.route.project((estimate.x, estimate.y))
        points = []
        for _ in range(PLAN_POINTS):
            along += self.speed_at(along) * PLAN_STEP_S
            x, y, _ = self.route.at(along)
            points.append((*estimate.to_car(x, y), self.speed_at(along)))
        return points

    def speed_at(self, along: float) -> float:
        """Return the speed to have there: cruise, or what still stops 1 m before the end."""
        remaining = max(0.0, self.route.length - along - 1.0)
        return min(self.cruise_speed, math.sqrt(2 * COMFORT_DECEL * remaining))
