"""The 2D top-down window: draws the world from above. It only reads the world, never changes it.

The map is quiet (grass, roads, buildings) so the things that matter stand out: the car,
walkers and cones. Each sensor is a layer the owner turns on or off with a number key.
"""

import math
import os
from dataclasses import dataclass, field
from pathlib import Path as FilePath

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from hilsim.geometry import Point  # noqa: E402
from hilsim.pacing import Pacer  # noqa: E402
from hilsim.path import Path  # noqa: E402
from hilsim.sensors import Gnss, Lidar, Radar  # noqa: E402
from hilsim.things import Thing  # noqa: E402
from hilsim.world import World  # noqa: E402

# The quiet base map.
GRASS = (230, 234, 225)
SIDEWALK = (206, 212, 218)
ROAD = (73, 80, 87)
LANE_MARK = (134, 142, 150)
# The things that matter, loud. Each colour means one thing.
COLORS = {
    "building": (173, 181, 189),
    "obstacle": (247, 103, 7),
    "pedestrian": (28, 126, 214),
    "car": (248, 249, 250),
}
OUTLINE = (33, 37, 41)
RING = (248, 249, 250)  # the white ring around a walker
# The layers: green is the plan, then one colour per sensor.
LAYER_COLORS = {
    "route": (64, 192, 87),
    "lidar": (230, 73, 128),
    "radar": (34, 184, 207),
    "gnss": (112, 72, 232),
}
LAYERS = {"route": True, "lidar": True, "radar": True, "gnss": False}  # on or off at start
GOAL = LAYER_COLORS["route"]
RADAR_TARGET = (11, 114, 133)
RADAR_ALPHA = 40  # of 255: the radar's wedge is faint so the road shows through
MIN_MARK_PX = 6  # walkers and cones never shrink below this radius (at 1080p)
SPRITE_NAMES = tuple(COLORS)
ZOOM_LIMITS = (2.0, 40.0)  # px per m
PANEL = (25, 28, 33, 215)  # dark, slightly see-through
TEXT = (233, 236, 239)
MUTED = (134, 142, 150)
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
    layers: dict[str, bool] = LAYERS,
    font: pygame.font.Font | None = None,
) -> None:
    """Draw the map, the things, the car and the layers that are on. It reads the world only.

    With a font it also writes the labels ("goal", the radar's reading); tests may leave it out.
    """
    px = surface.get_height() / 1080  # pixel sizes below are for 1080p and scale with this
    surface.fill(GRASS)
    for road in world.roads:
        draw_band(surface, camera, road.path, road.width + 2 * world.sidewalk_width, SIDEWALK)
    for road in world.roads:
        draw_band(surface, camera, road.path, road.width, ROAD)
        draw_dashes(surface, camera, road.path, max(1, round(px)))
    if layers.get("route"):
        route = [camera.to_screen(p) for p in world.route.points]
        width = max(round(3 * px), round(0.6 * camera.zoom))
        pygame.draw.lines(surface, LAYER_COLORS["route"], False, route, width)
    for thing in world.things:
        draw_thing(surface, camera, thing, sprites, px)
    draw_car(surface, camera, world, sprites, px)
    for sensor in world.car.sensors:
        draw = SENSOR_LAYERS.get(type(sensor))
        if draw and layers.get(sensor.name) and sensor.reading:
            draw(surface, camera, world, sensor, px, font)
    draw_goal(surface, camera, world.destination, px, font)


def offset_line(points: list[Point], offset: float) -> list[Point]:
    """Return the points moved sideways by offset metres (left is positive): a road's edge."""
    moved = []
    for i, (x, y) in enumerate(points):
        (ax, ay), (bx, by) = points[max(i - 1, 0)], points[min(i + 1, len(points) - 1)]
        heading = math.atan2(by - ay, bx - ax)  # the direction through this point
        moved.append((x - math.sin(heading) * offset, y + math.cos(heading) * offset))
    return moved


def draw_band(surface, camera: Camera, path: Path, width_m: float, color) -> None:
    """Draw a road or its sidewalks as one filled shape between its left and right edges."""
    left = offset_line(path.points, width_m / 2)
    right = offset_line(path.points, -width_m / 2)
    pygame.draw.polygon(surface, color, [camera.to_screen(p) for p in left + right[::-1]])


def draw_dashes(surface, camera: Camera, path: Path, width: int, dash_m: float = 3.0) -> None:
    """Draw the dashed centre line: 3 m painted, 3 m gap."""
    along = 0.0
    while along < path.length:
        a, b = path.at(along)[:2], path.at(min(along + dash_m, path.length))[:2]
        pygame.draw.line(surface, LANE_MARK, camera.to_screen(a), camera.to_screen(b), width)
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


def draw_thing(surface, camera: Camera, thing: Thing, sprites, px: float) -> None:
    """Draw a building as its footprint, a walker as a ringed dot, an obstacle as a cone.

    Walkers and cones keep a minimum size, so they stay visible when zoomed out.
    shortcut: every obstacle is drawn as a cone; draw footprints when maps get big obstacles.
    """
    kind = type(thing).__name__.lower()
    if kind == "building" or kind in sprites:
        draw_box(surface, camera, thing.corners(), thing.heading, kind, sprites)
        return
    x, y = camera.to_screen((thing.x, thing.y))
    size = max(MIN_MARK_PX * px, max(thing.length, thing.width) / 2 * camera.zoom)
    if kind == "pedestrian":
        pygame.draw.circle(surface, RING, (x, y), size + max(1, round(2 * px)))
        pygame.draw.circle(surface, COLORS["pedestrian"], (x, y), size)
        return
    cone = [(x, y - size), (x - size, y + 0.8 * size), (x + size, y + 0.8 * size)]
    pygame.draw.polygon(surface, COLORS["obstacle"], cone)
    pygame.draw.polygon(surface, OUTLINE, cone, 1)


def draw_car(surface, camera: Camera, world: World, sprites, px: float) -> None:
    """Draw the car white with a dark outline and a line from its centre to its front bumper."""
    car = world.car
    draw_box(surface, camera, car.corners(), car.heading, "car", sprites)
    if "car" in sprites:
        return
    width = max(1, round(2 * px))
    pygame.draw.polygon(surface, OUTLINE, [camera.to_screen(c) for c in car.corners()], width)
    half = car.params.length / 2
    nose = (car.x + math.cos(car.heading) * half, car.y + math.sin(car.heading) * half)
    pygame.draw.line(
        surface, OUTLINE, camera.to_screen((car.x, car.y)), camera.to_screen(nose), width
    )


def draw_lidar(surface, camera: Camera, world: World, lidar: Lidar, px: float, font) -> None:
    """Draw a dot where each lidar beam hit something; beams that hit nothing draw nothing."""
    x, y, heading = lidar.mount_pose(world.car)
    distances = lidar.reading["distances"]
    for i, distance in enumerate(distances):
        if distance >= lidar.max_range:
            continue
        angle = heading + 2 * math.pi * i / len(distances)
        hit = (x + math.cos(angle) * distance, y + math.sin(angle) * distance)
        pygame.draw.circle(
            surface, LAYER_COLORS["lidar"], camera.to_screen(hit), max(2, round(3 * px))
        )


def draw_radar(surface, camera: Camera, world: World, radar: Radar, px: float, font) -> None:
    """Draw the radar's field of view as a faint wedge out to its target, and label the target."""
    x, y, heading = radar.mount_pose(world.car)
    detected = radar.reading["detected"]
    reach = radar.reading["distance"] if detected else radar.max_range
    far = [
        camera.to_screen(
            (
                x + math.cos(heading + side * radar.fov) * reach,
                y + math.sin(heading + side * radar.fov) * reach,
            )
        )
        for side in (-1, 1)
    ]
    wedge = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    pygame.draw.polygon(
        wedge, (*LAYER_COLORS["radar"], RADAR_ALPHA), [camera.to_screen((x, y)), *far]
    )
    surface.blit(wedge, (0, 0))
    if not detected:
        return
    pygame.draw.line(surface, RADAR_TARGET, far[0], far[1], max(2, round(3 * px)))
    if font:
        closing = radar.reading["closing_speed"]
        label(surface, font, f"radar {reach:.0f} m, closing {closing:.1f} m/s", far[0])


def draw_gnss(surface, camera: Camera, world: World, gnss: Gnss, px: float, font) -> None:
    """Draw the GNSS fix as a dot with a ring one noise width (1 sigma) around it."""
    fix = camera.to_screen((gnss.reading["x"], gnss.reading["y"]))
    color = LAYER_COLORS["gnss"]
    pygame.draw.circle(
        surface, color, fix, max(4 * px, gnss.noise * camera.zoom), max(1, round(2 * px))
    )
    pygame.draw.circle(surface, color, fix, max(2, round(3 * px)))


SENSOR_LAYERS = {Lidar: draw_lidar, Radar: draw_radar, Gnss: draw_gnss}  # a sensor drawn on the map


def draw_goal(surface, camera: Camera, goal: Point, px: float, font) -> None:
    """Draw the destination as a green ring with a dot and the word "goal"."""
    centre = camera.to_screen(goal)
    radius = max(10 * px, 3.0 * camera.zoom)
    pygame.draw.circle(surface, GOAL, centre, radius, max(2, round(3 * px)))
    pygame.draw.circle(surface, GOAL, centre, max(2, round(3 * px)))
    if font:
        label(surface, font, "goal", (centre[0] + radius, centre[1] - radius))


def label(surface, font, text: str, at: tuple[int, int]) -> None:
    """Write a short label on a dark backing, its top left corner at a pixel."""
    rendered = font.render(f" {text} ", True, TEXT, PANEL[:3])
    surface.blit(rendered, at)


def layer_lines(layers: dict[str, bool]) -> list[tuple[str, str, str]]:
    """Return (key, name, state) for each layer, numbered from 1 in order. The legend shows them."""
    return [(str(i), name, "ON" if on else "off") for i, (name, on) in enumerate(layers.items(), 1)]


def draw_legend(surface, font, layers: dict[str, bool], bottom_right: tuple[int, int]) -> None:
    """Draw the layers legend; an off row is muted, with a hollow swatch and "off" in lowercase."""
    line = font.get_linesize()
    rows = layer_lines(layers)
    width, height = 11 * line, line * (len(rows) + 2)
    left, top = bottom_right[0] - width, bottom_right[1] - height
    panel = pygame.Surface((width, height), pygame.SRCALPHA)
    panel.fill(PANEL)
    surface.blit(panel, (left, top))
    pad = line // 2
    surface.blit(font.render("LAYERS (press 1-4)", True, MUTED), (left + pad, top + pad))
    for i, (key, name, state) in enumerate(rows):
        y = top + pad + (i + 1) * line
        color = TEXT if state == "ON" else MUTED
        surface.blit(font.render(key, True, MUTED), (left + pad, y))
        swatch = pygame.Rect(left + pad + line, y + line // 4, line // 2, line // 2)
        pygame.draw.rect(
            surface,
            LAYER_COLORS.get(name, MUTED) if state == "ON" else MUTED,
            swatch,
            0 if state == "ON" else 1,
        )
        surface.blit(font.render(name, True, color), (left + pad + 2 * line, y))
        shown = font.render(state, True, color)
        surface.blit(shown, (left + width - pad - shown.get_width(), y))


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
