"""Tests for importing Waymo scenes, on small scenes built here: no Waymo data is needed."""

import math
import struct

import pytest

pytest.importorskip("google.protobuf", reason="needs uv sync --group waymo")

from hilsim.drive import DRIVERS, drive_headless  # noqa: E402
from hilsim.mapfile import load_map  # noqa: E402
from hilsim.path import Path  # noqa: E402
from hilsim.waymo import import_all, new_files, read_records, scene_map, simplify  # noqa: E402
from hilsim.waymo_scenario_pb2 import Scenario, Track  # noqa: E402

STEPS, NOW = 91, 10  # a real scene: 9 s at 10 Hz, "now" 1 s in


def make_scenario(speed: float = 6.0, others: int = Track.TYPE_PEDESTRIAN) -> Scenario:
    """Return a scene: a straight 200 m lane, the Waymo car driving it at speed, one other."""
    scenario = Scenario(scenario_id="abc123", current_time_index=NOW, sdc_track_index=0)
    scenario.timestamps_seconds.extend(i / 10 for i in range(STEPS))
    lane = scenario.map_features.add(id=1).lane
    for x in range(1000, 1201, 1):  # a point every metre, all on a line: simplify keeps 2
        lane.polyline.add(x=x, y=500.0)
    edge = scenario.map_features.add(id=2).road_edge
    edge.polyline.add(x=1000, y=498.15)
    edge.polyline.add(x=1200, y=498.15)
    car = scenario.tracks.add(id=7, object_type=Track.TYPE_VEHICLE)
    for i in range(STEPS):
        car.states.add(
            center_x=1010 + speed * (i - NOW) / 10,
            center_y=500.0,
            length=4.5,
            width=1.8,
            heading=0.0,
            velocity_x=speed,
            velocity_y=0.0,
            valid=True,
        )
    other = scenario.tracks.add(id=8, object_type=others)
    for i in range(STEPS):
        other.states.add(center_x=1100, center_y=505, length=0.5, width=0.5, valid=i > 20)
    return scenario


def write_file(path, scenarios: list[Scenario]) -> None:
    """Write scenes as a TFRecord file: length, check, data, check (the checks are zeros)."""
    with open(path, "wb") as stream:
        for scenario in scenarios:
            data = scenario.SerializeToString()
            stream.write(struct.pack("<Q", len(data)) + b"\0" * 4 + data + b"\0" * 4)


def test_records_come_back_as_written(tmp_path):
    """The reader gives back each record's bytes, and fails on a file cut short."""
    file = tmp_path / "x.tfrecord-00000-of-00001"
    write_file(file, [make_scenario(), make_scenario(speed=3)])
    records = list(read_records(file))
    assert [Scenario.FromString(r).scenario_id for r in records] == ["abc123", "abc123"]
    file.write_bytes(file.read_bytes()[:-10])
    with pytest.raises(ValueError, match="cut short"):
        list(read_records(file))


def test_simplify_keeps_corners_and_drops_points_on_a_line():
    """Points on a straight line go; the corner of an L stays."""
    line = [(float(x), 0.0) for x in range(10)]
    assert simplify(line) == [(0.0, 0.0), (9.0, 0.0)]
    ell = [*line, (9.0, 5.0)]
    assert simplify(ell) == [(0.0, 0.0), (9.0, 0.0), (9.0, 5.0)]


def test_a_scene_becomes_a_map_around_the_waymo_car():
    """The Waymo car starts at (0, 0) with its speed; its path is the route and goal."""
    data, why = scene_map(make_scenario(), "waymo-validation-00000-000")
    assert why == ""
    assert data["start"] == {"x": 0.0, "y": 0.0, "heading": 0.0, "speed": 6.0}
    assert data["destination"] == {"x": 48.0, "y": 0.0}
    assert data["lanes"][0]["points"] == [[-10.0, 0.0], [190.0, 0.0]]
    assert data["markings"][0]["kind"] == "edge"
    walker = data["replays"][0]
    assert walker["kind"] == "pedestrian" and walker["states"][0] is None
    assert walker["states"][-1][:2] == [90.0, 5.0] and len(walker["states"]) == STEPS - NOW
    drive = data["recorded_drive"]  # what a new driver copies: the pose and velocity each 0.1 s
    assert len(drive) == STEPS - NOW
    assert drive[0] == [0.0, 0.0, 0.0, 6.0, 0.0] and drive[-1] == [48.0, 0.0, 0.0, 6.0, 0.0]


def add_lane(scenario: Scenario, number: int, points: list) -> None:
    """Add a lane with a point every half metre, as Waymo's have, through the given corners."""
    lane, path = scenario.map_features.add(id=number).lane, Path(points)
    for i in range(int(path.length * 2) + 1):
        x, y, _ = path.at(i / 2)
        lane.polyline.add(x=x, y=y)


def show(scenario: Scenario, lane: int, colors: list[int]) -> None:
    """Let a lane's light show these Waymo states, one per 0.1 s from "now" on."""
    while len(scenario.dynamic_map_states) < STEPS:
        scenario.dynamic_map_states.add()
    for i, state in enumerate(colors):
        scenario.dynamic_map_states[NOW + i].lane_states.add(lane=lane, state=state)


def test_the_light_of_the_lane_we_drive_is_imported():
    """Three lanes start at the same stop line, 20 m ahead: straight on (ours), left and right.
    Ours is red, then green; a light from the other side of the crossing is not ours."""
    scenario = make_scenario()
    line = (1030, 500)
    add_lane(scenario, 11, [line, (1055, 500)])
    add_lane(scenario, 12, [line, (1042, 503), (1050, 520)])
    add_lane(scenario, 13, [line, (1040, 497), (1045, 480)])
    add_lane(scenario, 14, [(1050, 501.5), (1025, 501.5)])
    show(scenario, 11, [4] * 30 + [6] * 20)
    for other in (12, 13, 14):
        show(scenario, other, [6] * 30 + [4] * 20)
    data, _ = scene_map(scenario, "waymo-x")
    light = [[0.0, "red"], [3.0, "green"], [5.0, None]]
    assert data["signals"] == [{"x": 20.0, "y": 0.0, "light": light}]


@pytest.mark.parametrize(
    ("states", "light"),
    [
        ([1, 1, 2, 2, 3], [[0.0, "red"], [0.2, "yellow"], [0.4, "green"], [0.5, None]]),  # arrows
        ([0, 0, 4, 0, 4, 6], [[0.2, "red"], [0.5, "green"], [0.6, None]]),  # a short gap is filled
        ([8, 5, 8, 5], [[0.0, "yellow"], [0.4, None]]),  # flashing yellow
    ],
)
def test_a_light_becomes_its_changes_of_colour(states, light):
    """A gap keeps the colour before it; after the last sight of it nobody knows."""
    scenario = make_scenario()
    add_lane(scenario, 11, [(1030, 500), (1055, 500)])
    show(scenario, 11, states)
    assert scene_map(scenario, "waymo-x")[0]["signals"][0]["light"] == light


def test_stop_signs_are_imported_and_a_light_nobody_saw_is_not():
    """A sign has no light in the map. Not ours: a sign of the lane beside ours, and one whose
    line is under our nose at the start, where no driver could still stop."""
    scenario = make_scenario()
    add_lane(scenario, 11, [(1030, 500), (1040, 500)])
    add_lane(scenario, 12, [(1045, 502.4), (1055, 502.4)])
    add_lane(scenario, 13, [(1050, 500), (1056, 500)])
    scenario.map_features.add(id=21).stop_sign.lane.extend([11])
    scenario.map_features.add(id=22).stop_sign.lane.extend([12])
    add_lane(scenario, 14, [(1012, 500), (1025, 500)])
    scenario.map_features.add(id=23).stop_sign.lane.extend([14])
    show(scenario, 13, [0] * 20)
    assert scene_map(scenario, "waymo-x")[0]["signals"] == [{"x": 20.0, "y": 0.0}]


def test_the_route_goes_where_the_waymo_car_crawled():
    """Below 1 m/s it moves under 10 cm a step; the route still goes round with it."""
    scenario = make_scenario()
    for i, state in enumerate(scenario.tracks[0].states[51:]):  # the last 4 s: round something
        state.center_x = 1034.6 + 0.03 * i
        state.center_y = 500 + 1.2 * math.sin(math.pi * i / 39)
    data, _ = scene_map(scenario, "waymo-x")
    route = Path([tuple(p) for p in data["route"]])
    assert max(route.project(tuple(state[:2]))[1] for state in data["recorded_drive"]) < 0.2


def test_a_scene_must_be_long_enough_to_be_driven():
    """The run is won 4 m before the goal, so a 6 m scene would be won almost at once."""
    assert scene_map(make_scenario(speed=0.8), "waymo-x")[1] == "the Waymo car barely moves"
    assert scene_map(make_scenario(speed=1.2), "waymo-x")[1] == ""


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda s: s.tracks[0].states[NOW].ClearField("valid"), "not seen at the start"),
        (lambda s: s.tracks[0].states[50].MergeFrom(Track().states.add(velocity_x=30)), "faster"),
        (
            lambda s: [st.MergeFrom(st.__class__(center_x=1010)) for st in s.tracks[0].states],
            "barely moves",
        ),
        (lambda s: s.tracks[0].states[50].MergeFrom(Track().states.add(velocity_x=-2)), "reverses"),
        (
            lambda s: [
                st.MergeFrom(st.__class__(center_y=530)) for st in s.tracks[0].states[40:60]
            ],
            "leaves the lanes",
        ),
        (
            lambda s: [st.MergeFrom(st.__class__(center_y=501.5)) for st in s.tracks[0].states],
            "starts partly outside every lane",
        ),
        (
            lambda s: [
                st.MergeFrom(st.__class__(center_x=1012, center_y=500, valid=True))
                for st in s.tracks[1].states[NOW : NOW + 2]
            ],
            "starts touching",
        ),
    ],
)
def test_scenes_we_cannot_drive_are_skipped_with_the_reason(change, why):
    """A scene is skipped, and says why, when our car could not drive it."""
    scenario = make_scenario()
    change(scenario)
    data, reason = scene_map(scenario, "waymo-x")
    assert data is None and why in reason


def test_other_objects_are_skipped():
    """Tracks of type "other" are not replayed."""
    data, _ = scene_map(make_scenario(others=Track.TYPE_OTHER), "waymo-x")
    assert data["replays"] == []


def test_import_all_writes_maps_the_simulator_drives(tmp_path):
    """Imported maps load, and the scripted driver arrives on them."""
    data, out = tmp_path / "data", tmp_path / "maps"
    data.mkdir(), out.mkdir()
    write_file(data / "validation.tfrecord-00003-of-00150", [make_scenario(), make_scenario(0)])
    calls = []
    results = import_all(data, out, lambda done, total: calls.append((done, total)))
    assert results == {"imported": 1, "the Waymo car barely moves": 1}
    assert calls[-1] == (1, 1)  # files done, of all the new files
    files = sorted(p.name for p in out.iterdir())
    assert files == ["waymo-validation-00003-000.yaml"]
    world = load_map(out / files[0], seed=1)
    assert world.name.startswith("waymo validation-00003-000")
    assert math.isclose(world.cruise_speed, 6.0)
    assert drive_headless(world, DRIVERS["scripted"](world)) == "arrived"


def test_an_import_can_be_stopped(tmp_path):
    """When progress returns False, the files not started yet are left for the next import."""
    data, out = tmp_path / "data", tmp_path / "maps"
    data.mkdir()
    for n in range(40):
        write_file(data / f"validation.tfrecord-{n:05d}-of-00150", [make_scenario()])
    import_all(data, out, lambda done, total: False)
    assert len(new_files(data, out)) > 0
    assert import_all(data, out)["imported"] > 0 and new_files(data, out) == []


def test_a_second_import_adds_only_new_files_and_a_bad_file_does_not_stop_it(tmp_path):
    """Files already imported are left alone, a damaged file is reported, the rest go in."""
    data, out = tmp_path / "data", tmp_path / "maps"
    data.mkdir()
    write_file(data / "validation.tfrecord-00001-of-00150", [make_scenario()])
    assert import_all(data, out) == {"imported": 1}
    first = out / "waymo-validation-00001-000.yaml"
    first.write_text("untouched", encoding="utf-8")
    write_file(data / "validation.tfrecord-00002-of-00150", [make_scenario()])
    (data / "validation.tfrecord-00003-of-00150").write_bytes(b"cut short")
    (data / "validation.tfrecord-00004-of-00150_.gstmp").write_bytes(b"still downloading")
    results = import_all(data, out)
    assert results["imported"] == 1 and sum(results.values()) == 2
    assert any("validation.tfrecord-00003" in reason for reason in results)
    assert first.read_text(encoding="utf-8") == "untouched"
    assert (out / "waymo-validation-00002-000.yaml").exists()
