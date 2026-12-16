"""Tests for the car's sensors: readings, mounts, update rates and adding a new sensor."""

import math
from dataclasses import dataclass

import pytest

from hilsim.car import Car, Controls
from hilsim.path import Path
from hilsim.sensors import Lidar, Radar, Sensor
from hilsim.things import Building, Obstacle, Pedestrian
from hilsim.world import Road, World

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
    assert distances[9] == Lidar().max_range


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


def test_radar_reports_nothing_when_clear_or_out_of_view():
    """An empty road, or a box 30 degrees off to the side, gives detected = 0."""
    for things in ([], [Obstacle(10, 6, 0, 1, 1)]):
        radar = make_world(things, sensors=[Radar()]).sense()["radar"]
        assert radar == {"detected": 0.0, "distance": Radar().max_range, "closing_speed": 0.0}
