"""Load a map from YAML, check every field, and build the world from it.

Every mistake fails here, at load, with the file and the field named, so the simulation can
trust every map it gets.
"""

import math
import random
from pathlib import Path as FilePath
from typing import Any

import yaml

from hilsim.car import Car, clamp
from hilsim.geometry import Point
from hilsim.path import Path
from hilsim.sensors import default_sensors
from hilsim.things import Building, Obstacle, Pedestrian, Replay, Thing, Vehicle
from hilsim.world import ARRIVAL_RADIUS, Marking, Road, Signal, World

TOP_KEYS = {"name", "roads", "sidewalk_width", "buildings", "obstacles", "pedestrians"}
TOP_KEYS |= {"vehicles", "start", "destination", "route"}
TOP_KEYS |= {"signals", "lanes", "markings", "replays"}
TOP_KEYS |= {"cruise_speed", "recorded_drive"}  # recorded scenes
MARKING_KINDS = ("crosswalk", "edge", "white", "yellow")
REPLAY_KINDS = ("cyclist", "pedestrian", "vehicle")
LIGHT_COLORS = ("red", "yellow", "green", None)  # None: nobody sees the light
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # the C loader, when PyYAML has it
RECT_KEYS = {"x", "y", "length", "width", "heading"}
MAX_CURL = 0.5  # 1/m: a 2 m radius, sharper than any road


class MapError(ValueError):
    """A map file that cannot be used, with the reason."""


def load_map(file: FilePath | str, seed: int) -> World:
    """Return the world in a map file, with the car's sensors. The seed sets all randomness."""
    file = FilePath(file)
    try:
        data = yaml.load(file.read_text(encoding="utf-8"), Loader=LOADER)
        world = build_world(data, random.Random(seed))
    except MapError as error:
        raise MapError(f"{file.name}: {error}") from None
    except OSError as error:
        raise MapError(f"{file.name}: {error.strerror}") from None
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise MapError(f"{file.name}: not valid YAML: {error}") from None
    world.car.sensors = default_sensors()
    # A separate generator, so adding a sensor never moves the pedestrians.
    world.noise = random.Random(f"sensor noise {seed}")
    return world


def build_world(data: Any, rng: random.Random) -> World:
    """Check the parsed YAML and turn it into a World. load_map calls it."""
    table(data, "map", TOP_KEYS)
    roads = [road(r, f"roads[{i}]") for i, r in enumerate(items(data, "roads"))]
    roads += [lane(r, f"lanes[{i}]") for i, r in enumerate(items(data, "lanes"))]
    if not roads:
        raise MapError("roads: needs at least 1 road or lane")
    things: list[Thing] = []
    for i, b in enumerate(items(data, "buildings")):
        things.append(Building(*rect(b, f"buildings[{i}]")))
    for i, o in enumerate(items(data, "obstacles")):
        things.append(Obstacle(*rect(o, f"obstacles[{i}]")))
    for i, p in enumerate(items(data, "pedestrians")):
        things.append(pedestrian(p, f"pedestrians[{i}]", rng))
    for i, v in enumerate(items(data, "vehicles")):  # after the walkers, so they keep their places
        things.append(vehicle(v, f"vehicles[{i}]", roads, rng))
    for i, r in enumerate(items(data, "replays")):
        things.append(replay(r, f"replays[{i}]"))

    start = table(require(data, "start", "map"), "start", {"x", "y", "heading", "speed"})
    car = Car(
        number(start, "x", "start"),
        number(start, "y", "start"),
        number(start, "heading", "start", default=0.0),
        number(start, "speed", "start", default=0.0, minimum=0.0),
    )
    recorded_drive = recorded_states(items(data, "recorded_drive"), "recorded_drive")
    car.steer = start_steer(recorded_drive, car)
    end = table(require(data, "destination", "map"), "destination", {"x", "y"})
    destination = (number(end, "x", "destination"), number(end, "y", "destination"))
    for where, p in (("start", (car.x, car.y)), ("destination", destination)):
        if not any(r.contains(p) for r in roads):
            raise MapError(f"{where}: not on a road")

    world = World(
        roads=roads,
        things=things,
        car=car,
        route=route(data, roads, destination),
        destination=destination,
        sidewalk_width=number(data, "sidewalk_width", "map", default=2.0, minimum=0.0),
        name=str(data.get("name", "unnamed")),
        markings=[marking(m, f"markings[{i}]") for i, m in enumerate(items(data, "markings"))],
        cruise_speed=number(data, "cruise_speed", "map", default=8.0, positive=True),
        recorded_drive=recorded_drive,
    )
    signals = [
        signal(s, f"signals[{i}]", world.route) for i, s in enumerate(items(data, "signals"))
    ]
    world.signals = sorted(signals, key=lambda s: s.along)
    if (gap := math.dist(world.route.points[-1], destination)) > ARRIVAL_RADIUS:
        raise MapError(f"destination: {gap:.0f} m from the route, so the car never arrives")
    if (left := world.route.length - world.start_progress) <= ARRIVAL_RADIUS:
        raise MapError(f"destination: only {left:.0f} m of route from the start to it")
    return world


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


def lane(data: Any, where: str) -> Road:
    """Return a one-way lane from its table: a width and its centre line, the way it is driven."""
    table(data, where, {"width", "points"})
    path = Path(points(data, "points", where))
    if path.length == 0:
        raise MapError(f"{where}.points: no length, all points are the same")
    return Road(path, number(data, "width", where, positive=True), one_way=True)


def marking(data: Any, where: str) -> Marking:
    """Return a drawn line, kerb or crosswalk from its table."""
    table(data, where, {"kind", "dashed", "points"})
    kind = data.get("kind")
    if kind not in MARKING_KINDS:
        raise MapError(f"{where}.kind: must be one of {MARKING_KINDS}, got {kind!r}")
    return Marking(kind, bool(data.get("dashed", False)), points(data, "points", where))


def signal(data: Any, where: str, route: Path) -> Signal:
    """Return a traffic light or, without a light, a stop sign: where its stop line crosses the
    route, and the light's [second, color] changes (null: nobody sees it from then on)."""
    table(data, where, {"x", "y", "light"})
    along, beside = route.project((number(data, "x", where), number(data, "y", where)))
    if beside > ARRIVAL_RADIUS:
        raise MapError(f"{where}: {beside:.0f} m from the route")
    if "light" not in data:
        return Signal(along)
    light = items(data, "light", min_count=1, where=where)
    for i, change in enumerate(light):
        label = f"{where}.light[{i}]"
        if not (isinstance(change, list) and len(change) == 2 and change[1] in LIGHT_COLORS):
            raise MapError(f"{label}: must be [second, color], with a color of {LIGHT_COLORS}")
        second = number({"s": change[0]}, "s", label, minimum=0.0)
        if i > 0 and second <= light[i - 1][0]:
            raise MapError(f"{label}: must come after the change before it")
    return Signal(along, light)


def replay(data: Any, where: str) -> Replay:
    """Return a recorded road user: its kind, size, and a state or null every 0.1 s."""
    table(data, where, {"kind", "length", "width", "states"})
    kind = data.get("kind")
    if kind not in REPLAY_KINDS:
        raise MapError(f"{where}.kind: must be one of {REPLAY_KINDS}, got {kind!r}")
    states = recorded_states(items(data, "states", min_count=1, where=where), f"{where}.states")
    length = number(data, "length", where, positive=True)
    return Replay.from_states(kind, length, number(data, "width", where, positive=True), states)


def start_steer(recorded_drive: list, car: Car) -> float:
    """Return the wheel angle a recorded car started with, from how fast it turned at first.

    A scene can begin in the middle of a turn; starting with straight wheels would run wide.
    """
    seen = [state for state in recorded_drive[:6] if state]  # the first half second
    if len(seen) < 2 or car.speed < 0.5:  # a car that stands still shows no turn
        return 0.0
    turned = math.remainder(seen[-1][2] - seen[0][2], math.tau)
    yaw_rate = turned / (0.1 * (len(seen) - 1))
    limit = car.params.max_steer
    return clamp(math.atan(car.params.wheelbase * yaw_rate / car.speed), -limit, limit)


def recorded_states(listed: list, where: str) -> list:
    """Return a recorded track's states, one per 0.1 s: [x, y, heading, vx, vy] or None."""
    states = []
    for i, state in enumerate(listed):
        label = f"{where}[{i}]"
        if state is None:
            states.append(None)
            continue
        if not (isinstance(state, list) and len(state) == 5):
            raise MapError(f"{label}: must be [x, y, heading, vx, vy] or null")
        states.append([number({"v": v}, "v", label) for v in state])
    return states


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
    """Return the route, cut at the goal: the right-hand lanes of the listed roads end to end,
    or, in a recorded scene, the [x, y] points of the path the real driver took.

    shortcut: the map lists the roads to follow; a map search over a road graph comes with
    junctions (A6).
    """
    listed = items(data, "route", min_count=1)
    if isinstance(listed[0], list):
        path = Path(points(data, "route", "map"))
        return path.until(path.project(destination)[0])
    joined: list[Point] = []
    for i, index in enumerate(listed):
        if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(roads):
            raise MapError(f"route[{i}]: no road {index!r}")
        joined += roads[index].lane(forward=True).points[1 if joined else 0 :]
    path = Path(joined)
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
