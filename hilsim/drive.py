"""One way to drive a run, shared by the window, the headless command and the picture script.

shortcut: a run ends on arrival, a hit, the sidewalk, 2 s off the road or a time limit;
the owner derives what a run is and how it is scored in A4 (D15, D18).
"""

from collections.abc import Callable

from hilsim.drivers import ScriptedDriver
from hilsim.world import OFF_ROAD_LIMIT_S, TIME_LIMIT_S, World

DT = 0.01  # s per tick (D10)
DRIVERS: dict[str, Callable] = {
    "scripted": lambda world: ScriptedDriver(world.route, world.cruise_speed),
}
# shortcut: empty until training (A5) saves trained drivers in policies/ and loads them here.
TRAINED: dict[str, Callable] = {}


def drive_step(world: World, driver) -> str | None:
    """Run one tick (controls, world step, sensors). Return how the run ended, or None."""
    result = world.step(driver.controls(world.car), DT)
    world.sense()
    if result.hit is not None:
        return f"hit a {getattr(result.hit, 'kind', type(result.hit).__name__.lower())}"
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
