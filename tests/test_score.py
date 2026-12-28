"""Tests for the score: one test per rule, then what the rules must add up to."""

from pathlib import Path

import pytest

from hilsim.car import Controls
from hilsim.drive import DRIVERS, drive_headless, drive_step
from hilsim.mapfile import REPLAY_KINDS, load_map
from hilsim.path import Path as Line
from hilsim.score import ENDING_COST, score, score_terms
from hilsim.things import Building, Obstacle, Pedestrian, Replay, Vehicle

TOWN = Path(__file__).resolve().parent.parent / "maps" / "town.yaml"


@pytest.fixture
def world():
    """Return the town before the first step."""
    return load_map(TOWN, seed=1)


def test_a_run_starts_at_zero(world):
    """Nothing covered, no time, nothing hit."""
    assert score(world, None) == 0


def test_half_the_route_earns_half_the_points(world):
    """The route rule counts from where the car started."""
    world.progress = (world.start_progress + world.route.length) / 2
    assert score_terms(world, None)["route"] == pytest.approx(50)


def test_arriving_earns_the_whole_route(world):
    """The run ends 4 m before the goal, and still counts as all of it."""
    world.progress = world.route.length - 4
    assert score_terms(world, "arrived")["route"] == 100


def test_time_costs_a_tenth_of_a_point_per_second(world):
    """A car parked for the whole 180 s loses 18 points."""
    world.time = 180.0
    assert score(world, "timeout") == pytest.approx(-18)


def test_every_second_off_the_road_costs_a_point(world):
    """Slips add up over the run, also after the car came back."""
    world.car.y += 500  # far from every road
    for _ in range(50):
        world.step(Controls(), 0.01)
    assert score_terms(world, None)["off road"] == pytest.approx(-0.5)
    world.car.y -= 500
    world.step(Controls(), 0.01)
    assert world.off_road_s == 0
    assert score_terms(world, None)["off road"] == pytest.approx(-0.5)


def test_each_red_line_driven_over_costs_100(world):
    """As much as a cone, so waiting at a red light (0.1 a second) always pays."""
    world.reds_run = 2
    assert score_terms(world, None)["signals"] == -200


def test_life_costs_most_then_damage(world):
    """Anything with a person in it 300, a building or the sidewalk 200, a cone or grass 100."""
    cost = {ending: -score_terms(world, ending)["ending"] for ending in ENDING_COST}
    assert cost["hit a pedestrian"] == cost["hit a cyclist"] == cost["hit a vehicle"] == 300
    assert cost["hit a building"] == cost["drove on the sidewalk"] == 200
    assert cost["hit an obstacle"] == cost["left the road"] == 100


HERE, LINE = (5.0, -1.75, 0.0), Line([(5.0, -1.75), (9.0, -1.75)])  # on top of the car
THINGS = [Building(*HERE, 2, 2), Obstacle(*HERE, 2, 2)]
THINGS += [Pedestrian.on_path(LINE, 0.0), Vehicle.on_lane(LINE, 0.0)]
THINGS += [Replay.from_states(kind, 1, 1, [[*HERE, 0, 0]] * 9) for kind in REPLAY_KINDS]


@pytest.mark.parametrize("thing", THINGS, ids=lambda thing: type(thing).__name__)
def test_everything_that_can_be_hit_has_a_cost(world, thing):
    """A new kind of thing without a cost fails here, not in the middle of training."""
    world.things = [thing]
    ending = drive_step(world, DRIVERS["scripted"](world))
    assert ending.startswith("hit ") and ENDING_COST[ending] >= 100


@pytest.mark.parametrize("kind", REPLAY_KINDS)
def test_being_hit_costs_nothing(world, kind):
    """Recorded traffic cannot react to our car, so its mistakes are not our driver's."""
    world.progress = (world.start_progress + world.route.length) / 2
    assert score(world, f"hit by a {kind}") == pytest.approx(50)


def test_the_best_run_with_a_hit_loses_to_a_run_that_barely_moves(world):
    """Hitting even a cone at the very end scores below a clean run that got nowhere."""
    world.progress, world.time = world.route.length, 10.0
    assert score(world, "hit an obstacle") < 0


def test_a_whole_drive_scores_close_to_100():
    """The scripted driver arrives in the town: the whole route, less a little for the time."""
    world = load_map(TOWN, seed=1)
    ending = drive_headless(world, DRIVERS["scripted"](world))
    assert ending == "arrived" and score(world, ending) == pytest.approx(100 - 0.1 * world.time)
