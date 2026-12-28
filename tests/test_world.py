"""Tests for the world step: collisions, leaving the road, arrival, progress and determinism."""

import pytest

from hilsim.car import Car, Controls
from hilsim.path import Path
from hilsim.things import Building, Obstacle, Pedestrian
from hilsim.world import Road, Signal, World

DT = 0.01
STRAIGHT = [(0.0, 0.0), (100.0, 0.0)]


def make_world(things=(), car_x=5.0, car_y=0.0, route=STRAIGHT, destination=(95.0, 0.0)):
    """Return a world with one straight 7 m road, the given things and a car facing east."""
    return World(
        roads=[Road(Path(list(STRAIGHT)), width=7.0)],
        things=list(things),
        car=Car(car_x, car_y, 0.0),
        route=Path(list(route)),
        destination=destination,
    )


def test_a_clear_road_reports_nothing():
    """Driving down an empty road: no hit, still on the road, not arrived."""
    world = make_world()
    result = world.step(Controls(gas=0.5), DT)
    assert result.hit is None and not result.off_road and not result.arrived


@pytest.mark.parametrize("kind", [Building, Obstacle])
def test_touching_a_still_thing_is_a_collision(kind):
    """The car's front touching a building or an obstacle reports it as the hit."""
    thing = kind(8.0, 0.0, 0.0, 2.0, 2.0)
    result = make_world([thing]).step(Controls(), DT)
    assert result.hit is thing


def test_touching_a_pedestrian_is_a_collision():
    """A pedestrian standing in front of the car is hit."""
    walker = Pedestrian.on_path(Path([(7.5, -3.0), (7.5, 3.0)]), speed=0.0, along=3.0)
    assert make_world([walker]).step(Controls(), DT).hit is walker


def test_a_corner_outside_the_road_is_off_road():
    """Our own roads are drawn exactly: 25 cm past the edge of a 7 m road is off it."""
    assert not make_world(car_y=2.55).step(Controls(), DT).off_road
    assert make_world(car_y=2.85).step(Controls(), DT).off_road


def test_near_the_destination_is_arrived():
    """The car's centre within the arrival radius of the destination has arrived."""
    assert make_world(car_x=92.0).step(Controls(), DT).arrived


def test_passing_beside_the_goal_early_on_is_not_arriving():
    """On a route that turns back, the car passes 3.5 m from the goal long before its end."""
    u_turn = [(0.0, 0.0), (50.0, 0.0), (50.0, 3.5), (10.0, 3.5)]
    passing = make_world(car_x=10.0, route=u_turn, destination=(10.0, 3.5))
    assert not passing.check().arrived
    back = make_world(car_x=12.0, car_y=3.5, route=u_turn, destination=(10.0, 3.5))
    assert back.check().arrived


def test_a_light_shows_its_colour_over_time():
    """It changes at the listed seconds; before the first and after a None nobody sees it."""
    light = Signal(50.0, [[1.0, "red"], [5.0, "green"], [9.0, None]])
    seen = [light.color(t) for t in (0.0, 1.0, 4.99, 5.0, 8.99, 9.0, 60.0)]
    assert seen == [None, "red", "red", "green", "green", None, None]


def test_a_stop_sign_is_red_until_the_car_has_stood_still_at_it():
    """Standing 15 m before the line is not a stop at the sign; standing 4 m before it is."""
    world = make_world(car_x=5.0)
    world.signals = [Signal(20.0)]
    world.step(Controls(brake=1), DT)
    assert world.signals[0].color(world.time) == "red"
    world.car.x = 16.0
    world.step(Controls(brake=1), DT)
    assert world.signals[0].color(world.time) == "green"


def test_driving_over_a_red_line_is_counted_once():
    """Red counts, green does not, and the next signal is the one after the line."""
    world = make_world(car_x=19.0)
    world.car.speed = 5.0
    world.signals = [Signal(20.0, [[0.0, "red"]]), Signal(22.0, [[0.0, "green"]]), Signal(90.0)]
    assert world.next_signal() is world.signals[0]
    for _ in range(100):
        world.step(Controls(gas=0.3), DT)
    assert world.progress > 22 and world.reds_run == 1
    assert world.next_signal() is world.signals[2]


def test_progress_grows_as_the_car_drives_the_road():
    """Ten seconds of gas move the car's progress along the route forward."""
    world = make_world()
    before = world.step(Controls(), DT).progress
    for _ in range(1000):
        after = world.step(Controls(gas=0.5), DT).progress
    assert after > before + 20


def test_progress_follows_the_road_not_a_straight_line():
    """On a U-shaped route, a car close to the goal but beside the start scores low."""
    u_route = [(0.0, 0.0), (100.0, 0.0), (100.0, 20.0), (0.0, 20.0)]
    world = make_world(car_x=5.0, car_y=8.0, route=u_route, destination=(0.0, 20.0))
    assert world.step(Controls(), DT).progress < 10


def test_same_controls_give_the_same_trajectory():
    """Two identical worlds driven with the same controls end in exactly the same place."""
    worlds = [make_world([Pedestrian.on_path(Path([(20, 6), (60, 6)]), 1.4)]) for _ in range(2)]
    for world in worlds:
        for i in range(500):
            world.step(Controls(gas=0.6, steering=0.05 if i < 250 else -0.05), DT)
    a, b = (w.car for w in worlds)
    assert (a.x, a.y, a.heading, a.speed) == (b.x, b.y, b.heading, b.speed)
    assert worlds[0].things[0].x == worlds[1].things[0].x


def test_the_lane_facts_say_how_far_from_the_lane_and_which_side():
    """Lane offset is from the route (the lane centre); left of the centre line is wrong."""
    world = make_world(car_y=-1.75, route=[(0.0, -1.75), (100.0, -1.75)])
    result = world.check()
    assert result.lane_offset == pytest.approx(0) and not result.wrong_side
    world.car.y = 1.0
    result = world.check()
    assert result.lane_offset == pytest.approx(2.75) and result.wrong_side


def test_a_road_has_one_lane_each_way_by_default():
    """The 7 m road has 3.5 m lanes; our lane runs with the road, the other one against it."""
    road = Road(Path([(0.0, 0.0), (100.0, 0.0)]), width=7.0)
    assert road.lane_width == 3.5
    assert road.lane(forward=True).points == [(0.0, -1.75), (100.0, -1.75)]
    assert road.lane(forward=False).points == [(100.0, 1.75), (0.0, 1.75)]
