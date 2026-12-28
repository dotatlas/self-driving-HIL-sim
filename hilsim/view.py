"""The 2D top-down window: draws the world from above. It only reads the world, never changes it.

The map is quiet (grass, roads, buildings) so the things that matter stand out: the car,
walkers and cones. Each sensor is a layer the owner turns on or off with a number key.
"""

import math
import os
from dataclasses import dataclass
from pathlib import Path as FilePath

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from hilsim.car import Car  # noqa: E402
from hilsim.drivers import Driver  # noqa: E402
from hilsim.estimate import Estimate  # noqa: E402
from hilsim.geometry import Point, rect_corners  # noqa: E402
from hilsim.path import Path  # noqa: E402
from hilsim.sensors import Gnss, Lidar, Radar  # noqa: E402
from hilsim.things import Thing, kind_of  # noqa: E402
from hilsim.tracker import Plan  # noqa: E402
from hilsim.world import Signal, World  # noqa: E402

# The quiet base map.
GRASS = (230, 234, 225)
SIDEWALK = (206, 212, 218)
ROAD = (73, 80, 87)
LANE_MARK = (250, 176, 5)  # yellow dashes: the centre line between the two directions
MARKING_COLORS = {"yellow": LANE_MARK, "white": (248, 249, 250), "edge": (173, 181, 189)}
MARKING_COLORS["crosswalk"] = (248, 249, 250)
# The things that matter, loud. Each colour means one thing.
COLORS = {
    "building": (173, 181, 189),
    "obstacle": (247, 103, 7),
    "pedestrian": (28, 126, 214),
    "car": (248, 249, 250),
    "vehicle": (156, 54, 181),  # other traffic
    "cyclist": (184, 115, 51),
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
LAYER_COLORS["labels"] = (248, 249, 250)  # the name tags over things
LAYER_COLORS["path"] = (216, 245, 45)  # where the driver plans to go
LAYERS = {"route": True, "lidar": True, "radar": True, "gnss": False, "labels": True}  # at start
LAYERS["path"] = True
NAMES = {"pedestrian": "pedestrian", "obstacle": "obstacle", "building": "building", "car": "car"}
NAMES["vehicle"] = "vehicle"
NAMES["cyclist"] = "cyclist"
BUILDING_NAME = (110, 118, 126)  # a building's name sits quietly inside it
GOAL = LAYER_COLORS["route"]
RADAR_TARGET = (11, 114, 133)
RADAR_ALPHA = 40  # of 255: the radar's wedge is faint so the road shows through
LABEL_RANGE_M = 30.0  # only things this near the car get a name tag: a busy street stays readable
MIN_MARK_PX = 12  # walkers and cones never shrink below this radius (at 1080p)
SPRITE_NAMES = tuple(COLORS)
ZOOM_LIMITS = (2.0, 40.0)  # px per m
PANEL = (25, 28, 33, 215)  # dark, slightly see-through
TEXT = (233, 236, 239)
MUTED = (134, 142, 150)
# A stop line shows its light's colour; None: nobody saw the light. A stop sign is red, then green.
SIGNAL_COLORS = {"red": (224, 49, 49), "yellow": LANE_MARK, "green": (55, 178, 77), None: MUTED}
LANE_M = 3.7  # a stop line is this wide


@dataclass
class Camera:
    """Turns world metres into screen pixels: north up, zoom in px per m, centred on a point."""

    width: int
    height: int
    zoom: float = 8.0
    center: Point = (0.0, 0.0)
    follow: bool = True  # True: keep the car in the middle; False: show the whole map

    def __post_init__(self) -> None:
        """Keep the zoom for following the car apart: the whole-map view sets its own."""
        self.follow_zoom = self.zoom

    def to_screen(self, p: Point) -> tuple[int, int]:
        """Return the pixel for a world point. The screen's y points down, so north is flipped."""
        x = (p[0] - self.center[0]) * self.zoom + self.width / 2
        y = self.height / 2 - (p[1] - self.center[1]) * self.zoom
        return round(x), round(y)

    def update(self, world: World) -> None:
        """Centre on the car when following, else fit the whole map. Called once per frame."""
        if self.follow:
            self.center, self.zoom = (world.car.x, world.car.y), self.follow_zoom
            return
        points = [p for road in world.roads for p in road.path.points]
        points += [c for thing in world.things for c in thing.corners()]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        self.center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        span = max((max(xs) - min(xs)) / self.width, (max(ys) - min(ys)) / self.height)
        self.zoom = min(ZOOM_LIMITS[1], 0.9 / span)  # no lower limit: all of the map must fit

    def zoom_by(self, factor: float) -> None:
        """Zoom in (factor > 1) or out while following the car. The mouse wheel calls it."""
        if self.follow:
            self.follow_zoom = min(ZOOM_LIMITS[1], max(ZOOM_LIMITS[0], self.follow_zoom * factor))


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
    driver: Driver | None = None,
) -> None:
    """Draw the map, the things, the car and the layers that are on. It reads the world only.

    With a font it also writes the labels ("goal", the radar's reading); tests may leave it out.
    With a driver it also draws its planned path, and where it thinks the car is.
    """
    px = surface.get_height() / 1080  # pixel sizes below are for 1080p and scale with this
    surface.fill(GRASS)
    for road in world.roads:
        draw_band(surface, camera, road.path, road.width + 2 * world.sidewalk_width, SIDEWALK)
    for road in world.roads:
        draw_band(surface, camera, road.path, road.width, ROAD)
        if not road.one_way:  # a one-way lane's lines come from its markings
            draw_dashes(surface, camera, road.path, max(1, round(px)))
    for marking in world.markings:
        draw_marking(surface, camera, marking, px)
    if layers.get("route"):
        route = [camera.to_screen(p) for p in world.route.points]
        width = max(round(3 * px), round(0.6 * camera.zoom))
        pygame.draw.lines(surface, LAYER_COLORS["route"], False, route, width)
    for signal in world.signals:
        draw_stop_line(surface, camera, world, signal, px)
    for thing in world.things:
        if thing.present:
            draw_thing(surface, camera, thing, sprites, px)
    draw_car(surface, camera, world, sprites, px)
    if driver and layers.get("gnss"):
        draw_estimate(surface, camera, world.car, driver.estimate, px)
    for sensor in world.car.sensors:
        draw = SENSOR_LAYERS.get(type(sensor))
        if draw and layers.get(sensor.name) and sensor.reading:
            draw(surface, camera, world, sensor, px, font)
    if driver and driver.plan and layers.get("path"):  # no plan before the first step
        draw_path(surface, camera, world.car, driver.plan, px)  # over the radar, which tints it
    draw_goal(surface, camera, world.destination, px, font)
    if layers.get("labels") and font:
        draw_labels(surface, camera, world, px, font)


def draw_band(surface, camera: Camera, path: Path, width_m: float, color) -> None:
    """Draw a road or its sidewalks as one filled shape between its left and right edges."""
    left = path.offset(width_m / 2).points
    right = path.offset(-width_m / 2).points
    pygame.draw.polygon(surface, color, [camera.to_screen(p) for p in left + right[::-1]])


def draw_dashes(
    surface, camera: Camera, path: Path, width: int, dash_m: float = 3.0, color=LANE_MARK
) -> None:
    """Draw a dashed line along a path: 3 m painted, 3 m gap (the town's yellow centre line)."""
    along = 0.0
    while along < path.length:
        a, b = path.at(along)[:2], path.at(min(along + dash_m, path.length))[:2]
        pygame.draw.line(surface, color, camera.to_screen(a), camera.to_screen(b), width)
        along += 2 * dash_m


def draw_marking(surface, camera: Camera, marking, px: float) -> None:
    """Draw a recorded scene's lane line (dashed or solid, white or yellow), kerb or crosswalk."""
    color, width = MARKING_COLORS[marking.kind], max(1, round(px))
    if marking.dashed:
        draw_dashes(surface, camera, Path(marking.points), width, color=color)
        return
    pygame.draw.lines(surface, color, False, [camera.to_screen(p) for p in marking.points], width)


def stop_line(camera: Camera, world: World, signal: Signal, px: float) -> list[Point]:
    """Return the corners of the bar over our lane that shows a light or a stop sign."""
    thick = max(0.6, 6 * px / camera.zoom)  # m; seen on the whole map too
    return rect_corners(*world.route.at(signal.along), thick, LANE_M)


def draw_stop_line(surface, camera: Camera, world: World, signal: Signal, px: float) -> None:
    """Draw a light's or a stop sign's bar in the colour it shows now, edged white."""
    corners = [camera.to_screen(corner) for corner in stop_line(camera, world, signal, px)]
    pygame.draw.polygon(surface, SIGNAL_COLORS[signal.color(world.time)], corners)
    pygame.draw.polygon(surface, RING, corners, max(1, round(px)))


def signal_name(signal: Signal, time: float) -> str:
    """Return what a light or a stop sign shows, in words, for its tag."""
    if signal.light is None:
        return "stop sign, stopped" if signal.stopped else "stop sign"
    color = signal.color(time)
    return f"{color} light" if color else "light not seen"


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
    kind = kind_of(thing)
    if kind in ("vehicle", "cyclist"):
        draw_car_shape(surface, camera, thing, thing.length, kind, sprites, px)
        return
    if kind == "building" or kind in sprites:
        draw_box(surface, camera, thing.corners(), thing.heading, kind, sprites)
        return
    x, y = camera.to_screen((thing.x, thing.y))
    size = mark_size(thing, camera, px)
    if kind == "pedestrian":
        pygame.draw.circle(surface, RING, (x, y), size + max(2, round(3 * px)))
        pygame.draw.circle(surface, COLORS["pedestrian"], (x, y), size)
        return
    cone = [(x, y - size), (x - size, y + 0.8 * size), (x + size, y + 0.8 * size)]
    pygame.draw.polygon(surface, COLORS["obstacle"], cone)
    stripe = round(0.3 * size)  # the white band of a traffic cone
    pygame.draw.line(surface, RING, (x - size // 2, y + stripe), (x + size // 2, y + stripe), 2)
    pygame.draw.polygon(surface, OUTLINE, cone, max(1, round(2 * px)))


def mark_size(thing: Thing, camera: Camera, px: float) -> float:
    """Return the radius in pixels of a walker's or cone's mark: true size, never below 12 px."""
    return max(MIN_MARK_PX * px, max(thing.length, thing.width) / 2 * camera.zoom)


def screen_box(camera: Camera, corners: list[Point]) -> pygame.Rect:
    """Return the smallest upright box on the screen around some corners."""
    dots = [pygame.Rect(camera.to_screen(corner), (1, 1)) for corner in corners]
    return dots[0].unionall(dots[1:])


def draw_labels(surface, camera: Camera, world: World, px: float, font) -> None:
    """Write each thing's name: a tag above walkers, cones and the car, and beside a stop line;
    quietly inside buildings.

    Only things within LABEL_RANGE_M of the car get a tag. A building's name shows only if it
    fits inside; a tag that would cover another is skipped.
    """
    car, gap = world.car, 3 * px
    bars = [stop_line(camera, world, signal, px) for signal in world.signals]
    taken = [screen_box(camera, corners) for corners in (car.corners(), *bars)]  # never hidden
    for signal, bar in zip(world.signals, bars, strict=True):
        text = signal_name(signal, world.time)
        wide, high = font.size(f" {text} ")[0], font.get_linesize()  # size() says too low
        away = (
            world.route.at(signal.along)[2] - math.pi / 4
        )  # ahead and right: our car waits behind
        x, y = camera.to_screen(bar[3])  # the front right corner
        x += math.copysign(wide / 2 + gap, math.cos(away))
        bottom = y - gap if math.sin(away) > 0 else y + high + gap
        taken.append(tag(surface, font, text, round(x), round(bottom), camera.width, taken))
    x, y = camera.to_screen((car.x, car.y))
    above = y - car.params.length / 2 * camera.zoom - gap  # clear of the car at any heading
    taken.append(tag(surface, font, NAMES["car"], x, round(above), camera.width, taken))
    for thing in world.things:
        if not thing.present:
            continue
        kind = kind_of(thing)
        x, y = camera.to_screen((thing.x, thing.y))
        if kind != "building" and math.dist((thing.x, thing.y), (car.x, car.y)) > LABEL_RANGE_M:
            continue
        if kind == "building":
            name = font.render(NAMES[kind], True, BUILDING_NAME)
            box = screen_box(camera, thing.corners())
            if name.get_width() < box.width and name.get_height() < box.height:
                surface.blit(name, name.get_rect(center=(x, y)))
            continue
        above = y - mark_size(thing, camera, px) - gap
        taken.append(
            tag(surface, font, NAMES.get(kind, kind), x, round(above), camera.width, taken)
        )


def tag(
    surface, font, text: str, centre_x: int, bottom: int, right_edge: int, taken
) -> pygame.Rect:
    """Write a name tag centred above a point, inside the map area, unless it covers a taken one.

    Return the tag's rectangle (empty when skipped).
    """
    if not (0 <= centre_x <= right_edge and 0 <= bottom <= surface.get_height()):
        return pygame.Rect(0, 0, 0, 0)  # the thing is off screen: no tag
    rendered = font.render(f" {text} ", True, TEXT, PANEL[:3])
    rect = rendered.get_rect(bottom=bottom, centerx=centre_x)
    rect.left = min(max(0, rect.left), right_edge - rect.width)
    if rect.collidelist(taken) != -1:
        return pygame.Rect(0, 0, 0, 0)
    surface.blit(rendered, rect)
    return rect


def draw_path(surface, camera: Camera, car: Car, plan: Plan, px: float) -> None:
    """Draw the planned path from the bumper on, a dot every half second: wide gaps are fast."""
    c, s = math.cos(car.heading), math.sin(car.heading)
    front = car.params.length / 2
    points = [(car.x + c * front, car.y + s * front)]
    for ahead, left, _ in plan:
        if ahead < front:
            continue  # beside or under the car: a line back to it would look like a sharp turn
        points.append((car.x + c * ahead - s * left, car.y + s * ahead + c * left))
    if len(points) < 2:
        return
    shown = [camera.to_screen(p) for p in points]
    for color, extra in ((OUTLINE, 2 * px), (LAYER_COLORS["path"], 0)):  # dark edge, then colour
        pygame.draw.lines(surface, color, False, shown, round(3 * px + 2 * extra))
        for dot in shown[1:]:
            pygame.draw.circle(surface, color, dot, round(5 * px + extra))


def draw_estimate(surface, camera: Camera, car: Car, estimate: Estimate, px: float) -> None:
    """Outline the car where it thinks it is, in the GNSS colour."""
    size = car.params.length, car.params.width
    corners = rect_corners(estimate.x, estimate.y, estimate.heading, *size)
    outline = [camera.to_screen(corner) for corner in corners]
    pygame.draw.polygon(surface, LAYER_COLORS["gnss"], outline, max(2, round(3 * px)))


def draw_car(surface, camera: Camera, world: World, sprites, px: float) -> None:
    """Draw our car: white, with a dark outline and a line to its front bumper."""
    car = world.car
    draw_car_shape(surface, camera, car, car.params.length, "car", sprites, px)


def draw_car_shape(surface, camera: Camera, body, length: float, kind: str, sprites, px: float):
    """Draw a car-shaped thing (our car or a vehicle) in its colour, outlined, with a nose line."""
    draw_box(surface, camera, body.corners(), body.heading, kind, sprites)
    if kind in sprites:
        return
    width = max(1, round(2 * px))
    pygame.draw.polygon(surface, OUTLINE, [camera.to_screen(c) for c in body.corners()], width)
    nose = (
        body.x + math.cos(body.heading) * length / 2,
        body.y + math.sin(body.heading) * length / 2,
    )
    pygame.draw.line(
        surface, OUTLINE, camera.to_screen((body.x, body.y)), camera.to_screen(nose), width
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
    """Draw the radar's fan as a faint shape that stops where each ray hits, and mark the target."""
    x, y, heading = radar.mount_pose(world.car)
    ends = []
    for i, distance in enumerate(radar.fan):
        bearing = heading + radar.fov * (2 * i / (len(radar.fan) - 1) - 1)
        ends.append(
            camera.to_screen((x + math.cos(bearing) * distance, y + math.sin(bearing) * distance))
        )
    if len(ends) < 2:
        return
    wedge = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    pygame.draw.polygon(
        wedge, (*LAYER_COLORS["radar"], RADAR_ALPHA), [camera.to_screen((x, y)), *ends]
    )
    surface.blit(wedge, (0, 0))
    if not radar.reading["detected"]:
        return
    target = ends[radar.fan.index(min(radar.fan))]  # where the nearest ray hit
    pygame.draw.circle(surface, RADAR_TARGET, target, max(5, round(7 * px)), max(2, round(3 * px)))
    if font:
        reading = radar.reading
        text = f"radar {reading['distance']:.0f} m, closing {reading['closing_speed']:.1f} m/s"
        label(surface, font, text, (target[0] + round(10 * px), target[1]), camera.width)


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
        label(surface, font, "goal", (centre[0] + radius, centre[1] - radius), camera.width)


def label(surface, font, text: str, at: tuple[int, int], right_edge: int) -> None:
    """Write a short label on a dark backing at a pixel, moved left to end before right_edge."""
    rendered = font.render(f" {text} ", True, TEXT, PANEL[:3])
    surface.blit(rendered, (min(at[0], right_edge - rendered.get_width()), at[1]))
