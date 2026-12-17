"""Tests for the 2D window's drawing, with no screen (SDL's dummy video driver)."""

import os

os.environ["SDL_VIDEODRIVER"] = "dummy"

import math  # noqa: E402
from pathlib import Path  # noqa: E402

import pygame  # noqa: E402
import pytest  # noqa: E402

from hilsim.car import Controls  # noqa: E402
from hilsim.hud import (  # noqa: E402
    RunInfo,
    direction_word,
    drive_lines,
    ending_title,
    layer_lines,
    make_font,
    run_line,
    stat_lines,
)
from hilsim.mapfile import load_map  # noqa: E402
from hilsim.view import (  # noqa: E402
    COLORS,
    GRASS,
    LAYER_COLORS,
    LAYERS,
    NAMES,
    ROAD,
    SIDEWALK,
    Camera,
    draw_world,
    load_sprites,
)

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


def test_directions_are_words():
    """A lidar bearing (0 ahead, counter-clockwise) reads as a direction word."""
    words = [direction_word(b) for b in (0, 45, 90, 180, 270, 315, 359)]
    assert words == ["ahead", "front-left", "left", "behind", "right", "front-right", "ahead"]


def test_the_run_line_and_ending_titles_read_plainly(world):
    """The run line has the number, time and progress; endings become plain titles."""
    world.time = 14.04
    assert run_line(world, RunInfo(3)).startswith("Run 3 · 14.0 s · ")
    assert ending_title("arrived") == "Arrived at the goal"
    assert ending_title("hit a pedestrian") == "Hit a pedestrian"
    assert ending_title("timeout") == "Out of time"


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
    assert window.in_settings and window.info.ending == "stopped"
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


def test_the_window_draws_settings_and_a_run_without_a_screen(tmp_path):
    """Smoke test: the settings screen, a started run and an ended run all draw."""
    from hilsim.window import Window

    window = Window(TOWN, seed=1, speed=8.0)
    window.draw_settings()
    window.start_run()
    for _ in range(30):
        window.advance(1 / 60)
        window.draw_run()
    assert window.world.time > 0 and window.info.number == 1
    window.world.car.x = 1e6  # far off the road: the run ends
    window.advance(1 / 60)
    window.draw_run()
    assert window.info.ending == "left the road"
    pygame.image.save(window.screen, tmp_path / "frame.png")


def test_settings_arrows_go_both_ways_and_stop_at_the_ends():
    """Clicking '<' lowers a setting, '>' raises it, and an end with no more options is dimmed."""
    from hilsim.window import SETTINGS, Window

    window = Window(TOWN, seed=1, speed=1.0)

    def click(row: str, side: int) -> None:
        rect = window.settings_rects()[SETTINGS.index(row)]
        pos = window.arrow_rects(rect)[side].center
        window.settings_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))

    click("seed", 0)
    assert window.seed == 0
    click("seed", 1)
    assert window.seed == 1
    click("speed", 0)
    assert window.pacer.speed == 0.5
    window.seed = 0
    assert not window.can_change("seed", -1)
    assert not window.can_change("map", -1)  # the first map: nothing before it
    window.draw_settings()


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


def test_walkers_stay_visible_when_zoomed_out(world):
    """At the widest zoom a walker is still a dot several pixels across, not a speck."""
    surface = pygame.Surface((1920, 1080))
    camera = Camera(1920, 1080, zoom=2)
    camera.update(world)
    draw_world(surface, world, camera, {}, NO_LAYERS)
    assert count(surface, COLORS["pedestrian"]) >= 4 * 300  # 4 walkers, each a clear dot


def test_the_settings_screen_starts_with_its_button_and_training_waits_for_a5():
    """Clicking Start begins a run; Train is shown dimmed and does nothing until training exists."""
    from hilsim.window import SETTINGS, Window

    window = Window(TOWN, seed=1, speed=1.0)
    window.draw_settings()

    def click(pos) -> None:
        window.settings_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))

    click(window.train_rect().center)
    assert window.in_settings
    click(window.settings_rects()[SETTINGS.index("start")].center)
    assert not window.in_settings and window.info.number == 1


def test_the_scripted_checkbox_greys_out_the_trained_driver_row():
    """Ticked: the scripted driver runs and the trained row is off. Unticked with no trained
    drivers: the row says so and Start does nothing."""
    from hilsim.window import SETTINGS, Window

    window = Window(TOWN, seed=1, speed=1.0)
    assert window.scripted and not window.row_enabled("trained")
    window.selected = SETTINGS.index("scripted")
    window.settings_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN))
    assert SETTINGS[window.selected] == "seed"  # the greyed row is skipped
    rect = window.settings_rects()[SETTINGS.index("scripted")]
    window.settings_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))
    assert not window.scripted and window.row_enabled("trained")
    assert dict(window.settings_rows())["trained driver"] == "none trained yet"
    window.draw_settings()
    window.settings_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert window.in_settings  # no driver chosen: nothing to start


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
