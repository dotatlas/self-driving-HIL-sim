"""The cards drawn over the map: the run line, the drive card, the legend, and on demand the
details panel, the keys card, the pause sign and the end-of-run card.

They read the world only. Sizes are for 1080p and scale with the window height (px).
"""

import math
from dataclasses import dataclass, field

import pygame

from hilsim.car import Car
from hilsim.estimate import Estimate
from hilsim.pacing import Pacer
from hilsim.score import score, score_terms
from hilsim.sensors import RED
from hilsim.things import Replay
from hilsim.view import LAYER_COLORS, LAYERS, MUTED, PANEL, TEXT
from hilsim.world import TIME_LIMIT_S, World

BASE_FONT_PX = 18  # body text at 1080p
BIG_FONT_PX = 40  # the speed and the card titles
MPH_PER_MPS = 2.23694
DETAILS_WIDTH = 400  # px at 1080p
SOLID = PANEL[:3]
GOOD, BAD, NEUTRAL = (81, 207, 102), (255, 107, 107), (252, 196, 25)  # ending colours
GAS_BAR, BRAKE_BAR = (64, 192, 87), (255, 107, 107)
KEYS = (
    ("Space", "pause or resume"),
    ("+ / -", "playback speed"),
    ("F", "follow the car or show the whole map"),
    ("mouse wheel", "zoom"),
    (f"1 - {len(LAYERS)}", "turn a map layer on or off"),
    ("Tab", "every car stat and sensor value"),
    ("R, or Enter at the end", "run again"),
    ("N", "next Waymo scene, or new town traffic"),
    ("Esc", "start menu (stops this run)"),
    ("Q", "quit"),
)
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
DIRECTIONS = ("ahead", "front-left", "left", "rear-left", "behind", "rear-right", "right")
DIRECTIONS += ("front-right",)


@dataclass
class RunInfo:
    """What the window knows besides the world: the run number and how runs ended."""

    number: int = 1
    ending: str | None = None  # set when this run ends
    history: list[str] = field(default_factory=list)  # endings of earlier runs, newest last


def make_font(height_px: int, size: int = BASE_FONT_PX) -> pygame.font.Font:
    """Return a font of a 1080p size, scaled with the window height so 4K stays readable."""
    return pygame.font.SysFont("consolas,dejavusansmono,monospace", round(size * height_px / 1080))


# --- the words and numbers ---


def ending_title(ending: str) -> str:
    """Return the end card's title for how a run ended."""
    titles = {"arrived": "Arrived at the goal", "stopped": "Stopped"}
    titles["timeout"] = f"Gave up after {TIME_LIMIT_S:.0f} s"
    return titles.get(ending, ending[0].upper() + ending[1:])


def ending_color(ending: str):
    """Return green for arrived, red when we hit something, yellow for anything else."""
    return GOOD if ending == "arrived" else BAD if ending.startswith("hit a") else NEUTRAL


def run_line(world: World, info: RunInfo) -> str:
    """Return the one line at the top left: run number, time, progress along the route, score."""
    done, total = world.progress, world.route.length
    progress = f"{done:.0f} of {total:.0f} m ({100 * done / total:.0f}%)"
    replays = [thing for thing in world.things if isinstance(thing, Replay)]
    over = " · recording over, road now empty" if replays and replays[0].over() else ""
    points = round(score(world, info.ending))  # a whole number, so there is no "-0"
    return f"Run {info.number} · {world.time:.1f} s · {progress} · score {points}{over}"


def drive_lines(car: Car) -> tuple[str, str, int, int, str]:
    """Return the drive card's values: speed, speed in mph, gas %, brake %, steering."""
    degrees = math.degrees(car.steer)
    side = "left" if degrees > 0 else "right"
    steer = "straight" if abs(degrees) < 0.5 else f"{abs(degrees):.0f}° {side}"
    return (
        f"{car.speed:.1f} m/s",
        f"{car.speed * MPH_PER_MPS:.0f} mph",
        round(car.gas * 100),
        round(car.brake * 100),
        f"steer {steer}",
    )


def direction_word(bearing_deg: float) -> str:
    """Return a word for a bearing from the car (0 ahead, 90 left): ahead, front-left, ..."""
    return DIRECTIONS[round(bearing_deg / 45) % 8]


def estimate_lines(car: Car, estimate: Estimate) -> list[tuple[str, str]]:
    """Return the details rows for where the car thinks it is, and how wrong that is."""
    error = math.dist((estimate.x, estimate.y), (car.x, car.y))
    turned = math.degrees(math.remainder(estimate.heading - car.heading, math.tau))
    return [
        ("ESTIMATE (what the car believes)", ""),
        ("position", f"{estimate.x:.1f}, {estimate.y:.1f} m"),
        ("heading", f"{math.degrees(estimate.heading) % 360:.1f}°"),
        ("speed", f"{estimate.speed:.2f} m/s"),
        ("error", f"{error:.2f} m, {abs(turned):.1f}°"),
    ]


def score_line(world: World, ending: str) -> str:
    """Return the end card's score, with each rule that gave or cost points."""
    terms = score_terms(world, ending)
    parts = ", ".join(f"{name} {points:+.0f}" for name, points in terms.items() if round(points))
    return f"score {round(sum(terms.values()))}" + (f": {parts}" if parts else "")


def stat_lines(world: World) -> list[tuple[str, str]]:
    """Return (label, value) rows for the details panel; a row with no value is a heading."""
    car, lanes = world.car, world.check()  # check() only reads the world
    rows = [
        ("CAR (true values)", ""),
        ("speed", f"{car.speed:.2f} m/s ({car.speed * MPH_PER_MPS:.1f} mph)"),
        ("acceleration", f"{car.accel:.2f} m/s²"),
        ("steering", f"{math.degrees(car.steer):.1f}°"),
        ("heading", f"{math.degrees(car.heading) % 360:.1f}°"),
        ("yaw rate", f"{math.degrees(car.yaw_rate):.1f}°/s"),
        ("gas, brake", f"{car.gas * 100:.0f}%, {car.brake * 100:.0f}%"),
        ("position", f"{car.x:.1f}, {car.y:.1f} m"),
        ("lane offset", f"{lanes.lane_offset:+.2f} m"),
        ("side of road", "WRONG SIDE" if lanes.wrong_side else "own side"),
        ("odometer", f"{car.odometer:.1f} m"),
        ("SENSORS (what the driver sees)", ""),
    ]
    for sensor in car.sensors:
        rows.append((sensor.name.upper(), ""))
        if not sensor.reading.get("detected", True):
            rows.append(("detected", "nothing ahead"))  # the other values are stale
            continue
        for key, value in sensor.reading.items():
            if isinstance(value, tuple):  # a scan: show its nearest return
                nearest = min(value)
                bearing = 360 * value.index(nearest) / len(value)
                rows.append(("nearest", f"{nearest:.1f} m, {direction_word(bearing)}"))
            elif key == "detected":
                rows.append(("detected", "yes"))
            elif key == "red":  # a signal's colour
                rows.append(("shows", next(name for name, red in RED.items() if red == value)))
            else:
                unit, scale = SENSOR_UNITS.get(key, ("", 1.0))
                rows.append((key.replace("_", " "), f"{value * scale:.2f} {unit}".strip()))
    return rows


def layer_lines(layers: dict[str, bool]) -> list[tuple[str, str, str]]:
    """Return (key, name, state) for each layer, numbered from 1 in order. The legend shows them."""
    return [(str(i), name, "ON" if on else "off") for i, (name, on) in enumerate(layers.items(), 1)]


# --- the drawing ---


def panel(surface, rect: pygame.Rect, color=PANEL) -> None:
    """Fill a rectangle with the dark panel colour (see-through unless color is solid)."""
    box = pygame.Surface(rect.size, pygame.SRCALPHA)
    box.fill(color)
    surface.blit(box, rect.topleft)


def draw_run_line(surface, font, world: World, info: RunInfo, margin: int) -> None:
    """Draw the run line at the top left, and under it the last five endings, newest first."""
    line = font.get_linesize()
    text = font.render(run_line(world, info), True, TEXT)
    words = [(ending, ending_color(ending)) for ending in reversed(info.history[-5:])]
    earlier = [font.render("earlier:", True, MUTED)]
    earlier += [font.render(f"  {ending}", True, color) for ending, color in words]
    width = max(text.get_width(), sum(e.get_width() for e in earlier)) + line
    rows = 2 if words else 1
    panel(surface, pygame.Rect(margin, margin, width, line * rows + line // 2))
    surface.blit(text, (margin + line // 2, margin + line // 4))
    x = margin + line // 2
    for part in earlier if words else []:
        surface.blit(part, (x, margin + line // 4 + line))
        x += part.get_width()


def draw_drive_card(surface, font, big, car: Car, bottom_left: tuple[int, int], px: float) -> None:
    """Draw the speed large, gas and brake as bars with their %, and the steering."""
    speed, mph, gas, brake, steer = drive_lines(car)
    line, pad = font.get_linesize(), font.get_linesize() // 2
    width = round(300 * px)
    height = big.get_linesize() + 3 * line + 2 * pad
    left, top = bottom_left[0], bottom_left[1] - height
    panel(surface, pygame.Rect(left, top, width, height))
    shown = big.render(speed, True, TEXT)
    surface.blit(shown, (left + pad, top + pad))
    small = font.render(mph, True, MUTED)
    surface.blit(small, (left + 2 * pad + shown.get_width(), top + pad + shown.get_height() - line))
    y = top + pad + big.get_linesize()
    bar_left, bar_width = left + 4 * line, width - 7 * line
    for name, percent, color in (("gas", gas, GAS_BAR), ("brake", brake, BRAKE_BAR)):
        surface.blit(font.render(name, True, MUTED), (left + pad, y))
        bar = pygame.Rect(bar_left, y + line // 3, bar_width, line // 3)
        pygame.draw.rect(surface, MUTED, bar, 1)
        pygame.draw.rect(
            surface, color, (bar.left, bar.top, bar.width * percent // 100, bar.height)
        )
        value = font.render(f"{percent}%", True, TEXT)
        surface.blit(value, (left + width - pad - value.get_width(), y))
        y += line
    surface.blit(font.render(steer, True, TEXT), (left + pad, y))


def draw_legend(surface, font, layers: dict[str, bool], bottom_right: tuple[int, int]) -> int:
    """Draw the layers legend; an off row is muted, with a hollow swatch. Return its top."""
    line, pad = font.get_linesize(), font.get_linesize() // 2
    rows = layer_lines(layers)
    width, height = 11 * line, line * (len(rows) + 1) + 2 * pad
    left, top = bottom_right[0] - width, bottom_right[1] - height
    panel(surface, pygame.Rect(left, top, width, height))
    title = f"LAYERS (keys 1-{len(rows)})"
    surface.blit(font.render(title, True, MUTED), (left + pad, top + pad))
    for i, (key, name, state) in enumerate(rows):
        y = top + pad + (i + 1) * line
        on = state == "ON"
        color = TEXT if on else MUTED
        surface.blit(font.render(key, True, MUTED), (left + pad, y))
        swatch = pygame.Rect(left + pad + line, y + line // 4, line // 2, line // 2)
        pygame.draw.rect(
            surface, LAYER_COLORS.get(name, MUTED) if on else MUTED, swatch, 0 if on else 1
        )
        surface.blit(font.render(name, True, color), (left + pad + 2 * line, y))
        shown = font.render(state, True, color)
        surface.blit(shown, (left + width - pad - shown.get_width(), y))
    return top


def draw_playback(surface, font, pacer: Pacer, world: World, bottom_right: tuple[int, int]) -> int:
    """Draw the playback speed and the H hint; say the real speed only when it falls behind."""
    speed = "max" if math.isinf(pacer.speed) else f"{pacer.speed:g}x"
    text = f"{speed} playback"
    if not math.isinf(pacer.speed) and world.time > 1 and pacer.actual_speed < 0.8 * pacer.speed:
        text += f" ({pacer.actual_speed:.1f}x real)"
    shown = font.render(f"{text} · H keys", True, TEXT)
    line = font.get_linesize()
    rect = pygame.Rect(0, 0, shown.get_width() + line, line + line // 2)
    rect.bottomright = bottom_right
    panel(surface, rect)
    surface.blit(shown, shown.get_rect(center=rect.center))
    return rect.top


def draw_card(surface, font, big, title: str, color, lines: list[str], center, table=False):
    """Draw a card: a large title in its colour, then lines (the last one muted).

    The lines are centred, or left-aligned as one block when table is True (the keys card).
    """
    line = font.get_linesize()
    rendered = [big.render(title, True, color)]
    rendered += [
        font.render(text, True, MUTED if i == len(lines) - 1 else TEXT)
        for i, text in enumerate(lines)
    ]
    width = max(r.get_width() for r in rendered) + 2 * line
    height = sum(r.get_height() for r in rendered) + 2 * line
    rect = pygame.Rect(0, 0, width, height)
    rect.center = center
    panel(surface, rect, SOLID)
    y = rect.top + line
    for i, r in enumerate(rendered):
        if table and i > 0:
            surface.blit(r, (rect.left + line, y))
        else:
            surface.blit(r, r.get_rect(midtop=(rect.centerx, y)))
        y += r.get_height()


def draw_end_card(surface, font, big, world: World, ending: str, center) -> None:
    """Draw how the run ended, when and how far, and what to press next."""
    lines = [
        f"after {world.time:.1f} s and {world.car.odometer:.0f} m",
        score_line(world, ending),
        "Enter run again · N next · Esc start menu",
    ]
    draw_card(surface, font, big, ending_title(ending), ending_color(ending), lines, center)


def draw_keys_card(surface, font, big, center) -> None:
    """Draw every key and what it does; any key closes the card."""
    width = max(len(k) for k, _ in KEYS)
    lines = [f"{k:>{width}}   {action}" for k, action in KEYS] + ["", "press any key to close"]
    draw_card(surface, font, big, "Keys", TEXT, lines, center, table=True)


def draw_sign(surface, font, big, center_top: tuple[int, int], title: str, hint: str, color=TEXT):
    """Draw a sign at the top centre: PAUSED, or the off-road countdown."""
    title = big.render(title, True, color)
    hint = font.render(hint, True, TEXT)
    line = font.get_linesize()
    rect = pygame.Rect(
        0,
        0,
        max(title.get_width(), hint.get_width()) + 2 * line,
        title.get_height() + hint.get_height() + line,
    )
    rect.midtop = center_top
    panel(surface, rect)
    surface.blit(title, title.get_rect(midtop=(rect.centerx, rect.top + line // 2)))
    surface.blit(
        hint, hint.get_rect(midtop=(rect.centerx, rect.top + line // 2 + title.get_height()))
    )


def draw_details(surface, font, world: World, estimate: Estimate, fps: float, width: int) -> None:
    """Draw every car stat, sensor value and the estimate down the right side, fps last."""
    line, pad = font.get_linesize(), font.get_linesize() // 2
    left = surface.get_width() - width
    panel(surface, pygame.Rect(left, 0, width, surface.get_height()), SOLID)
    y = pad
    for label, value in stat_lines(world) + estimate_lines(world.car, estimate):
        if not value:  # a heading, with a rule under it
            y += pad // 2
            surface.blit(font.render(label, True, TEXT), (left + pad, y))
            pygame.draw.line(
                surface, MUTED, (left + pad, y + line - 2), (left + width - pad, y + line - 2)
            )
        else:
            surface.blit(font.render(label, True, MUTED), (left + pad, y))
            shown = font.render(value, True, TEXT)
            surface.blit(shown, (left + width - pad - shown.get_width(), y))
        y += line
    fps_text = font.render(f"{fps:.0f} frames per second", True, MUTED)
    surface.blit(fps_text, (left + pad, surface.get_height() - line - pad))
