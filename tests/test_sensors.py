"""Tests for the car's sensors: readings, mounts, update rates and adding a new sensor."""

import math
import statistics
from dataclasses import dataclass

import pytest

from hilsim.car import Car, Controls
from hilsim.path import Path
from hilsim.sensors import Gnss, Imu, Lidar, Radar, Sensor, SignalCamera, WheelSpeeds
from hilsim.things import Building, Obstacle, Pedestrian
from hilsim.world import Road, Signal, World

DT = 0.01


def make_world(things=(), heading=0.0, sensors=None):
    """Return a world with one long road, the given things, and a car at the origin."""
    line = [(-100.0, 0.0), (100.0, 0.0)]
    car = Car(0.0, 0.0, heading, sensors=sensors if sensors is not None else [Lidar()])
    return World([Road(Path(line), 7.0)], list(things), car, Path(line), (90.0, 0.0))


def test_lidar_measures_the_near_face_and_max_range_when_clear():
    """A box 15 m ahead (2 m long) reads about 14 m; a beam to the side reads the max range."""
    distances = make_world([Obstacle(15, 0, 0, 2, 2)]).sense()["lidar"]["distances"]
    assert distances[0] == pytest.approx(14, abs=0.15)
    assert distances[Lidar().beams // 4] == Lidar().max_range


def test_lidar_never_misses_a_person_10_m_away():
    """Whatever the direction, at least one beam lands on them: none stands between two beams."""
    for degrees in range(0, 360, 7):
        a = math.radians(degrees + 0.5)
        x, y = 10 * math.cos(a), 10 * math.sin(a)
        walker = Pedestrian.on_path(Path([(x, y), (x + 1, y)]), speed=0)
        distances = make_world([walker]).sense()["lidar"]["distances"]
        assert min(distances) < 11, f"missed at {degrees} degrees"


def test_lidar_beams_turn_with_the_car():
    """Facing north, beam 0 points north and finds the box there."""
    world = make_world([Obstacle(0, 15, 0, 2, 2)], heading=math.pi / 2)
    assert world.sense()["lidar"]["distances"][0] == pytest.approx(14, abs=0.15)


def test_lidar_reports_the_nearest_thing_on_a_beam():
    """A pedestrian in front of a building hides it."""
    walker = Pedestrian.on_path(Path([(8, -1), (8, 1)]), speed=0, along=1)
    world = make_world([Building(20, 0, 0, 10, 10), walker])
    assert world.sense()["lidar"]["distances"][0] == pytest.approx(7.75, abs=0.15)


def test_lidar_updates_every_10_steps():
    """At 10 Hz the reading stays the same for 10 steps of 10 ms, then changes."""
    world = make_world([Obstacle(15, 0, 0, 2, 2)])
    first = world.sense()["lidar"]
    for _ in range(9):
        world.step(Controls(), DT)
        assert world.sense()["lidar"] is first
    world.step(Controls(), DT)
    assert world.sense()["lidar"] is not first


def test_a_new_sensor_plugs_in_without_other_changes():
    """A made-up sensor appended to the car's list shows up in sense()."""

    @dataclass
    class Thermometer(Sensor):
        """A test sensor that always reads 20 degrees."""

        name: str = "thermometer"

        def measure(self, world):
            """Return a fixed temperature."""
            return {"celsius": 20.0}

    world = make_world(sensors=[Lidar(), Thermometer()])
    assert world.sense()["thermometer"] == {"celsius": 20.0}


def test_radar_sees_a_walker_coming_toward_the_car():
    """Car at 5 m/s, walker 20 m ahead walking toward it at 1.5 m/s: closing at about 6.5 m/s."""
    walker = Pedestrian.on_path(Path([(30, 0), (5, 0)]), speed=1.5, along=10)
    world = make_world([walker], sensors=[Radar()])
    world.car.speed = 5.0
    radar = world.sense()["radar"]
    assert radar["detected"] == 1
    assert radar["distance"] == pytest.approx(20 - 2.25 - 0.25, abs=0.5)
    assert radar["closing_speed"] == pytest.approx(6.5, abs=0.5)


def test_radar_feels_the_nose_swing_in_a_turn():
    """Turning left at 1 rad/s, the bumper 3.6 m ahead of the rear axle moves left at 3.6 m/s."""
    radar_sensor = Radar(speed_noise=0.0)
    world = make_world([Obstacle(20, 2.5, 0, 0.5, 0.5)], sensors=[radar_sensor])
    world.car.yaw_rate = 1.0
    radar = world.sense()["radar"]
    bearing = math.atan2(2.5, 20 - 2.25)  # the cone is 8 degrees to the left
    assert radar["closing_speed"] == pytest.approx(3.6 * math.sin(bearing), abs=0.05)


def test_radar_reports_nothing_when_clear_or_out_of_view():
    """An empty road, or a box 30 degrees off to the side, gives detected = 0."""
    for things in ([], [Obstacle(10, 6, 0, 1, 1)]):
        radar = make_world(things, sensors=[Radar()]).sense()["radar"]
        assert radar == {"detected": 0.0, "distance": Radar().max_range, "closing_speed": 0.0}


def signal_reading(signals, time=0.0) -> dict:
    """Return what the camera reads; the car is 100 m along the route."""
    world = make_world(sensors=[SignalCamera()])
    world.signals, world.time = signals, time
    return world.sense()["signal"]


def test_the_camera_reads_the_next_light_on_the_route():
    """How far its line is from the middle of the car, and red 1, yellow 0.5 or green 0."""
    light = Signal(130.0, [[0.0, "red"], [5.0, "green"], [9.0, "yellow"]])
    behind = Signal(90.0, [[0.0, "red"]])
    first = signal_reading([behind, light])
    assert first["detected"] == 1 and first["red"] == 1
    assert first["distance"] == pytest.approx(30, abs=1.5)
    assert signal_reading([behind, light], time=6.0)["red"] == 0
    assert signal_reading([behind, light], time=9.5)["red"] == 0.5


def test_the_camera_reads_a_stop_sign_as_red_until_the_stop():
    """After the car has stood still at the sign it may go: the reading turns to green."""
    sign = Signal(104.0)
    assert signal_reading([sign])["red"] == 1
    sign.stopped = True
    assert signal_reading([sign])["red"] == 0


def test_the_camera_sees_no_signal_when_there_is_none_or_nobody_sees_it():
    """No signal, a light that is not lit yet, and a sign more than 100 m away read the same."""
    nothing = {"detected": 0.0, "distance": SignalCamera().max_range, "red": 0.0}
    assert signal_reading([]) == nothing
    assert signal_reading([Signal(130.0, [[2.0, "red"]])]) == nothing
    assert signal_reading([Signal(201.0)]) == nothing


def test_gnss_noise_averages_out():
    """Over 2000 readings the error averages near 0, with a spread near the 1 m setting."""
    world, gnss = make_world(), Gnss()
    errors = [gnss.measure(world)["x"] - world.car.x for _ in range(2000)]
    assert abs(statistics.mean(errors)) < 0.1
    assert statistics.stdev(errors) == pytest.approx(gnss.noise, rel=0.1)


def test_imu_on_a_steady_circle():
    """At 5 m/s with the wheel at 0.3 rad: yaw rate v / R and sideways acceleration v^2 / R."""
    world = make_world(sensors=[Imu()])
    world.car.speed, world.car.steer = 5.0, 0.3
    world.step(Controls(gas=0.3, steering=0.3), DT)
    radius = world.car.params.wheelbase / math.tan(0.3)
    v, imu = world.car.speed, world.sense()["imu"]
    assert imu["yaw_rate"] == pytest.approx(v / radius, abs=0.02)
    assert imu["side_accel"] == pytest.approx(v * v / radius, abs=0.2)


def test_wheel_speeds_straight_and_turning():
    """Straight: all four about the car's speed. Turning left: the right wheels are faster."""
    world = make_world(sensors=[WheelSpeeds()])
    world.car.speed = 10.0
    world.step(Controls(gas=0.5), DT)
    speeds = world.sense()["wheels"].values()
    assert all(s == pytest.approx(world.car.speed, abs=0.2) for s in speeds)
    world.car.steer = 0.3
    world.step(Controls(gas=0.5, steering=0.3), DT)
    wheels = world.sense()["wheels"]
    assert wheels["rear_right"] > wheels["rear_left"] + 0.5


def test_radar_sees_the_edge_of_a_thing_whose_centre_is_out_of_view():
    """A wide box whose centre is 14 degrees off but whose near corner is 8 degrees off is seen."""
    box = Obstacle(
        23, 5, 0, 2, 4
    )  # spans y 3 to 7: the corner (22, 3) is inside the 10 degree cone
    radar_sensor = Radar()
    radar = make_world([box], sensors=[radar_sensor]).sense()["radar"]
    assert radar["detected"] == 1
    assert radar["distance"] == pytest.approx(math.hypot(22 - 2.25, 3), abs=1.0)


def test_the_radar_fan_stops_at_what_each_ray_hits():
    """The window draws the fan: each ray's distance, max range where nothing is hit."""
    radar_sensor = Radar()
    make_world([Obstacle(20, 0, 0, 2, 2)], sensors=[radar_sensor]).sense()
    middle = len(radar_sensor.fan) // 2
    assert radar_sensor.fan[middle] == pytest.approx(20 - 1 - 2.25, abs=0.01)
    assert radar_sensor.fan[0] == radar_sensor.max_range
