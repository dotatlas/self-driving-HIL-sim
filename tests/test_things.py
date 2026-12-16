"""Tests for the things in the world: still buildings and obstacles, walking pedestrians."""

import math

import pytest

from hilsim.path import Path
from hilsim.things import Building, Pedestrian


def test_a_building_never_moves():
    """step() leaves a building where it is."""
    building = Building(10, 20, 0, 30, 15)
    building.step(1.0)
    assert (building.x, building.y) == (10, 20)


def test_a_pedestrian_walks_its_path_at_its_speed():
    """At 1.5 m/s, 2 s later the pedestrian is 3 m further along, facing the way it walks."""
    walker = Pedestrian.on_path(Path([(0, 0), (10, 0)]), speed=1.5, along=1.0)
    for _ in range(200):
        walker.step(0.01)
    assert (walker.x, walker.y) == pytest.approx((4, 0))
    assert walker.heading == pytest.approx(0)


def test_a_pedestrian_turns_back_at_the_end():
    """Walking past the end, the pedestrian turns round and walks back."""
    walker = Pedestrian.on_path(Path([(0, 0), (10, 0)]), speed=2, along=9)
    for _ in range(100):
        walker.step(0.01)
    assert walker.x == pytest.approx(9)
    assert walker.heading == pytest.approx(math.pi)


def test_velocities():
    """A building stands still; a walker moves at its speed along its heading."""
    assert Building(0, 0, 0, 1, 1).velocity() == (0.0, 0.0)
    walker = Pedestrian.on_path(Path([(0, 0), (0, 10)]), speed=1.5, along=2)
    assert walker.velocity() == pytest.approx((0, 1.5))
