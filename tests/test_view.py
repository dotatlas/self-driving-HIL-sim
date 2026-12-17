"""Tests for the 2D window's drawing, with no screen (SDL's dummy video driver)."""

import os

os.environ["SDL_VIDEODRIVER"] = "dummy"

from pathlib import Path  # noqa: E402

import pygame  # noqa: E402
import pytest  # noqa: E402

from hilsim.car import Controls  # noqa: E402
from hilsim.mapfile import load_map  # noqa: E402
from hilsim.view import COLORS, Camera, draw_world, load_sprites  # noqa: E402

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
