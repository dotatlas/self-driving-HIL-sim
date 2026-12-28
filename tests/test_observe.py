"""Tests for the learned planner's input: 392 numbers from -1 to 1, relative to the car."""

import math
from pathlib import Path as FilePath
from types import SimpleNamespace

import pytest

from hilsim.car import CarParams
from hilsim.drive import DRIVERS, drive_step
from hilsim.estimate import Estimate
from hilsim.mapfile import load_map
from hilsim.observe import ROUTE_AHEAD_M, Observer
from hilsim.path import Path

TOWN = FilePath(__file__).resolve().parent.parent / "maps" / "town.yaml"
EAST = Path([(0, 0), (1000, 0)])


def sensors(scan=(50.0,) * 180, step=0, distance=120.0, closing=0.0, line=100.0, red=0.0) -> list:
    """Return a fake lidar, radar and signal camera, the scan measured at a step."""
    lidar = SimpleNamespace(name="lidar", reading={"distances": scan}, last_step=step)
    lidar.max_range = 50.0
    reading = {"distance": distance, "closing_speed": closing}
    radar = SimpleNamespace(name="radar", reading=reading, max_range=120.0)
    signal = {"distance": line, "red": red}
    return [lidar, radar, SimpleNamespace(name="signal", reading=signal, max_range=100.0)]


def test_there_are_392_numbers_inside_minus_1_to_1():
    """A real drive through the town never leaves the range."""
    world = load_map(TOWN, seed=1)
    driver, observer = DRIVERS["scripted"](world), Observer(world.route, world.car.params)
    for _ in range(300):
        drive_step(world, driver)
        numbers = observer.observe(driver.estimate, world.car.sensors)
        assert len(numbers) == 392 and all(-1 <= n <= 1 for n in numbers)


def test_the_route_is_seen_from_the_car():
    """The same place on the road looks the same whichever way the road runs on the map."""
    north = Path([(7, 0), (7, 1000)])
    on_east = Observer(EAST, CarParams()).route_ahead(Estimate(20, 1, 0))
    on_north = Observer(north, CarParams()).route_ahead(Estimate(6, 20, math.pi / 2))
    assert on_east == pytest.approx(on_north)
    assert on_east[0] == pytest.approx(ROUTE_AHEAD_M[0] / 160)
    assert on_east[1] == pytest.approx(-1 / 160)  # the car is 1 m left, so the route is right


def test_the_route_stops_at_the_goal():
    """10 m before the end, every point further than that is the goal itself."""
    numbers = Observer(Path([(0, 0), (100, 0)]), CarParams()).route_ahead(Estimate(90, 0, 0))
    assert numbers[4::2] == pytest.approx([10 / 160] * 10)


def test_the_lidar_gives_distances_and_how_fast_they_change():
    """A wall that came 1 m closer in 0.1 s changes at -10 m/s; asking again changes nothing."""
    observer = Observer(EAST, CarParams())
    first = observer.observe(Estimate(0, 0, 0), sensors((20.0,) * 180))
    assert first[24:204] == [0.4] * 180 and first[204:384] == [0.0] * 180
    second = observer.observe(Estimate(0, 0, 0), sensors((19.0,) * 180, step=10))
    assert second[204:384] == pytest.approx([-10 / 40] * 180)
    again = observer.observe(Estimate(0, 0, 0), sensors((19.0,) * 180, step=10))
    assert again == second


def test_a_planner_that_skips_scans_still_sees_the_right_change():
    """Asked every 0.3 s, a wall that came 3 m closer still changes at -10 m/s."""
    observer = Observer(EAST, CarParams())
    observer.observe(Estimate(0, 0, 0), sensors((20.0,) * 180))
    later = observer.observe(Estimate(0, 0, 0), sensors((17.0,) * 180, step=30))
    assert later[204:384] == pytest.approx([-10 / 40] * 180)


def test_a_beam_that_slips_off_a_thing_is_capped():
    """From 5 m to nothing in one scan is 450 m/s: it counts as 40."""
    observer = Observer(EAST, CarParams())
    observer.observe(Estimate(0, 0, 0), sensors((5.0,) * 180))
    assert observer.observe(Estimate(0, 0, 0), sensors(step=10))[204] == 1.0


def test_the_radar_the_signal_and_the_car_come_last():
    """Radar distance and closing speed; how far the next stop line is and how red; then speed,
    steering, acceleration and turning rate."""
    estimate = Estimate(0, 0, 0, speed=10, yaw_rate=0.5, accel=-4, steer=0.3)
    seen = sensors(distance=60, closing=20, line=25, red=1.0)
    numbers = Observer(EAST, CarParams()).observe(estimate, seen)
    assert numbers[384:] == pytest.approx([0.5, 0.5, 0.25, 1.0, 0.5, 0.5, -0.5, 0.5])
