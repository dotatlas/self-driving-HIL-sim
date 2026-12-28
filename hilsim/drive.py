"""One way to drive a run, shared by the window, the headless command and the picture script.

A run ends on arrival, a hit, the sidewalk, 2 s off the road or a time limit. score.py turns
how it ended into points.
"""

import math
from collections.abc import Callable

from hilsim.car import Car
from hilsim.drivers import Driver, ScriptedPlanner
from hilsim.things import Thing, kind_of
from hilsim.world import DT, OFF_ROAD_LIMIT_S, STANDING_SPEED, TIME_LIMIT_S, World

DRIVERS: dict[str, Callable] = {
    "scripted": lambda world: Driver(ScriptedPlanner(world.route, world.cruise_speed), world),
}
# shortcut: empty until training (A5) saves trained drivers in policies/ and loads them here.
TRAINED: dict[str, Callable] = {}


def drove_into_us(thing: Thing, car: Car) -> bool:
    """Return True when a hit is not our driver's fault: on our back, or on our standing car.

    Recorded traffic does not react to our car, so this happens to a good driver too.
    """
    vx, vy = thing.velocity()
    if car.speed < STANDING_SPEED:
        return math.hypot(vx, vy) > car.speed
    c, s = math.cos(car.heading), math.sin(car.heading)
    ahead = c * (thing.x - car.x) + s * (thing.y - car.y)
    return ahead < -car.params.length / 2 and c * vx + s * vy > car.speed


def drive_step(world: World, driver) -> str | None:
    """Run one tick (controls, world step, sensors). Return how the run ended, or None."""
    result = world.step(driver.controls(world.car), DT)
    world.sense()
    if result.hit is not None:
        kind = kind_of(result.hit)
        name = f"an {kind}" if kind == "obstacle" else f"a {kind}"
        return f"hit by {name}" if drove_into_us(result.hit, world.car) else f"hit {name}"
    if result.on_sidewalk:
        return "drove on the sidewalk"
    if world.off_road_s >= OFF_ROAD_LIMIT_S - 1e-9:
        return "left the road"
    if result.arrived:
        return "arrived"
    if world.time >= TIME_LIMIT_S - 1e-9:
        return "timeout"
    return None


def drive_headless(world: World, driver) -> str:
    """Drive until the run ends, as fast as the CPU allows, and return how it ended."""
    while (ending := drive_step(world, driver)) is None:
        pass
    return ending
