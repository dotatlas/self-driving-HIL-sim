"""Tests for the tracker: a plan in the car's frame becomes gas, brake and steering."""

import math

import pytest

from hilsim.car import Car, CarParams
from hilsim.estimate import Estimate
from hilsim.tracker import aim, track

PARAMS = CarParams()


def follow(plan, speed=5.0):
    """Return the controls for a plan at a speed."""
    return track(plan, Estimate(0, 0, 0, speed=speed), PARAMS)


def test_a_straight_plan_steers_straight():
    """Points dead ahead need no steering."""
    assert follow([(4, 0, 5), (8, 0, 5)]).steering == 0


def test_it_steers_to_the_side_the_plan_goes():
    """Left is positive, and the mirrored plan gives the mirrored angle."""
    left, right = follow([(4, 1, 5), (8, 3, 5)]), follow([(4, -1, 5), (8, -3, 5)])
    assert left.steering > 0 and right.steering == -left.steering


def test_it_aims_at_the_lookahead_distance():
    """The aim point lies on the plan, that far away when the plan reaches it."""
    assert aim([(4, 0, 5), (8, 0, 5)], 6) == pytest.approx((6, 0))
    assert aim([(1, 0, 1), (2, 1, 0)], 6) == (2, 1)  # a short plan: its last point


def test_the_steering_drives_the_plan_s_arc():
    """On a plan that is the rear axle's circle of radius 20 m, the car turns at that radius."""
    angles = [i / 100 for i in range(8, 50)]
    back = PARAMS.rear_axle
    arc = [(20 * math.sin(a) - back, 20 * (1 - math.cos(a)), 5) for a in angles]
    radius = PARAMS.wheelbase / math.tan(follow(arc).steering)
    assert radius == pytest.approx(20, rel=0.02)


def test_too_fast_brakes_and_too_slow_gives_gas():
    """Never both pedals at once, and each stays inside 0 to 1."""
    fast, slow = follow([(5, 0, 2)], speed=15), follow([(5, 0, 20)], speed=0)
    assert fast.brake == 1 and fast.gas == 0
    assert slow.gas == 1 and slow.brake == 0


def test_it_reaches_and_holds_the_planned_speed():
    """After 20 s of a 10 m/s plan the car does 10 m/s, from below and from above."""
    for start in (0.0, 18.0):
        car = Car(0, 0, 0, speed=start)
        for _ in range(2000):
            car.step(follow([(10, 0, 10)], speed=car.speed), 0.01)
        assert car.speed == pytest.approx(10, abs=0.5)


def test_a_plan_that_stands_still_stops_the_car():
    """All points on the car with speed 0: brake, and no wild steering from noise."""
    controls = follow([(0.0, 0.02, 0.0)] * 16)
    assert controls.brake > 0 and abs(controls.steering) < 0.2
