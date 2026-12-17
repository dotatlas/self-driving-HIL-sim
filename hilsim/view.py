"""The 2D top-down window: draws the world from above. It only reads the world, never changes it."""

import math
import os
from dataclasses import dataclass
from pathlib import Path as FilePath

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from hilsim.geometry import Point  # noqa: E402
from hilsim.path import Path  # noqa: E402
from hilsim.sensors import Lidar, Radar  # noqa: E402
from hilsim.world import World  # noqa: E402

GRASS = (214, 222, 204)
SIDEWALK = (200, 204, 209)
ROAD = (73, 80, 87)
LANE_MARK = (240, 242, 245)
ROUTE = (64, 192, 87)
COLORS = {
    "building": (154, 165, 177),
    "obstacle": (232, 89, 12),
    "pedestrian": (28, 126, 214),
    "car": (47, 158, 68),
}
LIDAR_RAY = (250, 82, 82)
RADAR_CONE = (250, 176, 5)
DESTINATION = (224, 49, 49)
SPRITE_NAMES = tuple(COLORS)
ZOOM_LIMITS = (2.0, 40.0)  # px per m


@dataclass
class Camera:
    """Turns world metres into screen pixels: north up, zoom in px per m, centred on a point."""

    width: int
    height: int
    zoom: float = 8.0
    center: Point = (0.0, 0.0)
    follow: bool = True  # True: keep the car in the middle; False: show the whole map

    def to_screen(self, p: Point) -> tuple[int, int]:
        """Return the pixel for a world point. The screen's y points down, so north is flipped."""
        x = (p[0] - self.center[0]) * self.zoom + self.width / 2
        y = self.height / 2 - (p[1] - self.center[1]) * self.zoom
        return round(x), round(y)

    def update(self, world: World) -> None:
        """Centre on the car when following, else fit the whole map. Called once per frame."""
        if self.follow:
            self.center = (world.car.x, world.car.y)
            return
        points = [p for road in world.roads for p in road.path.points]
        points += [c for thing in world.things for c in thing.corners()]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        self.center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        span = max((max(xs) - min(xs)) / self.width, (max(ys) - min(ys)) / self.height)
        self.zoom = min(ZOOM_LIMITS[1], max(ZOOM_LIMITS[0], 0.9 / span))

    def zoom_by(self, factor: float) -> None:
        """Zoom in (factor > 1) or out, within the limits. The mouse wheel calls it."""
        self.zoom = min(ZOOM_LIMITS[1], max(ZOOM_LIMITS[0], self.zoom * factor))


def load_sprites(folder: FilePath) -> dict[str, pygame.Surface]:
    """Return the sprites found in folder (car.png, pedestrian.png, ...), each facing right."""
    return {
        name: pygame.image.load(folder / f"{name}.png")
        for name in SPRITE_NAMES
        if (folder / f"{name}.png").exists()
    }


def draw_world(
    surface: pygame.Surface,
    world: World,
    camera: Camera,
    sprites: dict[str, pygame.Surface],
    show_lidar: bool = True,
) -> None:
    """Draw the map, the things, the car and the sensor overlays. It reads the world only."""
    surface.fill(GRASS)
    for road in world.roads:
        draw_band(surface, camera, road.path, road.width + 2 * world.sidewalk_width, SIDEWALK)
    for road in world.roads:
        draw_band(surface, camera, road.path, road.width, ROAD)
        draw_dashes(surface, camera, road.path)
    route = [camera.to_screen(p) for p in world.route.points]
    pygame.draw.lines(surface, ROUTE, False, route, max(1, round(camera.zoom * 0.15)))
    for thing in world.things:
        kind = type(thing).__name__.lower()
        draw_box(surface, camera, thing.corners(), thing.heading, kind, sprites)
    car = world.car
    draw_box(surface, camera, car.corners(), car.heading, "car", sprites)
    nose = (car.x + math.cos(car.heading) * 2.0, car.y + math.sin(car.heading) * 2.0)
    centre = camera.to_screen((car.x, car.y))
    pygame.draw.line(surface, LANE_MARK, centre, camera.to_screen(nose), 2)
    for sensor in car.sensors:
        if isinstance(sensor, Lidar) and show_lidar and sensor.reading:
            draw_lidar(surface, camera, world, sensor)
        if isinstance(sensor, Radar) and sensor.reading:
            draw_radar(surface, camera, world, sensor)
    radius = max(3, round(4.0 * camera.zoom))
    pygame.draw.circle(surface, DESTINATION, camera.to_screen(world.destination), radius, 2)


def draw_band(surface, camera: Camera, path: Path, width_m: float, color) -> None:
    """Draw a thick polyline with round joins: a road or its sidewalks."""
    width = max(1, round(width_m * camera.zoom))
    points = [camera.to_screen(p) for p in path.points]
    for a, b in zip(points, points[1:], strict=False):
        pygame.draw.line(surface, color, a, b, width)
    for p in points:
        pygame.draw.circle(surface, color, p, width // 2)


def draw_dashes(surface, camera: Camera, path: Path, dash_m: float = 3.0) -> None:
    """Draw the dashed centre line: 3 m painted, 3 m gap."""
    along = 0.0
    while along < path.length:
        a, b = path.at(along)[:2], path.at(min(along + dash_m, path.length))[:2]
        pygame.draw.line(surface, LANE_MARK, camera.to_screen(a), camera.to_screen(b), 1)
        along += 2 * dash_m


def draw_box(surface, camera: Camera, corners: list[Point], heading: float, kind: str, sprites):
    """Draw a thing as its sprite, scaled and turned to its footprint, or as a plain shape."""
    screen_corners = [camera.to_screen(c) for c in corners]
    sprite = sprites.get(kind)
    if sprite is None:
        pygame.draw.polygon(surface, COLORS.get(kind, (0, 0, 0)), screen_corners)
        return
    length_px = max(1, round(math.dist(corners[0], corners[1]) * camera.zoom))
    width_px = max(1, round(math.dist(corners[1], corners[2]) * camera.zoom))
    turned = pygame.transform.rotate(
        pygame.transform.smoothscale(sprite, (length_px, width_px)), math.degrees(heading)
    )
    centre = (sum(x for x, _ in screen_corners) / 4, sum(y for _, y in screen_corners) / 4)
    surface.blit(turned, turned.get_rect(center=centre))


def draw_lidar(surface, camera: Camera, world: World, lidar: Lidar) -> None:
    """Draw each lidar beam from the sensor to what it hit; beams that hit nothing are skipped."""
    x, y, heading = lidar.mount_pose(world.car)
    distances = lidar.reading["distances"]
    for i, distance in enumerate(distances):
        if distance >= lidar.max_range:
            continue
        angle = heading + 2 * math.pi * i / len(distances)
        end = (x + math.cos(angle) * distance, y + math.sin(angle) * distance)
        pygame.draw.line(surface, LIDAR_RAY, camera.to_screen((x, y)), camera.to_screen(end), 1)


def draw_radar(surface, camera: Camera, world: World, radar: Radar) -> None:
    """Draw the radar's field of view out to its target (or 30 m), and mark the target."""
    x, y, heading = radar.mount_pose(world.car)
    reach = radar.reading["distance"] if radar.reading["detected"] else 30.0
    for side in (-1, 1):
        angle = heading + side * radar.fov
        end = (x + math.cos(angle) * reach, y + math.sin(angle) * reach)
        pygame.draw.line(surface, RADAR_CONE, camera.to_screen((x, y)), camera.to_screen(end), 1)
    if radar.reading["detected"]:
        target = (x + math.cos(heading) * reach, y + math.sin(heading) * reach)
        pygame.draw.circle(surface, RADAR_CONE, camera.to_screen(target), 4)
