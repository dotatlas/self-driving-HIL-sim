"""The tracker: turns a planned path into gas, brake and steering. It is not learned.

A plan is a list of (ahead, left, speed) points in the car's own frame: metres ahead of the car,
metres to its left, and the speed to have there. Every driver's plan goes through this tracker.
"""

import math

from hilsim.car import CarParams, Controls, clamp
from hilsim.estimate import Estimate

type Plan = list[tuple[float, float, float]]

PLAN_POINTS = 16
PLAN_STEP_S = 0.5  # s of driving between two points, so a plan reaches 8 s ahead
LOOKAHEAD = 6.0  # m ahead on the plan to steer toward


def track(plan: Plan, estimate: Estimate, params: CarParams) -> Controls:
    """Return the controls that follow the plan from where the car thinks it is."""
    gas, brake = pedals(plan[0][2], estimate.speed, params)
    return Controls(gas, brake, steering(plan, params))


def steering(plan: Plan, params: CarParams) -> float:
    """Return the wheel angle whose arc passes the plan's point LOOKAHEAD away (pure pursuit)."""
    ahead, left = aim(plan)
    distance_squared = max(ahead**2 + left**2, 1.0)  # a plan that stands still is no sharp turn
    return math.atan(2 * params.wheelbase * left / distance_squared)


def aim(plan: Plan) -> tuple[float, float]:
    """Return where the plan first gets LOOKAHEAD away from the car, or its last point."""
    ax, ay, near = 0.0, 0.0, 0.0  # the plan starts at the car
    for bx, by, _ in plan:
        far = math.hypot(bx, by)
        if far >= LOOKAHEAD:
            t = (LOOKAHEAD - near) / (far - near)
            return ax + t * (bx - ax), ay + t * (by - ay)
        ax, ay, near = bx, by, far
    return ax, ay


def pedals(target: float, speed: float, params: CarParams) -> tuple[float, float]:
    """Return (gas, brake) to reach the target speed and hold it."""
    if speed > target + 0.5:
        return 0.0, clamp((speed - target) / 4, 0.0, 1.0)
    steady_gas = (target + 0.6) / params.top_speed  # gas that holds the target against drag
    return clamp(steady_gas + 0.1 * (target - speed), 0.0, 1.0), 0.0
