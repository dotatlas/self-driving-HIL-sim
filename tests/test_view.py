"""Tests for the 2D window's drawing, with no screen (SDL's dummy video driver)."""

import os

os.environ["SDL_VIDEODRIVER"] = "dummy"

from pathlib import Path  # noqa: E402

import pygame  # noqa: E402
import pytest  # noqa: E402

from hilsim.car import Controls  # noqa: E402
from hilsim.mapfile import load_map  # noqa: E402
from hilsim.pacing import Pacer  # noqa: E402
from hilsim.view import (  # noqa: E402
    COLORS,
    Camera,
    RunInfo,
    draw_panels,
    draw_world,
    load_sprites,
    make_font,
    stat_lines,
)

TOWN = Path(__file__).resolve().parent.parent / "maps" / "town.yaml"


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
    draw_world(surface, world, camera, {}, show_lidar=False)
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
    draw_world(surface, world, camera, sprites, show_lidar=False)
    red, green, blue = surface.get_at((400 - 12, 300))[:3]
    assert red > 240 and green < 10 and blue > 240  # smooth scaling blends a little


def test_world_to_screen():
    """Centred on (10, 5): it is the middle pixel; east is +x, north is -y on screen."""
    camera = Camera(800, 600, zoom=8, center=(10, 5))
    assert camera.to_screen((10, 5)) == (400, 300)
    assert camera.to_screen((11, 5)) == (408, 300)
    assert camera.to_screen((10, 6)) == (400, 292)


def test_the_stats_panel_lists_every_stat_and_sensor_and_worst_cases_fit(world):
    """Every sensor has a heading row, and extreme values still fit their fixed width."""
    rows = dict(stat_lines(world))
    for name in ("CAR", "LIDAR", "RADAR", "GNSS", "IMU", "WHEELS", "speed", "closing speed"):
        assert name in rows
    world.car.speed, world.car.accel, world.car.odometer = 99.99, -888.88, 99999.9
    assert all(len(value) <= 22 for _, value in stat_lines(world))
    assert rows["closing speed"].endswith("m/s") and rows["detected"] in ("yes", "no")


def test_panels_draw_without_a_screen(world):
    """Both panels draw at 1080p without error and leave the world as it was."""
    pygame.font.init()
    before = snapshot(world)
    surface = pygame.Surface((1920, 1080))
    draw_panels(
        surface, world, RunInfo(3, None, ["arrived", "hit a pedestrian"]), Pacer(), make_font(1080)
    )
    assert snapshot(world) == before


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
