"""Tests for the scripted driver on the hand-made map, and the headless speed benchmark."""

import time
from pathlib import Path

from hilsim.drive import DRIVERS
from hilsim.mapfile import load_map

TOWN = Path(__file__).resolve().parent.parent / "maps" / "town.yaml"
DT = 0.01


def test_the_scripted_driver_reaches_the_destination_cleanly():
    """On the town map the scripted driver arrives cleanly, keeping to its own lane."""
    world = load_map(TOWN, seed=1)
    driver = DRIVERS["scripted"](world)
    for _ in range(round(120 / DT)):
        result = world.step(driver.controls(world.car), DT)
        world.sense()
        assert result.hit is None, f"hit {result.hit} at t={world.time:.2f} s"
        assert not result.off_road, f"left the road at t={world.time:.2f} s"
        assert abs(result.lane_offset) < 0.5 and not result.wrong_side, f"t={world.time:.2f} s"
        if result.arrived:
            break
    assert result.arrived


def test_headless_speed(capsys):
    """Report steps per second with every sensor read each step; fail only below the target."""
    world = load_map(TOWN, seed=1)
    driver = DRIVERS["scripted"](world)
    steps = 5000
    begin = time.perf_counter()
    for _ in range(steps):
        world.step(driver.controls(world.car), DT)
        world.sense()
    rate = steps / (time.perf_counter() - begin)
    with capsys.disabled():
        print(f"\nheadless with sensors: {rate:,.0f} steps/s (target >= 2,000)")
    assert rate > 2000
