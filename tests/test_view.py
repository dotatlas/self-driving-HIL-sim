"""Tests for the 2D window's drawing, with no screen (SDL's dummy video driver)."""

import os

os.environ["SDL_VIDEODRIVER"] = "dummy"

import math  # noqa: E402
from dataclasses import replace  # noqa: E402
from pathlib import Path  # noqa: E402

import pygame  # noqa: E402
import pytest  # noqa: E402

from hilsim import view  # noqa: E402
from hilsim.car import Controls  # noqa: E402
from hilsim.drive import DRIVERS, drive_step  # noqa: E402
from hilsim.estimate import Estimate  # noqa: E402
from hilsim.hud import (  # noqa: E402
    BAD,
    NEUTRAL,
    RunInfo,
    direction_word,
    drive_lines,
    ending_color,
    ending_title,
    estimate_lines,
    layer_lines,
    make_font,
    run_line,
    score_line,
    stat_lines,
)
from hilsim.mapfile import load_map  # noqa: E402
from hilsim.path import Path as Line  # noqa: E402
from hilsim.view import (  # noqa: E402
    COLORS,
    GRASS,
    LANE_MARK,
    LAYER_COLORS,
    LAYERS,
    NAMES,
    ROAD,
    SIDEWALK,
    SIGNAL_COLORS,
    TEXT,
    Camera,
    draw_path,
    draw_world,
    load_sprites,
    signal_name,
    tag,
)
from hilsim.world import Road, Signal  # noqa: E402

TOWN = Path(__file__).resolve().parent.parent / "maps" / "town.yaml"
NO_LAYERS = dict.fromkeys(LAYERS, False)


@pytest.fixture
def world():
    """Return the town after a few steps, with fresh sensor readings."""
    world = load_map(TOWN, seed=1)
    for _ in range(20):
        world.step(Controls(gas=0.5), 0.01)
    world.sense()
    return world


def snapshot(world) -> tuple:
    """Return everything drawing could change by mistake."""
    car = world.car
    return (
        (car.x, car.y, car.heading, car.speed, car.steer),
        [(t.x, t.y, t.heading) for t in world.things],
        world.time,
        world.steps,
        [s.reading for s in car.sensors],
        world.noise.getstate(),
    )


def test_drawing_leaves_the_world_unchanged(world):
    """Drawing a frame changes no position, time, step count, reading or random state."""
    before = snapshot(world)
    surface = pygame.Surface((800, 600))
    draw_world(surface, world, Camera(800, 600), {})
    camera = Camera(800, 600, follow=False)
    camera.update(world)
    draw_world(surface, world, camera, {})
    assert snapshot(world) == before


def test_without_sprites_the_car_is_a_plain_shape(world):
    """With no sprite files, the car's own colour is under its centre."""
    surface = pygame.Surface((800, 600))
    camera = Camera(800, 600)
    camera.update(world)
    draw_world(surface, world, camera, {}, NO_LAYERS)
    beside_nose = (400 - 12, 300)  # behind the centre, clear of the heading line
    assert surface.get_at(beside_nose)[:3] == COLORS["car"]


def test_a_sprite_replaces_the_plain_shape(world, tmp_path):
    """A car.png in the sprite folder is drawn instead of the plain shape."""
    sprite = pygame.Surface((40, 20))
    sprite.fill((255, 0, 255))
    pygame.image.save(sprite, tmp_path / "car.png")
    sprites = load_sprites(tmp_path)
    assert set(sprites) == {"car"}
    surface = pygame.Surface((800, 600))
    camera = Camera(800, 600)
    camera.update(world)
    draw_world(surface, world, camera, sprites, NO_LAYERS)
    red, green, blue = surface.get_at((400 - 12, 300))[:3]
    assert red > 240 and green < 10 and blue > 240  # smooth scaling blends a little


def test_world_to_screen():
    """Centred on (10, 5): it is the middle pixel; east is +x, north is -y on screen."""
    camera = Camera(800, 600, zoom=8, center=(10, 5))
    assert camera.to_screen((10, 5)) == (400, 300)
    assert camera.to_screen((11, 5)) == (408, 300)
    assert camera.to_screen((10, 6)) == (400, 292)


def test_the_whole_map_fits_and_coming_back_keeps_the_owner_s_zoom(world):
    """F shows all of the map however big it is; F again is as close as it was before."""
    camera = Camera(800, 600, zoom=8.0)
    camera.zoom_by(2)
    camera.follow = False
    world.roads.append(Road(Line([(0, 0), (3000, 0)]), 7.0))
    camera.update(world)
    ends = [camera.to_screen(p) for road in world.roads for p in road.path.points]
    assert all(0 < x < 800 and 0 < y < 600 for x, y in ends)
    camera.zoom_by(2)  # the wheel does nothing here: the whole map is already shown
    camera.follow = True
    camera.update(world)
    assert camera.zoom == 16


def test_the_details_list_true_values_then_sensors_and_worst_cases_fit(world):
    """Every sensor has a heading under SENSORS, and extreme values still fit the panel."""
    labels = [label for label, _ in stat_lines(world)]
    assert labels.index("CAR (true values)") < labels.index("SENSORS (what the driver sees)")
    for name in ("LIDAR", "RADAR", "GNSS", "IMU", "WHEELS", "speed", "position"):
        assert name in labels
    world.car.speed, world.car.accel, world.car.odometer = 99.99, -888.88, 99999.9
    assert all(len(value) <= 22 for _, value in stat_lines(world))


def test_the_radar_shows_nothing_ahead_instead_of_a_stale_distance(world):
    """With no target the radar has one row saying so, not a leftover 120 m."""
    radar = next(s for s in world.car.sensors if s.name == "radar")
    radar.reading = {"detected": 0.0, "distance": 120.0, "closing_speed": 0.0}
    rows = dict(stat_lines(world))
    assert rows["detected"] == "nothing ahead" and "closing speed" not in rows


def test_the_details_name_the_signal_s_colour(world):
    """The next light or sign shows its distance and its colour as a word."""
    camera = next(s for s in world.car.sensors if s.name == "signal")
    camera.reading = {"detected": 1.0, "distance": 23.4, "red": 0.5}
    rows = stat_lines(world)
    shown = rows[rows.index(("SIGNAL", "")) + 1 :][:3]
    assert shown == [("detected", "yes"), ("distance", "23.40 m"), ("shows", "yellow")]


def test_directions_are_words():
    """A lidar bearing (0 ahead, counter-clockwise) reads as a direction word."""
    words = [direction_word(b) for b in (0, 45, 90, 180, 270, 315, 359)]
    assert words == ["ahead", "front-left", "left", "behind", "right", "front-right", "ahead"]


def test_the_run_line_and_ending_titles_read_plainly(world):
    """The run line has the number, time and progress; endings become plain titles."""
    world.time = 14.04
    assert run_line(world, RunInfo(3)).startswith("Run 3 · 14.0 s · ")
    assert " · score " in run_line(world, RunInfo(3))
    assert ending_title("arrived") == "Arrived at the goal"
    assert ending_title("hit a pedestrian") == "Hit a pedestrian"
    assert ending_title("timeout") == "Gave up after 180 s"
    assert ending_title("hit by a vehicle") == "Hit by a vehicle"
    assert ending_color("hit a vehicle") == ending_color("hit an obstacle") == BAD
    assert ending_color("hit by a vehicle") == NEUTRAL  # not our fault, so not red


def test_a_score_just_below_zero_reads_0(world):
    """In the first moments of a run the score is -0.1: that is "0", not "-0"."""
    world.progress, world.time = world.start_progress, 1.0
    assert "score 0" in run_line(world, RunInfo()) and score_line(world, "stopped") == "score 0"


def test_the_drive_card_reads_plainly(world):
    """Speed with mph, gas and brake in %, steering in degrees and a side."""
    world.car.speed, world.car.gas, world.car.brake = 8.0, 0.43, 0.0
    world.car.steer = math.radians(-3)
    assert drive_lines(world.car) == ("8.0 m/s", "18 mph", 43, 0, "steer 3° right")


def test_the_legend_says_on_or_off_in_words():
    """Each layer row names its key and its state in text, not only in colour."""
    rows = layer_lines({"route": True, "lidar": False})
    assert rows == [("1", "route", "ON"), ("2", "lidar", "off")]


def press(window, key: int) -> None:
    """Send one key press to a running window."""
    window.run_event(pygame.event.Event(pygame.KEYDOWN, key=key))


def test_tab_h_esc_and_enter_do_what_the_keys_card_says():
    """Tab opens details and narrows the camera; H shows the keys; Esc records a stopped run."""
    from hilsim.window import Window

    window = Window(TOWN, seed=1, speed=1.0)
    window.start_run()
    window.draw_run()
    full = window.camera.width
    press(window, pygame.K_TAB)
    window.draw_run()
    assert window.details and window.camera.width < full
    press(window, pygame.K_h)
    window.draw_run()
    assert window.show_keys
    press(window, pygame.K_SPACE)  # any key closes the keys card, and does nothing else
    assert not window.show_keys and not window.pacer.paused
    press(window, pygame.K_ESCAPE)
    assert window.in_menu and window.info.ending == "stopped"
    window.start_run()
    assert window.info.history == ["stopped"] and window.info.number == 2
    window.info.ending = "arrived"
    press(window, pygame.K_RETURN)
    assert window.info.number == 3 and window.info.ending is None


@pytest.mark.parametrize("height", [1080, 2160])
def test_every_card_draws_at_1080p_and_4k(height):
    """Run line, drive card, legend, details, pause, keys and end cards all draw at both sizes."""
    from hilsim.window import Window

    window = Window(TOWN, seed=1, speed=1.0)
    window.screen = pygame.Surface((height * 16 // 9, height))
    window.set_fonts()
    window.start_run()
    window.details = window.show_keys = window.pacer.paused = True
    window.info.history = ["arrived", "hit a pedestrian", "left the road", "timeout", "stopped"]
    window.draw_run()
    window.info.ending = "hit a pedestrian"
    window.draw_run()


def test_the_window_draws_the_menu_and_a_run_without_a_screen(tmp_path):
    """Smoke test: the menu, a started run and an ended run all draw."""
    from hilsim.window import Window

    window = Window(TOWN, seed=1, speed=8.0)
    window.menu.draw()
    window.start_run()
    for _ in range(30):
        window.advance(1 / 60)
        window.draw_run()
    assert window.world.time > 0 and window.info.number == 1
    window.world.car.y = -4.0  # over the kerb: the run ends
    window.advance(1 / 60)
    window.draw_run()
    assert window.info.ending == "drove on the sidewalk"
    pygame.image.save(window.screen, tmp_path / "frame.png")


def count(surface, color) -> int:
    """Return how many pixels of a surface are exactly one colour."""
    return pygame.mask.from_threshold(surface, color, (1, 1, 1, 255)).count()


def test_the_curve_is_drawn_smooth_out_to_the_sidewalk_edge(world):
    """Halfway round the 30 m bend: road on the centre line, sidewalk, then grass just past it."""
    surface = pygame.Surface((1000, 1000))
    camera = Camera(1000, 1000, zoom=10, center=(170, 10), follow=False)
    draw_world(surface, world, camera, {}, NO_LAYERS)

    def at_radius(r: float):
        """Return the colour at radius r from the bend's centre (150, 30), 45 degrees round."""
        a = -math.pi / 4
        return surface.get_at(camera.to_screen((150 + r * math.cos(a), 30 + r * math.sin(a))))[:3]

    assert at_radius(28) == ROAD and at_radius(34.5) == SIDEWALK and at_radius(36.5) == GRASS


@pytest.mark.parametrize("layer", ["lidar", "radar", "route", "gnss"])
def test_each_layer_draws_only_when_it_is_on(world, layer):
    """Turning one layer on changes the picture; with every layer off, no lidar dot shows."""
    camera = Camera(1920, 1080)
    camera.update(world)
    off, on = pygame.Surface((1920, 1080)), pygame.Surface((1920, 1080))
    draw_world(off, world, camera, {}, NO_LAYERS)
    draw_world(on, world, camera, {}, {**NO_LAYERS, layer: True})
    assert pygame.image.tobytes(off, "RGB") != pygame.image.tobytes(on, "RGB")
    assert count(off, LAYER_COLORS["lidar"]) == 0


@pytest.mark.parametrize("layer", ["path", "gnss"])
def test_the_driver_s_plan_and_estimate_draw_with_their_layer(layer):
    """The path layer draws the plan, the gnss layer the estimate; neither changes the run."""
    world = load_map(TOWN, seed=1)
    driver = DRIVERS["scripted"](world)
    camera = Camera(1920, 1080)
    surface = pygame.Surface((1920, 1080))
    draw_world(surface, world, camera, {}, {**NO_LAYERS, layer: True}, None, driver)  # no plan yet
    drive_step(world, driver)
    camera.update(world)
    before = snapshot(world), list(driver.plan), replace(driver.estimate)
    draw_world(surface, world, camera, {}, NO_LAYERS, None, driver)
    assert count(surface, LAYER_COLORS[layer]) == 0
    draw_world(surface, world, camera, {}, {**NO_LAYERS, layer: True}, None, driver)
    assert count(surface, LAYER_COLORS[layer]) > 100
    assert (snapshot(world), driver.plan, driver.estimate) == before


def test_the_path_goes_from_the_car_the_way_the_plan_says(world):
    """A plan to the front left of a car facing east is drawn up and to the right of it."""
    world.car.heading = 0.0
    camera, surface = Camera(800, 600), pygame.Surface((800, 600))
    camera.update(world)
    draw_path(surface, camera, world.car, [(1.0, 0.5, 2.0), (5.0, 5.0, 2.0), (5.0, 10.0, 2.0)], 1.0)
    x, y = camera.to_screen((world.car.x, world.car.y))
    x, up = x + round(5 * camera.zoom), round(7 * camera.zoom)
    assert surface.get_at((x, y - up))[:3] == LAYER_COLORS["path"]
    assert surface.get_at((x, y + up))[:3] != LAYER_COLORS["path"]


def test_the_end_card_says_where_the_points_came_from(world):
    """The score with its rules; rules that gave nothing are left out."""
    world.progress, world.time, world.off_road_total_s = world.route.length, 20.0, 0.0
    assert score_line(world, "arrived") == "score 98: route +100, time -2"
    assert score_line(world, "hit a pedestrian") == "score -202: route +100, time -2, ending -300"


def test_the_estimate_rows_show_the_error(world):
    """The details say where the car thinks it is and how far off that is; extremes fit."""
    car = world.car
    estimate = Estimate(car.x + 3, car.y + 4, car.heading + math.tau)
    assert dict(estimate_lines(car, estimate))["error"] == "5.00 m, 0.0°"
    far = Estimate(-99999.9, -99999.9, 100.0, speed=99.99)
    assert all(len(value) <= 22 for _, value in estimate_lines(car, far))


def test_walkers_stay_visible_when_zoomed_out(world):
    """At the widest zoom a walker is still a dot several pixels across, not a speck."""
    surface = pygame.Surface((1920, 1080))
    camera = Camera(1920, 1080, zoom=2)
    camera.update(world)
    draw_world(surface, world, camera, {}, NO_LAYERS)
    assert count(surface, COLORS["pedestrian"]) >= 4 * 300  # 4 walkers, each a clear dot


def test_labels_name_each_thing_and_turn_off_with_their_layer(world):
    """With the labels layer on, names are written on the map; off, the picture has none."""
    pygame.font.init()
    font = make_font(1080)
    camera = Camera(1920, 1080)
    camera.update(world)
    off, on = pygame.Surface((1920, 1080)), pygame.Surface((1920, 1080))
    draw_world(off, world, camera, {}, NO_LAYERS, font)
    draw_world(on, world, camera, {}, {**NO_LAYERS, "labels": True}, font)
    assert pygame.image.tobytes(off, "RGB") != pygame.image.tobytes(on, "RGB")
    assert {"pedestrian", "obstacle", "building", "car"} <= set(NAMES.values())


def test_vehicles_draw_as_cars_in_their_own_colour(world):
    """A vehicle in view shows its colour on the map."""
    from hilsim.things import Vehicle

    vehicle = next(t for t in world.things if isinstance(t, Vehicle))
    surface = pygame.Surface((1920, 1080))
    camera = Camera(1920, 1080, center=(vehicle.x, vehicle.y), follow=False)
    draw_world(surface, world, camera, {}, NO_LAYERS)
    assert count(surface, COLORS["vehicle"]) > 100


@pytest.mark.parametrize("color", ["red", "yellow", "green", None])
def test_a_stop_line_shows_what_its_light_shows_now(world, color):
    """It is a bar over the whole lane, grey when nobody saw the light."""
    world.signals = [Signal(world.progress + 10, [[0.0, "red"], [0.1, color]])]
    camera, surface = Camera(1920, 1080), pygame.Surface((1920, 1080))
    camera.update(world)
    draw_world(surface, world, camera, {}, NO_LAYERS)
    x, y, _ = world.route.at(world.signals[0].along)
    for beside in (-1.5, 0.0, 1.5):  # the road runs east here
        assert surface.get_at(camera.to_screen((x, y + beside)))[:3] == SIGNAL_COLORS[color]


@pytest.mark.parametrize("heading", [i * math.pi / 8 for i in range(16)])
def test_a_car_waiting_at_a_light_leaves_its_name_readable(world, heading, monkeypatch):
    """Whichever way the road runs, the tag stands beside the lane, not over our car."""
    pygame.font.init()
    c, s = math.cos(heading), math.sin(heading)
    world.route, world.things = Line([(0, 0), (40 * c, 40 * s)]), []
    world.signals = [Signal(20.0, [[0.0, "red"]])]
    world.car.x, world.car.y, world.car.heading = 16.3 * c, 16.3 * s, heading
    camera, tags = Camera(1920, 1080), {}
    camera.update(world)
    monkeypatch.setattr(view, "tag", lambda *args: tags.setdefault(args[2], tag(*args)))
    plain, tagged = pygame.Surface((1920, 1080)), pygame.Surface((1920, 1080))
    draw_world(plain, world, camera, {}, NO_LAYERS, make_font(1080))
    draw_world(tagged, world, camera, {}, {**NO_LAYERS, "labels": True}, make_font(1080))
    assert tags["red light"].width > 0
    assert count(tagged, COLORS["car"]) == count(plain, COLORS["car"])


def test_signals_are_named_in_words():
    """Colour alone never tells: the tag says it, also when nobody saw the light."""
    assert signal_name(Signal(5.0, [[0.0, "green"]]), 0.0) == "green light"
    assert signal_name(Signal(5.0, [[1.0, "green"]]), 0.0) == "light not seen"
    assert signal_name(Signal(5.0), 0.0) == "stop sign"
    assert signal_name(Signal(5.0, stopped=True), 0.0) == "stop sign, stopped"


def test_things_off_screen_get_no_tag(world):
    """Tags are only written for things inside the map area, never pinned to its edge."""
    pygame.font.init()
    font = make_font(1080)
    camera = Camera(1920, 1080, center=(-500.0, -500.0), follow=False)  # looking at empty grass
    surface = pygame.Surface((1920, 1080))
    draw_world(surface, world, camera, {}, {**NO_LAYERS, "labels": True}, font)
    assert count(surface, GRASS) == 1920 * 1080


def test_the_details_show_the_lane_facts(world):
    """The details panel says how far the car is from its lane and which side of the road."""
    rows = dict(stat_lines(world))
    assert rows["lane offset"].endswith("m") and rows["side of road"] == "own side"
    world.car.y = 1.0
    assert dict(stat_lines(world))["side of road"] == "WRONG SIDE"


def write_scenes(folder: Path, count: int) -> None:
    """Write count small imported-scene maps (a lane, a cyclist, a yellow line) into folder."""
    import yaml

    folder.mkdir(parents=True, exist_ok=True)
    for n in range(count):
        data = {
            "name": f"waymo validation-00000-{n:03d} (id{n})",
            "sidewalk_width": 0.0,
            "lanes": [{"width": 3.7, "points": [[-10, 0], [100, 0]]}],
            "markings": [{"kind": "yellow", "dashed": True, "points": [[-10, 1.85], [100, 1.85]]}],
            "replays": [
                {"kind": "cyclist", "length": 1.8, "width": 0.6, "states": [[12, 0, 0, 0, 0]] * 81},
                {"kind": "vehicle", "length": 4.5, "width": 1.8, "states": [None] * 81},
            ],
            "start": {"x": 0, "y": 0, "heading": 0, "speed": 5},
            "destination": {"x": 40, "y": 0},
            "route": [[0, 0], [40, 0]],
        }
        (folder / f"waymo-validation-00000-{n:03d}.yaml").write_text(yaml.safe_dump(data))


def test_scenes_draw_lines_and_replays_by_kind_and_skip_absent_ones(tmp_path):
    """A scene draws its yellow line and its cyclist; a replay that is not seen draws nothing."""
    write_scenes(tmp_path, 1)
    world = load_map(tmp_path / "waymo-validation-00000-000.yaml", seed=1)
    world.sense()
    surface = pygame.Surface((800, 600))
    draw_world(surface, world, Camera(800, 600, zoom=10.0), {}, NO_LAYERS)
    assert count(surface, LANE_MARK) > 0 and count(surface, COLORS["cyclist"]) > 0
    assert count(surface, COLORS["vehicle"]) == 0  # the vehicle is never seen
    assert NAMES["cyclist"] == "cyclist"


def test_only_things_near_the_car_get_a_tag(world):
    """A thing far from the car is drawn but not named, so a busy scene stays readable."""
    from hilsim.view import LABEL_RANGE_M

    pygame.font.init()
    font = make_font(1080)
    thing = next(t for t in world.things if NAMES.get(type(t).__name__.lower()) == "pedestrian")
    camera = Camera(1920, 1080, center=(thing.x, thing.y), follow=False)
    layers = {**NO_LAYERS, "labels": True}
    world.car.x, world.car.y = thing.x, thing.y + LABEL_RANGE_M + 5  # its own tag stays clear
    far = pygame.Surface((1920, 1080))
    draw_world(far, world, camera, {}, layers, font)
    world.car.y = thing.y + 10
    near = pygame.Surface((1920, 1080))
    draw_world(near, world, camera, {}, layers, font)
    assert count(near, TEXT) > count(far, TEXT)


def test_the_window_shows_the_off_road_countdown(monkeypatch):
    """Off the road, a sign says so and counts down; back on the road it is gone."""
    import hilsim.window

    signs = []
    monkeypatch.setattr(hilsim.window, "draw_sign", lambda *args: signs.append(args[4:6]))
    window = hilsim.window.Window(TOWN, seed=1, speed=1.0)
    window.start_run()
    window.world.off_road_s = 0.6
    window.draw_run()
    window.world.off_road_s = 0.0
    window.draw_run()
    assert signs == [("OFF THE ROAD", "the run ends in 1.4 s")]


def test_a_name_tag_never_hides_our_car(world):
    """A walker just below the car on screen gets no tag, because it would lie over the car."""
    pygame.font.init()
    font = make_font(1080)
    walker = next(t for t in world.things if type(t).__name__ == "Pedestrian")
    world.things = [walker]
    world.car.x, world.car.y, world.car.heading = 50.0, -1.75, 0.0
    walker.x, walker.y = 50.0, -4.5
    camera = Camera(1920, 1080, center=(50.0, -1.75), zoom=8.0)
    plain, tagged = pygame.Surface((1920, 1080)), pygame.Surface((1920, 1080))
    draw_world(plain, world, camera, {}, NO_LAYERS, font)
    draw_world(tagged, world, camera, {}, {**NO_LAYERS, "labels": True}, font)
    assert count(tagged, COLORS["car"]) >= count(plain, COLORS["car"])
