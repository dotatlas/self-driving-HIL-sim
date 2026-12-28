"""Drive the scripted driver through a map and draw the map and the car's path as an SVG picture.

The whole run in one picture, which the window cannot show. Usage:
    uv run python tools/draw_run.py [map.yaml] [--seed N] [--out runs/run.svg]
"""

import argparse
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run from tools/, import hilsim

from hilsim.drive import DRIVERS, drive_step  # noqa: E402
from hilsim.geometry import Point  # noqa: E402
from hilsim.mapfile import load_map  # noqa: E402
from hilsim.things import Pedestrian, kind_of  # noqa: E402

SCALE = 4  # pixels per metre
MARGIN = 20  # m around the map
COLORS = {"building": "#9aa5b1", "obstacle": "#e8590c", "pedestrian": "#1c7ed6"}
COLORS |= {"vehicle": "#9c36b5", "cyclist": "#b87333"}


def run(map_file: Path, seed: int) -> tuple:
    """Drive one run and return the world at the end, the car's path and how the run ended."""
    world = load_map(map_file, seed)
    driver = DRIVERS["scripted"](world)
    trail = [(world.car.x, world.car.y)]
    while (ending := drive_step(world, driver)) is None:
        trail.append((world.car.x, world.car.y))
    return world, trail, ending


def draw(world, trail: list[Point], ending: str) -> str:
    """Return an SVG of the roads, sidewalks, things, start, destination and the car's path."""
    corners = [p for r in world.roads for p in r.path.points]
    corners += [c for thing in world.things for c in thing.corners()]
    xs, ys = [p[0] for p in corners], [p[1] for p in corners]
    left, right = min(xs) - MARGIN, max(xs) + MARGIN
    bottom, top = min(ys) - MARGIN, max(ys) + MARGIN

    def px(p: Point) -> str:
        """Return a point in pixels; the screen's y points down, so it is flipped."""
        return f"{(p[0] - left) * SCALE:.1f},{(top - p[1]) * SCALE:.1f}"

    def line(points: list[Point], color: str, width_m: float, extra: str = "") -> str:
        """Return a polyline of the given width in metres."""
        pts = " ".join(px(p) for p in points)
        return (
            f'<polyline points="{pts}" fill="none" stroke="{color}" '
            f'stroke-width="{width_m * SCALE:.1f}" stroke-linejoin="round" {extra}/>'
        )

    def box(corners: list[Point], color: str) -> str:
        """Return a filled polygon from four corners."""
        return f'<polygon points="{" ".join(px(c) for c in corners)}" fill="{color}"/>'

    parts = []
    for road in world.roads:
        parts.append(line(road.path.points, "#d0d4d9", road.width + 2 * world.sidewalk_width))
        parts.append(line(road.path.points, "#495057", road.width))
        if not road.one_way:
            parts.append(line(road.path.points, "#f8f9fa", 0.15, 'stroke-dasharray="12 12"'))
    for thing in world.things:
        if not thing.present:
            continue
        parts.append(box(thing.corners(), COLORS[kind_of(thing)]))
        if isinstance(thing, Pedestrian):
            parts.append(line(thing.path.points, "#1c7ed6", 0.1, 'stroke-dasharray="4 4"'))
    parts.append(line(trail, "#2f9e44", 0.4))
    parts.append(box(world.car.corners(), "#2f9e44"))
    dx, dy = px(world.destination).split(",")
    parts.append(f'<circle cx="{dx}" cy="{dy}" r="{4 * SCALE}" fill="none" stroke="#e03131"/>')
    sx, sy = px(trail[0]).split(",")
    parts.append(f'<circle cx="{sx}" cy="{sy}" r="6" fill="#2f9e44"/>')

    width, height = (right - left) * SCALE, (top - bottom) * SCALE
    label = f"{world.name}: {ending} after {world.time:.1f} s, {world.car.odometer:.0f} m driven"
    label = html.escape(label)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}">'
        f'<rect width="100%" height="100%" fill="#f1f3f5"/>{"".join(parts)}'
        f'<text x="12" y="24" font-family="sans-serif" font-size="16">{label}</text></svg>'
    )


def main() -> None:
    """Parse the arguments, drive one run and write the picture."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("map", nargs="?", default="maps/town.yaml", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--out", type=Path, default=Path("runs/run.svg"))
    args = parser.parse_args()
    world, trail, ending = run(args.map, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(draw(world, trail, ending), encoding="utf-8")
    print(f"{ending} after {world.time:.1f} s; picture: {args.out}")


if __name__ == "__main__":
    main()
