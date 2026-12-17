"""Tests for loading and validating map files."""

from pathlib import Path

import pytest
import yaml

from hilsim.mapfile import MapError, load_map
from hilsim.things import Building, Obstacle, Pedestrian

TOWN = Path(__file__).resolve().parent.parent / "maps" / "town.yaml"


def test_the_town_map_loads():
    """The hand-made map loads into a world with its roads, things, car and route."""
    world = load_map(TOWN, seed=1)
    assert world.name == "town" and len(world.roads) == 1
    kinds = {type(t) for t in world.things}
    assert kinds == {Building, Obstacle, Pedestrian}
    assert (world.car.x, world.car.y) == (5, -1.75)
    assert not world.check().off_road and world.check().hit is None


def test_the_seed_places_the_pedestrians():
    """The same seed puts the walkers in the same places; another seed moves them."""
    walkers = [
        [(t.x, t.y) for t in load_map(TOWN, seed=s).things if isinstance(t, Pedestrian)]
        for s in (1, 1, 2)
    ]
    assert walkers[0] == walkers[1] != walkers[2]


def broken(tmp_path, change) -> Path:
    """Write a copy of the town map with one change applied, and return its path."""
    data = yaml.safe_load(TOWN.read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "broken.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.pop("start"), "start: missing"),
        (lambda d: d["roads"][0].update(width="wide"), "roads[0].width: must be a number"),
        (lambda d: d["buildings"][2].update(width=-5), "buildings[2].width: must be > 0"),
        (lambda d: d["roads"][0]["pieces"][0].update(length=0), "pieces[0].length: must be > 0"),
        (lambda d: d["roads"][0]["pieces"][1].update(curl=[0, 2]), "pieces[1].curl: too sharp"),
        (lambda d: d["roads"][0]["pieces"][1].update(curl="left"), "pieces[1].curl: must be"),
        (lambda d: d.update(route=[3]), "route[0]: no road 3"),
        (lambda d: d["roads"][0].update(lanes=0), "roads[0].lanes: must be a whole number >= 1"),
        (lambda d: d["start"].update(y=40), "start: not on a road"),
        (lambda d: d["buildings"][0].update(widht=3), "buildings[0]: unknown key 'widht'"),
    ],
)
def test_a_bad_map_fails_with_the_field_named(tmp_path, change, message):
    """Each kind of mistake fails at load, with the file, the field and what is wrong."""
    with pytest.raises(MapError, match="broken.yaml") as error:
        load_map(broken(tmp_path, change), seed=1)
    assert message in str(error.value)


def test_the_car_has_its_sensors_and_the_seed_sets_their_noise():
    """The car carries the standard set; the same seed gives the same readings, another differs."""
    readings = [load_map(TOWN, seed=s).sense() for s in (1, 1, 2)]
    assert set(readings[0]) == {"lidar", "radar", "gnss", "imu", "wheels"}
    assert readings[0] == readings[1] != readings[2]


def test_the_town_route_keeps_to_the_right_hand_lane():
    """Every point of the route is 1.75 m right of the road's centre line."""
    world = load_map(TOWN, seed=1)
    centre = world.roads[0].path
    assert all(abs(centre.locate(p)[1] + 1.75) < 0.02 for p in world.route.points)
