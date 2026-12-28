"""Tests for the scripted driver on the hand-made map, and the headless speed benchmark."""

import math
import time
from pathlib import Path

import pytest
import yaml

from hilsim.car import Car
from hilsim.drive import DRIVERS, drive_step
from hilsim.mapfile import load_map
from hilsim.path import Path as Line
from hilsim.sensors import default_sensors
from hilsim.world import STANDING_SPEED, Road, Signal, World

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


def test_a_run_that_starts_inside_a_tight_bend_stays_in_its_lane(tmp_path):
    """Like Waymo scene 5: a slow left turn of 6 m radius, already under way at the start."""
    turn = [(6 * math.sin(a / 10), 6 * (1 - math.cos(a / 10))) for a in range(16)]
    route = [*turn, (6.0, 30.0)]
    slip = math.asin(1.35 / 6)  # the middle of a turning car moves to the inside of its nose
    drive = [[*turn[0], a / 24 - slip, 2.5, 0.0] for a in range(6)]  # 2.5 m/s on 6 m radius
    data = {
        "lanes": [{"width": 3.7, "points": [[-3, 0], *map(list, route)]}],
        "sidewalk_width": 0,
        "start": {"x": 0, "y": 0, "heading": -slip, "speed": 2.5},
        "destination": {"x": 6, "y": 25},
        "route": [list(p) for p in route],
        "cruise_speed": 2.9,
        "recorded_drive": drive,
    }
    file = tmp_path / "bend.yaml"
    file.write_text(yaml.safe_dump(data), encoding="utf-8")
    world = load_map(file, seed=1)
    driver, ending, worst = DRIVERS["scripted"](world), None, 0.0
    while ending is None:
        ending = drive_step(world, driver)
        worst = max(worst, world.route.project((world.car.x, world.car.y))[1])
    # 0.95 m would touch the lane's edge; the GNSS noise alone moves the car by 0.1 to 0.2 m.
    assert ending == "arrived" and worst < 0.6, f"{ending}, {worst:.2f} m from the route"


@pytest.mark.parametrize("light", [[[0.0, "red"], [15.0, "green"]], None], ids=["light", "sign"])
def test_the_scripted_driver_waits_at_a_red_light_and_stops_at_a_stop_sign(light):
    """It stands still just before the line, drives on when it may, and arrives."""
    lane = Road(Line([(0, 0), (100, 0)]), 3.7, one_way=True)
    world = World([lane], [], Car(5, 0, 0, speed=8), lane.path, (95, 0), sidewalk_width=0)
    world.signals, world.car.sensors = [Signal(50.0, light)], default_sensors()
    driver, ending, stood = DRIVERS["scripted"](world), None, []
    while ending is None:
        ending = drive_step(world, driver)
        if world.car.speed < STANDING_SPEED:
            stood.append(world.progress)
    assert ending == "arrived" and world.reds_run == 0
    assert stood and 44 < min(stood) and max(stood) < 49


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
