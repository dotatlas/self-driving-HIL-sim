"""Import scenes from the Waymo Open Motion Dataset as ordinary maps (SPEC-sim, real scenes).

Each scene in a Waymo file becomes one YAML map in maps/local/ (gitignored: Waymo's license
forbids sharing the data). The simulation then reads it like any other map; only this module
needs protobuf (uv sync --group waymo).
"""

import math
import os
import random
import struct
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor, wait
from pathlib import Path

import yaml

from hilsim.car import CarParams
from hilsim.geometry import Point, project_on_segment
from hilsim.mapfile import MapError, build_world
from hilsim.path import Path as Line
from hilsim.world import ARRIVAL_RADIUS

LANE_WIDTH = 3.7  # m. shortcut: one width for every lane; read the boundary lines if needed
SIMPLIFY_M = 0.05  # a point within this of the straight line past it is dropped
MIN_ROUTE_M = 2 * ARRIVAL_RADIUS  # a shorter scene is skipped: it would be won almost at once
STEP_S = 0.1  # Waymo records 10 states a second
PREFIX = "waymo-"  # every imported map's file name starts with this
LINE_COLORS = {1: "white", 2: "white", 3: "white", 4: "yellow", 5: "yellow"}
LINE_COLORS |= {6: "yellow", 7: "yellow", 8: "yellow"}
DASHED_LINES = {1, 4, 5}  # broken single white, broken single and double yellow
KINDS = {1: "vehicle", 2: "pedestrian", 3: "cyclist"}  # type 4, "other", is skipped
# Arrows, then round lights, then flashing yellow. Not here: 0, not seen, and 7, flashing red.
LIGHT_COLORS = {1: "red", 2: "yellow", 3: "green", 4: "red", 5: "yellow", 6: "green", 8: "yellow"}
CROSSING_M = 10.0  # two stop lines closer than this along the route are the same crossing
CORNER_CUT_M = 5.0  # a car that cuts the corner is at most this far from its lane's centre
BIKE_LANE = 3
DUMPER = getattr(yaml, "CSafeDumper", yaml.SafeDumper)


def read_records(file: Path) -> Iterator[bytes]:
    """Yield each record of a TFRecord file: an 8-byte length, a 4-byte check, the data, a check.

    shortcut: the checks (masked CRC-32C) are not verified; a damaged scene fails in the
    protobuf parse or in the map's validation instead.
    """
    with open(file, "rb") as stream:
        while header := stream.read(12):
            if len(header) < 12:
                raise ValueError(f"{file.name}: cut short inside a record header")
            (length,) = struct.unpack("<Q", header[:8])
            data = stream.read(length)
            if len(data) < length or len(stream.read(4)) < 4:
                raise ValueError(f"{file.name}: cut short inside a record")
            yield data


def simplify(points: list[Point], tolerance: float = SIMPLIFY_M) -> list[Point]:
    """Return the points without those that lie within tolerance of a straight line past them."""
    kept, since = [points[0]], 0
    for i in range(1, len(points) - 1):
        a, b = kept[-1], points[i + 1]
        if any(project_on_segment(p, a, b)[1] > tolerance for p in points[since + 1 : i + 1]):
            kept.append(points[i])
            since = i
    return [*kept, points[-1]]


def light_changes(colors: list[str | None]) -> list[list]:
    """Return when a light shows what, [second, color], from its color at each 0.1 s.

    It keeps its color through a gap (None); after the last sight of it nobody knows (null).
    """
    changes = []
    for i, color in enumerate(colors):
        if color and (not changes or color != changes[-1][1]):
            changes.append([round(i * STEP_S, 1), color])
    if changes:
        last = max(i for i, color in enumerate(colors) if color)
        changes.append([round((last + 1) * STEP_S, 1), None])
    return changes


def route_signals(signals: list[tuple[list[Point], dict]], route: Line) -> list[dict]:
    """Return the lights and stop signs on our route, as the map file wants them.

    signals holds (lane, light), for Waymo ties each to the lane that starts at its stop line.
    Several lanes start at one line (left, straight, right): ours is the one our route follows.
    """
    ours = []
    nose = CarParams().length / 2  # a line behind it at the start is already crossed
    for lane, light in signals:
        along, beside = route.project(lane[0])
        if beside > LANE_WIDTH / 2 or not nose < along < route.length:
            continue  # we do not drive over this stop line
        driven = [route.project(p) for p in lane[1:60]]  # its first 30 m, as far as we get
        driven = [(there, gap) for there, gap in driven if there < route.length]
        if driven and driven[-1][0] > along:  # else it runs the other way
            ours.append((max(gap for _, gap in driven), along, lane[0], light))
    kept: dict[float, dict] = {}
    for gap, along, (x, y), light in sorted(ours, key=lambda found: found[0]):  # best fit first
        if gap < CORNER_CUT_M and all(abs(along - other) > CROSSING_M for other in kept):
            kept[along] = {"x": x, "y": y, **light}
    return [kept[along] for along in sorted(kept)]


def scene_map(scenario, name: str) -> tuple[dict | None, str]:
    """Return (map data, "") for one Waymo scene, or (None, why it was skipped)."""
    now = scenario.current_time_index
    sdc = scenario.tracks[scenario.sdc_track_index]
    future = [s for s in sdc.states[now:] if s.valid]
    if not sdc.states[now].valid:
        return None, "the Waymo car is not seen at the start"
    here = sdc.states[now]
    x0, y0 = here.center_x, here.center_y

    def at(x: float, y: float) -> list[float]:
        """Return a point moved so the Waymo car starts at (0, 0), to the cm."""
        return [round(x - x0, 2), round(y - y0, 2)]

    def states_of(track) -> list:
        """Return a track's states from now on: [x, y, heading, vx, vy], None where not seen."""
        return [
            [*at(s.center_x, s.center_y)]
            + [round(s.heading, 3), round(s.velocity_x, 2), round(s.velocity_y, 2)]
            if s.valid
            else None
            for s in track.states[now:]
        ]

    if max(math.hypot(s.velocity_x, s.velocity_y) for s in future) > CarParams().top_speed:
        return None, "the Waymo car drives faster than our top speed"
    ahead = [
        s.velocity_x * math.cos(s.heading) + s.velocity_y * math.sin(s.heading) for s in future
    ]
    if min(ahead) < -0.3:
        return None, "the Waymo car reverses, which our car cannot"
    route = [at(x0, y0)]
    for s in future:  # a car that stands still jitters by a few cm: that is not a route
        if math.dist(p := at(s.center_x, s.center_y), route[-1]) >= 0.1:
            route.append(p)
    length = sum(math.dist(a, b) for a, b in zip(route, route[1:], strict=False))
    if length < MIN_ROUTE_M:
        return None, "the Waymo car barely moves"
    recorded = route  # every recorded point, for the lane check below
    route = [list(p) for p in simplify([tuple(p) for p in route])]
    span = (len(sdc.states) - 1 - now) * STEP_S

    lanes, markings, centres, signed = [], [], {}, []
    for feature in scenario.map_features:
        kind = feature.WhichOneof("feature_data")
        if kind == "lane":
            centres[feature.id] = [tuple(at(p.x, p.y)) for p in feature.lane.polyline]
        elif kind == "stop_sign":
            signed += [(lane, {}) for lane in feature.stop_sign.lane]
        if kind == "lane" and feature.lane.type != BIKE_LANE and len(feature.lane.polyline) > 1:
            points = simplify([tuple(at(p.x, p.y)) for p in feature.lane.polyline])
            if math.dist(points[0], points[-1]) > 0.1:
                lanes.append({"width": LANE_WIDTH, "points": [list(p) for p in points]})
        elif kind in ("road_line", "road_edge"):
            line = getattr(feature, kind)
            if len(line.polyline) > 1:
                points = simplify([tuple(at(p.x, p.y)) for p in line.polyline])
                color = "edge" if kind == "road_edge" else LINE_COLORS.get(line.type, "white")
                dashed = kind == "road_line" and line.type in DASHED_LINES
                markings.append(
                    {"kind": color, "dashed": dashed, "points": [list(p) for p in points]}
                )
        elif kind == "crosswalk" and len(feature.crosswalk.polygon) > 2:
            corners = [at(p.x, p.y) for p in feature.crosswalk.polygon]
            markings.append(
                {"kind": "crosswalk", "dashed": False, "points": [*corners, corners[0]]}
            )

    replays = []
    for i, track in enumerate(scenario.tracks):
        if i == scenario.sdc_track_index or track.object_type not in KINDS:
            continue
        seen = [s for s in track.states[now:] if s.valid]
        if not seen:
            continue
        replays.append(
            {
                "kind": KINDS[track.object_type],
                "length": round(max(seen[0].length, 0.3), 2),
                "width": round(max(seen[0].width, 0.3), 2),
                "states": states_of(track),
            }
        )

    seen_lights = [
        {light.lane: LIGHT_COLORS.get(light.state) for light in step.lane_states}
        for step in scenario.dynamic_map_states[now:]
    ]
    for lane in sorted({lane for step in seen_lights for lane in step}):
        if light := light_changes([step.get(lane) for step in seen_lights]):
            signed.append((lane, {"light": light}))
    signals = [(centres[lane], light) for lane, light in signed if centres.get(lane)]

    data = {
        "name": f"waymo {name.removeprefix(PREFIX)} ({scenario.scenario_id})",
        "sidewalk_width": 0.0,
        "lanes": lanes,
        "markings": markings,
        "signals": route_signals(signals, Line([tuple(p) for p in route])),
        "replays": replays,
        "start": {
            "x": 0.0,
            "y": 0.0,
            "heading": round(here.heading, 3),
            "speed": round(math.hypot(here.velocity_x, here.velocity_y), 2),
        },
        "destination": {"x": route[-1][0], "y": route[-1][1]},
        "route": route,
        "recorded_drive": states_of(sdc),
        "cruise_speed": round(min(CarParams().top_speed, max(1.0, length / span)), 2),
    }
    try:
        world = build_world(data, random.Random(0))
    except MapError as error:
        return None, f"it does not load: {error}"
    if not all(any(road.contains(tuple(p)) for road in world.roads) for p in recorded):
        return None, "the Waymo car's path leaves the lanes"
    first = world.check()
    if first.off_road:
        return None, "the Waymo car starts partly outside every lane"
    if first.hit is not None:
        return None, "the Waymo car starts touching another road user"
    return data, ""


def shard(file: Path) -> str:
    """Return a Waymo file's short name, which its maps' names start with: validation-00000."""
    return file.name.replace(".tfrecord", "").split("-of-")[0]


def import_file(file: Path, out: Path) -> Counter:
    """Write each usable scene of one Waymo file into out; return how many were imported or why
    others were skipped. The maps are written last, so a stopped import is redone next time."""
    from hilsim.waymo_scenario_pb2 import Scenario  # protobuf is needed only here

    out.mkdir(parents=True, exist_ok=True)
    results: Counter = Counter()
    maps = {}
    for n, record in enumerate(read_records(file)):
        name = f"{PREFIX}{shard(file)}-{n:03d}"
        data, why = scene_map(Scenario.FromString(record), name)
        if data is None:
            results[why] += 1
        else:
            maps[name] = yaml.dump(data, Dumper=DUMPER, default_flow_style=None, sort_keys=False)
            results["imported"] += 1
    for name, text in maps.items():
        (out / f"{name}.yaml").write_text(text, encoding="utf-8")
    return results


def waymo_files(data: Path) -> list[Path]:
    """Return the Waymo scene files in a folder, without half-downloaded ones (.gstmp)."""
    return sorted(p for p in data.glob("*.tfrecord*") if p.suffix != ".gstmp")


def new_files(data: Path, out: Path) -> list[Path]:
    """Return the Waymo files in data that have no maps in out yet."""
    have = {p.stem.removeprefix(PREFIX).rsplit("-", 1)[0] for p in out.glob(f"{PREFIX}*.yaml")}
    return [file for file in waymo_files(data) if shard(file) not in have]


def import_all(data: Path, out: Path, progress: Callable | None = None) -> Counter:
    """Import every Waymo file in data that has no maps in out yet, several files at once.

    progress(files done, files to do) is called about 10 times a second, so the window stays
    alive; when it returns False, only the files being read now are finished.
    A file that cannot be read is counted with its error, and the others go on.
    To import everything again, delete the waymo-*.yaml maps first.
    """
    new = new_files(data, out)
    results: Counter = Counter()
    with ProcessPoolExecutor(max(1, (os.cpu_count() or 2) // 2)) as pool:
        jobs = {pool.submit(import_file, file, out): file for file in new}
        waiting = set(jobs)
        while waiting:
            finished, waiting = wait(waiting, timeout=0.1)
            for job in finished:
                error = job.exception()
                results += Counter([f"{jobs[job].name}: {error}"]) if error else job.result()
            if progress and progress(len(new) - len(waiting), len(new)) is False:
                pool.shutdown(cancel_futures=True)
                break
    return results
