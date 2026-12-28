"""Tests for the car's motion: gas, brake and steering through the kinematic bicycle model."""

import math

import pytest

from hilsim.car import Car, CarParams, Controls

DT = 0.01


def drive(car: Car, controls: Controls, seconds: float) -> None:
    """Step the car with the same controls for a number of seconds."""
    for _ in range(round(seconds / DT)):
        car.step(controls, DT)


def test_full_gas_levels_off_near_top_speed():
    """Full gas from rest approaches the top speed and never passes it."""
    car = Car(0, 0, 0)
    top = 0.0
    for _ in range(round(60 / DT)):
        car.step(Controls(gas=1), DT)
        top = max(top, car.speed)
    assert top <= CarParams().top_speed
    assert car.speed > 0.9 * CarParams().top_speed


def test_half_gas_levels_off_near_half_top_speed():
    """Half gas settles near half the top speed."""
    car = Car(0, 0, 0)
    drive(car, Controls(gas=0.5), 60)
    assert car.speed == pytest.approx(CarParams().top_speed / 2, abs=1.0)


def test_full_brake_from_17_9_stops_in_about_20_m_and_never_reverses():
    """Full brake from 17.9 m/s stops in 20 m +- 1 m, and the speed stays at 0 after."""
    car = Car(0, 0, 0, speed=17.9)
    drive(car, Controls(brake=1), 5)
    assert car.x == pytest.approx(20, abs=1)
    assert car.speed == 0


def test_gas_and_brake_together_slow_the_car():
    """Full gas and full brake at once: the brake wins."""
    car = Car(0, 0, 0, speed=10)
    drive(car, Controls(gas=1, brake=1), 1)
    assert car.speed < 10


def test_fixed_steering_drives_a_circle_of_radius_l_over_tan_delta():
    """With the wheel held at 0.3 rad, half a lap ends one diameter (2 L / tan 0.3) away."""
    car = Car(0, 0, 0, speed=5, steer=0.3)
    while car.heading < math.pi:
        car.step(Controls(gas=0.3, steering=0.3), DT)
    radius = CarParams().wheelbase / math.tan(0.3)
    assert math.dist((0, 0), (car.x, car.y)) == pytest.approx(2 * radius, rel=0.02)


def test_the_rear_axle_goes_where_the_nose_points():
    """In a left turn the rear axle rolls along the heading and the middle swings to the left."""
    car = Car(0, 0, 0, speed=5, steer=0.5)
    back = CarParams().wheelbase / 2
    car.step(Controls(gas=0.3, steering=0.5), DT)
    rear = (car.x - back * math.cos(car.heading), car.y - back * math.sin(car.heading))
    assert math.atan2(rear[1], rear[0] + back) == pytest.approx(car.heading, abs=1e-6)
    assert math.atan2(car.y, car.x) > 10 * car.heading


def test_the_tyres_limit_how_hard_a_fast_car_turns():
    """At 20 m/s with the wheel hard over the car slides wide: a 50 m radius, not 4 m."""
    params = CarParams()
    car = Car(0, 0, 0, speed=20, steer=params.max_steer)
    car.step(Controls(gas=1, steering=params.max_steer), DT)
    assert car.speed * car.yaw_rate == pytest.approx(params.max_side_accel)
    assert car.speed / car.yaw_rate == pytest.approx(50, rel=0.02)
    car.steer = -params.max_steer
    car.step(Controls(gas=1, steering=-params.max_steer), DT)
    assert car.speed * car.yaw_rate == pytest.approx(-params.max_side_accel)


def test_the_tyres_do_not_limit_a_slow_car():
    """At 5 m/s the tightest turn pulls 6 m/s^2 sideways, which the tyres hold."""
    params = CarParams()
    car = Car(0, 0, 0, speed=5, steer=params.max_steer)
    car.step(Controls(gas=0.3, steering=params.max_steer), DT)
    assert car.speed / car.yaw_rate == pytest.approx(params.wheelbase / math.tan(params.max_steer))


def test_a_stopped_car_does_not_turn():
    """Steering a stopped car changes the wheel angle, not the heading."""
    car = Car(0, 0, 0)
    drive(car, Controls(steering=0.5), 2)
    assert car.heading == 0 and car.steer != 0


def test_steering_moves_no_faster_than_the_rate_limit_and_stays_in_range():
    """A full-left command turns the wheel at most the rate limit per step, up to the max."""
    params = CarParams()
    car = Car(0, 0, 0)
    car.step(Controls(steering=5), DT)
    assert car.steer == pytest.approx(params.steer_rate * DT)
    drive(car, Controls(steering=5), 5)
    assert car.steer == pytest.approx(params.max_steer)
