"""Tests for driving a run: the headless command, and the same run with or without the window."""

import sys
from pathlib import Path
from xml.etree import ElementTree

import draw_run

from hilsim.__main__ import main
from hilsim.drive import DRIVERS, drive_headless, drive_step
from hilsim.mapfile import load_map
from hilsim.pacing import Pacer
from hilsim.things import Replay

TOWN = Path(__file__).resolve().parent.parent / "maps" / "town.yaml"


def test_drive_headless_prints_the_ending(monkeypatch, capsys):
    """`hilsim drive` without --render drives the town, prints how it ended and returns 0."""
    monkeypatch.setattr(sys, "argv", ["hilsim", "drive", "--map", str(TOWN), "--seed", "1"])
    assert main() == 0
    assert capsys.readouterr().out.startswith("arrived after")


def test_a_map_that_cannot_be_loaded_prints_why(monkeypatch, capsys):
    """A wrong --map ends with one line that names the file, not a traceback."""
    monkeypatch.setattr(sys, "argv", ["hilsim", "drive", "--map", "nope.yaml"])
    assert main() == 1
    assert capsys.readouterr().err == "nope.yaml: No such file or directory\n"


def test_the_window_s_pacing_gives_the_same_run():
    """Ticks run in pacer-sized batches (as the window does) end exactly like a straight run."""
    straight = load_map(TOWN, seed=3)
    ending = drive_headless(straight, DRIVERS["scripted"](straight))

    paced, pacer = load_map(TOWN, seed=3), Pacer(speed=4.0)
    driver, paced_ending = DRIVERS["scripted"](paced), None
    while paced_ending is None:
        for _ in range(pacer.ticks_for(1 / 60)):
            paced_ending = drive_step(paced, driver)
            if paced_ending:
                break
    assert paced_ending == ending
    assert (paced.car.x, paced.car.y, paced.time) == (straight.car.x, straight.car.y, straight.time)


def test_hitting_a_vehicle_ends_the_run():
    """A vehicle put on top of the car ends the run as "hit a vehicle"."""
    from hilsim.drive import DRIVERS, drive_step
    from hilsim.mapfile import load_map
    from hilsim.path import Path as Line
    from hilsim.things import Vehicle

    world = load_map(TOWN, seed=1)
    car = world.car
    world.things.append(Vehicle.on_lane(Line([(car.x, car.y), (car.x + 50, car.y)]), 0.0))
    assert drive_step(world, DRIVERS["scripted"](world)) == "hit a vehicle"


def test_the_picture_of_a_run_shows_traffic_by_its_colour():
    """Every kind of thing has its own colour, absent ones are left out, and the SVG is valid."""
    world = load_map(TOWN, seed=1)
    world.name = "A & B <town>"
    world.things.append(Replay.from_states("cyclist", 1.8, 0.6, [[20, 0, 0, 0, 0]] * 2))
    world.things.append(Replay.from_states("vehicle", 4.5, 1.8, [None, None]))
    picture = draw_run.draw(world, [(5, 0), (6, 0)], "arrived")
    fills = [part.get("fill") for part in ElementTree.fromstring(picture)]
    assert fills.count(draw_run.COLORS["cyclist"]) == 1
    assert fills.count(draw_run.COLORS["vehicle"]) == 2  # the town's own two
