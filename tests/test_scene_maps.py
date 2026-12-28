"""Tests for the map tables that recorded scenes use: one-way lanes, markings and replays."""

import math

import pytest
import yaml

from hilsim.car import Car, Controls
from hilsim.drive import DRIVERS, drive_headless, drive_step
from hilsim.mapfile import MapError, load_map
from hilsim.path import Path
from hilsim.sensors import Lidar
from hilsim.things import Replay
from hilsim.world import TIME_LIMIT_S, Road, World

STILL = [0.0, 0.0, 0.0, 0.0, 0.0]  # x, y, heading, vx, vy


def scene(**changes) -> dict:
    """Return a small recorded-scene map: one straight one-way lane, a walker and a parked car."""
    data = {
        "name": "scene",
        "lanes": [{"width": 3.7, "points": [[-10, 0], [100, 0]]}],
        "markings": [{"kind": "edge", "dashed": False, "points": [[-10, -1.85], [100, -1.85]]}],
        "replays": [
            {"kind": "pedestrian", "length": 0.5, "width": 0.5, "states": [[30, 5, 0, 0, 0]] * 81},
            {"kind": "vehicle", "length": 4.5, "width": 1.8, "states": [None] * 81},
        ],
        "start": {"x": 0, "y": 0, "heading": 0, "speed": 5},
        "destination": {"x": 40, "y": 0},
        "route": [[0, 0], [40, 0]],
        "cruise_speed": 6.0,
    }
    data.update(changes)
    return data


def load(tmp_path, data: dict) -> World:
    """Write a map to a file and load it, as the window and the importer do."""
    file = tmp_path / "scene.yaml"
    file.write_text(yaml.safe_dump(data), encoding="utf-8")
    return load_map(file, seed=1)


def test_a_scene_map_loads_with_its_lanes_markings_and_replays(tmp_path):
    """The new tables load: a one-way lane, a drawn marking, replays, start speed and limits."""
    world = load(tmp_path, scene())
    assert len(world.roads) == 1 and world.roads[0].one_way
    assert world.markings[0].kind == "edge" and not world.markings[0].dashed
    assert [t.kind for t in world.things] == ["pedestrian", "vehicle"]
    assert world.car.speed == 5.0 and world.cruise_speed == 6.0
    assert world.route.length == pytest.approx(40.0)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"lanes": [{"width": 0, "points": [[0, 0], [9, 0]]}]}, "lanes[0].width: must be > 0"),
        ({"lanes": [], "roads": []}, "needs at least 1 road or lane"),
        ({"markings": [{"kind": "paint", "points": [[0, 0], [1, 0]]}]}, "markings[0].kind"),
        ({"replays": [{"kind": "dog", "length": 1, "width": 1, "states": [STILL]}]}, "kind"),
        ({"replays": [{"kind": "vehicle", "length": 1, "width": 1, "states": [[1, 2]]}]}, "[0]"),
        ({"route": [[0, 0]]}, "route: needs at least 2"),
        ({"start": {"x": 0, "y": 0, "speed": -1}}, "start.speed: must be >= 0"),
        ({"lanes": [{"width": 3.7, "points": [[0, 0], [0, 0]]}]}, "lanes[0].points: no length"),
        ({"route": [[0, 0], [30, 0]]}, "destination: 10 m from the route"),
        ({"signals": [{"x": 20, "y": 9}]}, "signals[0]: 9 m from the route"),
        ({"signals": [{"x": 20, "y": 0, "light": []}]}, "signals[0].light: needs at least 1"),
        ({"signals": [{"x": 20, "y": 0, "light": [[0, "blue"]]}]}, "signals[0].light[0]: must"),
        ({"signals": [{"x": 20, "y": 0, "light": [["red", 0]]}]}, "signals[0].light[0]: must"),
        (
            {"signals": [{"x": 20, "y": 0, "light": [[3, "red"], [2, "green"]]}]},
            "signals[0].light[1]: must come after",
        ),
    ],
)
def test_bad_scene_tables_fail_with_the_field_named(tmp_path, change, message):
    """Each kind of mistake in the new tables names its field."""
    with pytest.raises(MapError, match=message.replace("[", r"\[").replace("]", r"\]")):
        load(tmp_path, scene(**change))


def test_signals_load_in_the_order_the_route_meets_them(tmp_path):
    """A signal with a light is a traffic light; one without is a stop sign."""
    light = [[0, "red"], [6.4, "green"], [9.8, None]]
    signals = [{"x": 30, "y": 0.5}, {"x": 12, "y": 0, "light": light}]
    world = load(tmp_path, scene(signals=signals))
    assert [s.along for s in world.signals] == [12.0, 30.0]
    assert world.signals[0].light == light and world.signals[1].light is None
    assert load(tmp_path, scene()).signals == []


def test_a_replay_follows_its_states_and_is_absent_where_not_seen():
    """Between two samples it is halfway; before its first and after its last it is absent."""
    states = [None, [0, 0, 0, 10, 0], [1, 0, 0, 10, 0], None]
    thing = Replay.from_states("vehicle", 4.5, 1.8, states)
    assert not thing.present
    for _ in range(15):  # 0.15 s: halfway between the samples at 0.1 s and 0.2 s
        thing.step(0.01)
    assert thing.present and thing.x == pytest.approx(0.5) and thing.velocity() == (10, 0)
    for _ in range(10):
        thing.step(0.01)
    assert not thing.present


def test_a_replay_hidden_for_a_moment_is_still_there():
    """A gap between two seen states is filled in: a car hidden by a truck is not gone."""
    states = [[0, 0, 0, 10, 0], None, None, [3, 0, 0, 10, 0], None]
    thing = Replay.from_states("vehicle", 4.5, 1.8, states)
    for _ in range(15):
        thing.step(0.01)
    assert thing.present and thing.x == pytest.approx(1.5) and thing.velocity() == (10, 0)
    for _ in range(20):  # 0.35 s: after it was seen for the last time
        thing.step(0.01)
    assert not thing.present


def test_a_replay_turns_the_short_way_between_headings():
    """From 170 degrees to -170 degrees it passes 180, not 0."""
    states = [[0, 0, math.radians(170), 0, 0], [0, 0, math.radians(-170), 0, 0]]
    thing = Replay.from_states("vehicle", 4.5, 1.8, states)
    for _ in range(5):
        thing.step(0.01)
    assert abs(math.remainder(thing.heading - math.pi, math.tau)) < 1e-9


def test_an_absent_replay_is_not_hit_and_not_seen(tmp_path):
    """The car on top of an absent replay does not hit it, and the lidar does not see it."""
    hidden = {"kind": "vehicle", "length": 4.5, "width": 1.8, "states": [None] * 81}
    seen = {"kind": "vehicle", "length": 4.5, "width": 1.8, "states": [[10, 0, 0, 0, 0]] * 81}
    world = load(tmp_path, scene(replays=[hidden]))
    world.things[0].x, world.things[0].y = 0.0, 0.0  # right under the car, but not present
    assert world.check().hit is None
    world = load(tmp_path, scene(replays=[seen]))
    lidar = Lidar()
    assert lidar.measure(world)["distances"][0] < 10
    world.things[0].present = False
    assert lidar.measure(world)["distances"][0] == lidar.max_range


def test_driving_against_a_one_way_lane_is_the_wrong_side():
    """On a one-way lane, wrong side means facing more than 90 degrees from its direction."""
    lane = Road(Path([(0, 0), (100, 0)]), 3.7, one_way=True)
    with_it = World([lane], [], Car(10, 1.0, 0.0), lane.path, (90, 0))
    against = World([lane], [], Car(10, -1.0, math.pi), lane.path, (90, 0))
    assert not with_it.check().wrong_side and against.check().wrong_side
    assert lane.lane(forward=True) is lane.path


def test_a_slow_car_still_arrives_after_the_recording_ends(tmp_path):
    """The recording is 8 s; the 99 m route takes longer. The traffic is gone by then."""
    world = load(tmp_path, scene(destination={"x": 99, "y": 0}, route=[[0, 0], [99, 0]]))
    assert world.things[0].present and not world.things[0].over()
    assert drive_headless(world, DRIVERS["scripted"](world)) == "arrived"
    assert world.time > 8.0 and world.things[0].over() and not world.things[0].present


def test_a_car_that_never_moves_is_stopped_by_the_kill_switch(tmp_path):
    """A stuck car's run ends as a timeout at 180 s, so nothing runs forever."""

    class Parked:
        """A driver that only brakes."""

        def controls(self, car):
            return Controls(brake=1.0)

    world = load(tmp_path, scene(replays=[]))
    assert drive_headless(world, Parked()) == "timeout"
    assert world.time == pytest.approx(TIME_LIMIT_S)


def test_the_scripted_driver_arrives_on_the_scene_and_names_what_it_hits(tmp_path):
    """It arrives at the scene's own cruise speed; hitting a replay names its kind."""
    world = load(tmp_path, scene())
    assert drive_headless(world, DRIVERS["scripted"](world)) == "arrived"
    blocker = {"kind": "cyclist", "length": 1.8, "width": 0.6, "states": [[4, 0, 0, 0, 0]] * 81}
    world = load(tmp_path, scene(replays=[blocker]))
    driver = DRIVERS["scripted"](world)
    endings = [drive_step(world, driver) for _ in range(100)]
    assert "hit a cyclist" in endings


def test_a_corner_in_a_lane_whose_centre_line_is_far_from_the_car_is_on_the_road():
    """The car's front corners sit in a crossing lane whose centre line is 4 m from the car's
    centre: the road check must still find that lane (it skips only lanes out of reach)."""
    behind = Road(Path([(-10, 0), (0, 0)]), 3.7, one_way=True)
    crossing = Road(Path([(4, -10), (4, 10)]), 3.7, one_way=True)
    world = World([behind, crossing], [], Car(0, 0, 0), behind.path, (-9, 0))
    assert not world.check().off_road


def test_a_corner_may_pass_the_edge_of_a_recorded_lane_by_30_cm(tmp_path):
    """Imported lanes are all drawn 3.7 m wide and real ones are not, so a little over is fine."""
    world = load(tmp_path, scene(replays=[], sidewalk_width=0))
    world.car.y = 1.85 - 0.9 + 0.25  # the left corners are 25 cm past the edge
    assert not world.check().off_road
    world.car.y += 0.1
    assert world.check().off_road


def test_a_short_slip_off_the_road_is_forgiven_and_a_long_one_ends_the_run(tmp_path):
    """Off the lanes with no sidewalk there, the car has 2 s to get back; back on, it restarts."""
    world = load(
        tmp_path, scene(replays=[], start={"x": 0, "y": 1.5, "heading": 0}, sidewalk_width=0)
    )

    class Parked:
        """A driver that only brakes, so the test alone moves the car."""

        def controls(self, car):
            return Controls(brake=1.0)

    assert world.check().off_road and not world.check().on_sidewalk
    assert [drive_step(world, Parked()) for _ in range(150)] == [None] * 150
    assert world.off_road_s == pytest.approx(1.5)
    world.car.y = 0.0
    assert drive_step(world, Parked()) is None and world.off_road_s == 0.0
    world.car.y = 1.5
    endings = [drive_step(world, Parked()) for _ in range(200)]
    assert endings == [None] * 199 + ["left the road"]


def test_the_sidewalk_ends_the_run_at_once(tmp_path):
    """The same slip onto a sidewalk is not forgiven: people walk there."""
    data = scene(replays=[], start={"x": 0, "y": 1.5, "heading": 0}, sidewalk_width=2.0)
    world = load(tmp_path, data)
    assert world.check().on_sidewalk
    assert drive_step(world, DRIVERS["scripted"](world)) == "drove on the sidewalk"


def test_a_scene_keeps_the_recorded_drive_to_learn_from(tmp_path):
    """The recorded drive loads as it is, is empty on our own maps, and is checked like a replay."""
    drive = [[0, 0, 0, 5, 0], None, [1, 0, 0, 5, 0]]
    assert load(tmp_path, scene(recorded_drive=drive)).recorded_drive == drive
    assert load(tmp_path, scene()).recorded_drive == []
    with pytest.raises(MapError, match=r"recorded_drive\[1\]: must be \[x, y"):
        load(tmp_path, scene(recorded_drive=[[0, 0, 0, 5, 0], [1, 2]]))


def test_a_scene_starts_with_the_wheels_turned_as_the_recorded_car_had_them(tmp_path):
    """Turning at 0.5 rad/s at 5 m/s is a 10 m radius; no recording or no turn is straight."""
    turning = [[0, 0, 0.05 * i, 5, 0] for i in range(10)]
    left = load(tmp_path, scene(recorded_drive=turning)).car
    assert left.params.wheelbase / math.tan(left.steer) == pytest.approx(10)
    right = load(tmp_path, scene(recorded_drive=[[x, y, -h, *v] for x, y, h, *v in turning])).car
    assert right.steer == pytest.approx(-left.steer)
    assert load(tmp_path, scene()).car.steer == 0
    assert load(tmp_path, scene(recorded_drive=[[0, 0, 0, 5, 0]] * 10)).car.steer == 0
