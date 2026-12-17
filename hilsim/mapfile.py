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
from hilsim.things import Building, Obstacle, Pedestrian, Thing, Vehicle
from hilsim.world import Road, World

TOP_KEYS = {"name", "roads", "sidewalk_width", "buildings", "obstacles", "pedestrians"}
TOP_KEYS |= {"vehicles", "start", "destination", "route"}
RECT_KEYS = {"x", "y", "length", "width", "heading"}
MAX_CURL = 0.5  # 1/m: a 2 m radius, sharper than any road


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
    for i, v in enumerate(items(data, "vehicles")):  # after the walkers, so they keep their places
        things.append(vehicle(v, f"vehicles[{i}]", roads, rng))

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
        route=route(data, roads, destination),
        destination=destination,
        sidewalk_width=number(data, "sidewalk_width", "map", default=2.0, minimum=0.0),
        name=str(data.get("name", "unnamed")),
    )


def road(data: Any, where: str) -> Road:
    """Return a Road from its table: a width, a start pose and pieces of length and curl."""
    table(data, where, {"width", "lanes", "start", "pieces"})
    start = table(require(data, "start", where), f"{where}.start", {"x", "y", "heading"})
    pieces = items(data, "pieces", min_count=1, where=where)
    path = Path.from_pieces(
        number(start, "x", f"{where}.start"),
        number(start, "y", f"{where}.start"),
        number(start, "heading", f"{where}.start", default=0.0),
        [piece(p, f"{where}.pieces[{i}]") for i, p in enumerate(pieces)],
    )
    lanes = data.get("lanes", 1)
    if isinstance(lanes, bool) or not isinstance(lanes, int) or lanes < 1:
        raise MapError(f"{where}.lanes: must be a whole number >= 1, got {lanes!r}")
    return Road(path, number(data, "width", where, positive=True), lanes)


def piece(data: Any, where: str) -> tuple[float, float, float]:
    """Return (length, curl at start, curl at end); curl is one number or [start, end]."""
    table(data, where, {"length", "curl"})
    length = number(data, "length", where, positive=True)
    curl = data.get("curl", 0.0)
    if isinstance(curl, list) and len(curl) == 2:
        ends = [number({"curl": c}, "curl", where) for c in curl]
    elif isinstance(curl, list):
        raise MapError(f"{where}.curl: must be a number or [start, end]")
    else:
        ends = [number(data, "curl", where, default=0.0)] * 2
    if max(abs(c) for c in ends) > MAX_CURL:
        raise MapError(f"{where}.curl: too sharp, more than {MAX_CURL} (a 2 m radius)")
    return length, ends[0], ends[1]


def route(data: dict, roads: list[Road], destination: Point) -> Path:
    """Return the route: the right-hand lanes of the listed roads, end to end, cut at the goal.

    shortcut: the map lists the roads to follow; a map search over a road graph comes with
    junctions (A6).
    """
    points: list[Point] = []
    for i, index in enumerate(items(data, "route", min_count=1)):
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(roads):
            raise MapError(f"route[{i}]: no road {index!r}")
        points += roads[index].lane(forward=True).points[1 if points else 0 :]
    path = Path(points)
    return path.until(path.project(destination)[0])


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


def vehicle(data: Any, where: str, roads: list[Road], rng: random.Random) -> Vehicle:
    """Return a vehicle in a road's lane (ours or oncoming), at a random place from the seed."""
    table(data, where, {"road", "lane", "speed"})
    index = data.get("road", 0)
    if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(roads):
        raise MapError(f"{where}.road: no road {index!r}")
    lane = data.get("lane", "oncoming")
    if lane not in ("ours", "oncoming"):
        raise MapError(f"{where}.lane: must be ours or oncoming, got {lane!r}")
    path = roads[index].lane(forward=lane == "ours")
    speed = number(data, "speed", where, minimum=0.0)
    return Vehicle.on_lane(path, speed, rng.uniform(0, path.length))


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


def items(data: dict, key: str, min_count: int = 0, where: str = "map") -> list:
    """Return the list under key (empty when absent and allowed)."""
    value = data.get(key, [])
    label = key if where == "map" else f"{where}.{key}"
    if not isinstance(value, list):
        raise MapError(f"{label}: must be a list")
    if len(value) < min_count:
        raise MapError(f"{label}: needs at least {min_count}")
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
