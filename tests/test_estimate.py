"""Tests for the state estimate. Most use hand-made readings, so no world can leak in."""

import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from hilsim.car import Controls
from hilsim.drive import DRIVERS, drive_step
from hilsim.estimate import GNSS_PULL, Estimate
from hilsim.mapfile import load_map

TOWN = Path(__file__).resolve().parent.parent / "maps" / "town.yaml"
DT = 0.01


def readings(step: int, speeds=(0, 0, 0, 0), yaw_rate=0.0, fix=(0.0, 0.0), fix_step=0) -> list:
    """Return fake sensors, read at a step, with a GNSS fix from fix_step: all it may look at."""
    names = ("front_left", "front_right", "rear_left", "rear_right")
    wheels = SimpleNamespace(name="wheels", reading=dict(zip(names, speeds, strict=True)))
    imu = SimpleNamespace(name="imu", reading={"yaw_rate": yaw_rate, "forward_accel": 0.0})
    imu.last_step = step
    gnss = SimpleNamespace(name="gnss", reading={"x": fix[0], "y": fix[1]}, last_step=fix_step)
    return [wheels, imu, gnss]


def test_speed_is_the_mean_of_the_wheels():
    """In a turn the outer wheels are faster; the mean is the car's speed."""
    estimate = Estimate(0, 0, 0)
    estimate.update(readings(1, (4, 6, 4, 6)))
    assert estimate.speed == 5.0 and estimate.x == pytest.approx(0.05)


def test_it_moves_by_the_time_since_the_last_update():
    """Asked twice in one step it moves once; asked again 10 steps later it moves 10 steps."""
    estimate = Estimate(0, 0, 0)
    for step in (0, 1, 1, 11):
        estimate.update(readings(step, (5, 5, 5, 5)))
    assert estimate.x == pytest.approx(11 * 5 * DT)


def test_a_steady_circle_comes_back_to_its_start():
    """At 5 m/s and 0.5 rad/s, one full turn later the car is back, facing the same way."""
    estimate = Estimate(0, 0, 0)
    steps = round(math.tau / 0.5 / DT)
    for step in range(1, steps + 1):
        estimate.update(readings(step, (5, 5, 5, 5), yaw_rate=0.5))
    assert estimate.heading == pytest.approx(math.tau, abs=0.01)
    assert math.hypot(estimate.x, estimate.y) < 0.1


def test_only_a_new_gnss_fix_pulls_the_position():
    """A new fix 10 m away pulls 5 % of the way; the same fix repeated does nothing."""
    estimate = Estimate(0, 0, 0)
    estimate.update(readings(3, fix=(10, 0), fix_step=2))
    assert estimate.x == pytest.approx(10 * GNSS_PULL)
    estimate.update(readings(4, fix=(10, 0), fix_step=2))
    assert estimate.x == pytest.approx(10 * GNSS_PULL)


def test_a_map_point_is_seen_from_the_car():
    """Facing north at (5, 5), a point to the north is ahead and one to the west is left."""
    estimate = Estimate(5, 5, math.pi / 2)
    assert estimate.to_car(5, 15) == pytest.approx((10, 0))
    assert estimate.to_car(2, 5) == pytest.approx((0, 3))


def test_a_reading_keeps_the_step_it_was_measured_on():
    """The 10 Hz GNSS measures on every 10th step of the 100 Hz simulation."""
    world = load_map(TOWN, seed=1)
    gnss = next(sensor for sensor in world.car.sensors if sensor.name == "gnss")
    measured = []
    for _ in range(20):
        world.sense()
        measured.append(gnss.last_step)
        world.step(Controls(), DT)
    assert measured == [0] * 10 + [10] * 10


def test_the_estimate_starts_where_the_car_is():
    """Before the car has moved, neither has the estimate, however fast the car already goes."""
    world = load_map(TOWN, seed=1)
    world.car.speed = 15.0
    driver = DRIVERS["scripted"](world)
    driver.controls(world.car)
    assert (driver.estimate.x, driver.estimate.y) == (world.car.x, world.car.y)


def test_a_parked_car_stays_put_in_its_own_mind():
    """With real sensor noise for a minute, the estimate stays close and the speed reads zero."""
    world = load_map(TOWN, seed=1)
    car = world.car
    estimate = Estimate(car.x, car.y, car.heading)
    worst = 0.0
    for _ in range(6000):
        world.step(Controls(brake=1.0), DT)
        world.sense()
        estimate.update(car.sensors)
        worst = max(worst, math.dist((estimate.x, estimate.y), (car.x, car.y)))
    assert worst < 1.0 and abs(estimate.speed) < 0.2


def drive_errors(seed: int) -> tuple[list[float], float, float]:
    """Drive the town with the pose sensors only; return the position errors and worst others."""
    world = load_map(TOWN, seed)
    car = world.car
    car.sensors = [
        s for s in car.sensors if s.name in ("gnss", "imu", "wheels", "signal")
    ]  # much faster
    driver = DRIVERS["scripted"](world)
    estimate = driver.estimate
    position, heading, speed = [], 0.0, 0.0
    ending = None
    while ending is None:
        x, y, true_heading, true_speed = car.x, car.y, car.heading, car.speed
        ending = drive_step(world, driver)  # the estimate is of the pose before this step
        position.append(math.dist((estimate.x, estimate.y), (x, y)))
        heading = max(heading, abs(estimate.heading - true_heading))
        speed = max(speed, abs(estimate.speed - true_speed))
    return position, heading, speed


@pytest.mark.parametrize("seed", range(1, 21))
def test_the_estimate_stays_close_on_whole_drives(seed):
    """For 20 seeds: position within 0.4 m RMS and 1 m at worst, heading 2 deg, speed 0.2 m/s."""
    position, heading, speed = drive_errors(seed)
    rms = math.sqrt(sum(e * e for e in position) / len(position))
    assert rms <= 0.4 and max(position) <= 1.0, f"{rms:.2f} m RMS, {max(position):.2f} m at worst"
    assert math.degrees(heading) <= 2 and speed <= 0.2


def test_the_same_seed_gives_the_same_estimate():
    """Two drives with one seed have exactly the same errors, step for step."""
    assert drive_errors(1) == drive_errors(1)
