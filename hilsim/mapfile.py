"""Load a map from YAML, check every field, and build the world from it.

Every mistake fails here, at load, with the file and the field named, so the simulation can
trust every map it gets.
"""

import math
import random
from pathlib import Path as FilePath
from typing import Any

import yaml

from hilsim.car import Car
from hilsim.geometry import Point
from hilsim.path import Path
from hilsim.sensors import default_sensors
from hilsim.things import Building, Obstacle, Pedestrian, Thing
from hilsim.world import Road, World

TOP_KEYS = {"name", "roads", "sidewalk_width", "buildings", "obstacles", "pedestrians"}
TOP_KEYS |= {"start", "destination", "route"}
RECT_KEYS = {"x", "y", "length", "width", "heading"}


class MapError(ValueError):
    """A map file that cannot be used, with the reason."""


def load_map(file: FilePath | str, seed: int) -> World:
    """Return the world in a map file, with the car's sensors. The seed sets all randomness."""
    file = FilePath(file)
    try:
        data = yaml.safe_load(file.read_text(encoding="utf-8"))
        world = build_world(data, random.Random(seed))
    except MapError as error:
        raise MapError(f"{file.name}: {error}") from None
    except yaml.YAMLError as error:
        raise MapError(f"{file.name}: not valid YAML: {error}") from None
    world.car.sensors = default_sensors()
    # A separate generator, so adding a sensor never moves the pedestrians.
    world.noise = random.Random(f"sensor noise {seed}")
    return world


def build_world(data: Any, rng: random.Random) -> World:
    """Check the parsed YAML and turn it into a World. load_map calls it."""
    table(data, "map", TOP_KEYS)
    roads = [road(r, f"roads[{i}]") for i, r in enumerate(items(data, "roads", min_count=1))]
    things: list[Thing] = []
    for i, b in enumerate(items(data, "buildings")):
        things.append(Building(*rect(b, f"buildings[{i}]")))
    for i, o in enumerate(items(data, "obstacles")):
        things.append(Obstacle(*rect(o, f"obstacles[{i}]")))
    for i, p in enumerate(items(data, "pedestrians")):
        things.append(pedestrian(p, f"pedestrians[{i}]", rng))

    start = table(require(data, "start", "map"), "start", {"x", "y", "heading"})
    car = Car(
        number(start, "x", "start"),
        number(start, "y", "start"),
        number(start, "heading", "start", default=0.0),
    )
    end = table(require(data, "destination", "map"), "destination", {"x", "y"})
    destination = (number(end, "x", "destination"), number(end, "y", "destination"))
    for where, p in (("start", (car.x, car.y)), ("destination", destination)):
        if not any(r.contains(p) for r in roads):
            raise MapError(f"{where}: not on a road")

    return World(
        roads=roads,
        things=things,
        car=car,
        route=Path(points(data, "route", "map")),
        destination=destination,
        sidewalk_width=number(data, "sidewalk_width", "map", default=2.0, minimum=0.0),
        name=str(data.get("name", "unnamed")),
    )


def road(data: Any, where: str) -> Road:
    """Return a Road from its table: a centre line and a width."""
    table(data, where, {"width", "points"})
    return Road(Path(points(data, "points", where)), number(data, "width", where, positive=True))


def rect(data: Any, where: str) -> tuple[float, float, float, float, float]:
    """Return (x, y, heading, length, width) from a rectangle's table."""
    table(data, where, RECT_KEYS)
    return (
        number(data, "x", where),
        number(data, "y", where),
        number(data, "heading", where, default=0.0),
        number(data, "length", where, positive=True),
        number(data, "width", where, positive=True),
    )


def pedestrian(data: Any, where: str, rng: random.Random) -> Pedestrian:
    """Return a pedestrian on its path, at a random place and direction from the seed."""
    table(data, where, {"speed", "path"})
    path = Path(points(data, "path", where))
    speed = number(data, "speed", where, minimum=0.0)
    return Pedestrian.on_path(path, speed, rng.uniform(0, path.length), rng.choice((1, -1)))


def table(data: Any, where: str, allowed: set[str]) -> dict:
    """Return data if it is a table with only allowed keys, so a typo like 'widht' fails."""
    if not isinstance(data, dict):
        raise MapError(f"{where}: must be a table of keys and values")
    for key in data:
        if key not in allowed:
            raise MapError(f"{where}: unknown key '{key}'")
    return data


def require(data: dict, key: str, where: str) -> Any:
    """Return data[key], or fail naming the missing key."""
    if key not in data:
        raise MapError(f"{key}: missing" if where == "map" else f"{where}.{key}: missing")
    return data[key]


def items(data: dict, key: str, min_count: int = 0) -> list:
    """Return the list under key (empty when absent and allowed)."""
    value = data.get(key, [])
    if not isinstance(value, list):
        raise MapError(f"{key}: must be a list")
    if len(value) < min_count:
        raise MapError(f"{key}: needs at least {min_count}")
    return value


def number(
    data: dict,
    key: str,
    where: str,
    default: float | None = None,
    positive: bool = False,
    minimum: float | None = None,
) -> float:
    """Return data[key] as a float, checked to be a finite number within its limits."""
    if key not in data and default is not None:
        return default
    value = require(data, key, where)
    label = key if where == "map" else f"{where}.{key}"
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise MapError(f"{label}: must be a number, got {value!r}")
    if positive and value <= 0:
        raise MapError(f"{label}: must be > 0, got {value}")
    if minimum is not None and value < minimum:
        raise MapError(f"{label}: must be >= {minimum}, got {value}")
    return float(value)


def points(data: dict, key: str, where: str) -> list[Point]:
    """Return a list of at least 2 [x, y] points as tuples."""
    label = key if where == "map" else f"{where}.{key}"
    value = require(data, key, where)
    if not isinstance(value, list) or len(value) < 2:
        raise MapError(f"{label}: needs at least 2 [x, y] points")
    result = []
    for i, p in enumerate(value):
        if not (isinstance(p, list) and len(p) == 2):
            raise MapError(f"{label}[{i}]: must be [x, y]")
        result.append((number({"x": p[0]}, "x", label), number({"y": p[1]}, "y", label)))
    return result
