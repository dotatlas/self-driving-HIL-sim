"""The 2D top-down window: draws the world from above. It only reads the world, never changes it."""

import math
import os
from dataclasses import dataclass, field
from pathlib import Path as FilePath

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from hilsim.geometry import Point  # noqa: E402
from hilsim.pacing import Pacer  # noqa: E402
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
PANEL = (25, 28, 33, 215)  # dark, slightly see-through
TEXT = (233, 236, 239)
MUTED = (154, 160, 166)
MPH_PER_MPS = 2.23694
BASE_FONT_PX = 18  # at 1080p; the window scales it with its height
# How to show a sensor value by its name: (unit, multiplier). Unknown names show bare.
SENSOR_UNITS = {
    "distance": ("m", 1.0),
    "closing_speed": ("m/s", 1.0),
    "x": ("m", 1.0),
    "y": ("m", 1.0),
    "forward_accel": ("m/s²", 1.0),
    "side_accel": ("m/s²", 1.0),
    "yaw_rate": ("°/s", 180 / math.pi),
    "front_left": ("m/s", 1.0),
    "front_right": ("m/s", 1.0),
    "rear_left": ("m/s", 1.0),
    "rear_right": ("m/s", 1.0),
}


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


@dataclass
class RunInfo:
    """What the run panel shows besides the world: the run number and how runs ended."""

    number: int = 1
    ending: str | None = None  # set when this run ends
    history: list[str] = field(default_factory=list)  # endings of earlier runs, newest last


def number(value: float, unit: str, decimals: int = 2) -> str:
    """Return a value in a fixed width, so the panel doesn't jump as numbers change."""
    return f"{value:9.{decimals}f} {unit}"


def stat_lines(world: World) -> list[tuple[str, str]]:
    """Return (label, value) rows for every car stat and every sensor reading."""
    car = world.car
    rows = [
        ("CAR", ""),
        ("speed", number(car.speed, "m/s")),
        ("", number(car.speed * MPH_PER_MPS, "mph", 1)),
        ("acceleration", number(car.accel, "m/s²")),
        ("steering", number(math.degrees(car.steer), "°", 1)),
        ("heading", number(math.degrees(car.heading) % 360, "°", 1)),
        ("yaw rate", number(math.degrees(car.yaw_rate), "°/s", 1)),
        ("gas", number(car.gas * 100, "%", 0)),
        ("brake", number(car.brake * 100, "%", 0)),
        ("x, y", f"{car.x:8.1f}, {car.y:.1f} m"),
        ("odometer", number(car.odometer, "m", 1)),
    ]
    for sensor in car.sensors:
        rows.append((sensor.name.upper(), ""))
        for key, value in sensor.reading.items():
            if isinstance(value, tuple):  # a scan: show its nearest return
                nearest = min(value)
                bearing = 360 * value.index(nearest) / len(value)
                rows.append(("nearest", f"{nearest:6.2f} m at {bearing:3.0f}°"))
            elif key == "detected":
                rows.append(("detected", "yes" if value else "no"))
            else:
                unit, scale = SENSOR_UNITS.get(key, ("", 1.0))
                rows.append((key.replace("_", " "), number(value * scale, unit)))
    return rows


def run_lines(world: World, info: RunInfo, pacer: Pacer) -> list[tuple[str, str]]:
    """Return (label, value) rows for the run panel."""
    progress = world.route.project((world.car.x, world.car.y))[0]
    share = 100 * progress / world.route.length if world.route.length else 0.0
    speed = "max" if math.isinf(pacer.speed) else f"{pacer.speed:g}x"
    state = "PAUSED" if pacer.paused else f"{speed} asked, {pacer.actual_speed:.1f}x actual"
    rows = [
        ("run", f"{info.number}"),
        ("time", number(world.time, "s", 1)),
        ("progress", f"{progress:6.0f} m ({share:3.0f} %)"),
        ("playback", state),
        ("this run", info.ending or "driving"),
    ]
    for i, ending in enumerate(reversed(info.history[-5:])):
        rows.append(("earlier" if i == 0 else "", ending))
    return rows


def draw_rows(surface, font, rows: list[tuple[str, str]], left: int, top: int, width: int):
    """Draw label/value rows on a dark panel. Headings (rows with no value) are muted."""
    line = font.get_linesize()
    panel = pygame.Surface((width, line * len(rows) + line), pygame.SRCALPHA)
    panel.fill(PANEL)
    surface.blit(panel, (left, top))
    for i, (label, value) in enumerate(rows):
        y = top + line // 2 + i * line
        surface.blit(font.render(label, True, MUTED if not value else TEXT), (left + line // 2, y))
        text = font.render(value, True, TEXT)
        surface.blit(text, (left + width - line // 2 - text.get_width(), y))


def draw_panels(surface, world: World, info: RunInfo, pacer: Pacer, font) -> None:
    """Draw the run panel (top left) and the stats panel (right). They read the world only."""
    scale = surface.get_height() / 1080
    draw_rows(surface, font, run_lines(world, info, pacer), 0, 0, round(420 * scale))
    width = round(400 * scale)
    draw_rows(surface, font, stat_lines(world), surface.get_width() - width, 0, width)


def make_font(height_px: int) -> pygame.font.Font:
    """Return the panel font, scaled with the window height so 4K stays readable."""
    return pygame.font.SysFont(
        "consolas,dejavusansmono,monospace", round(BASE_FONT_PX * height_px / 1080)
    )
