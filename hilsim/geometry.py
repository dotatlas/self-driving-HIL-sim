"""Plain 2D geometry on (x, y) points: rectangle corners, distance to a segment, and overlap."""

import math

type Point = tuple[float, float]


def rect_corners(x: float, y: float, heading: float, length: float, width: float) -> list[Point]:
    """Return the four corners of a rectangle centred on (x, y) and turned by heading, in order."""
    c, s = math.cos(heading), math.sin(heading)
    half_l, half_w = length / 2, width / 2
    offsets = ((half_l, half_w), (-half_l, half_w), (-half_l, -half_w), (half_l, -half_w))
    return [(x + c * dx - s * dy, y + s * dx + c * dy) for dx, dy in offsets]


def project_on_segment(p: Point, a: Point, b: Point) -> tuple[float, float]:
    """Return how far along segment a-b (0 to 1) the nearest point to p is, and its distance."""
    abx, aby = b[0] - a[0], b[1] - a[1]
    length_sq = abx * abx + aby * aby
    t = 0.0 if length_sq == 0 else ((p[0] - a[0]) * abx + (p[1] - a[1]) * aby) / length_sq
    t = min(1.0, max(0.0, t))
    return t, math.dist(p, (a[0] + t * abx, a[1] + t * aby))


def rects_overlap(a: list[Point], b: list[Point]) -> bool:
    """Return True when two rectangles (corner lists) overlap, by the separating axis test.

    Two convex shapes are apart exactly when some edge's normal has their shadows apart.
    """
    for shape in (a, b):
        for i in range(4):
            (x1, y1), (x2, y2) = shape[i], shape[(i + 1) % 4]
            nx, ny = y1 - y2, x2 - x1
            shadow_a = [nx * x + ny * y for x, y in a]
            shadow_b = [nx * x + ny * y for x, y in b]
            if max(shadow_a) < min(shadow_b) or max(shadow_b) < min(shadow_a):
                return False
    return True


def ray_hit(origin: Point, angle: float, a: Point, b: Point) -> float | None:
    """Return how far along a ray from origin (pointing at angle) it meets segment a-b, or None.

    The lidar and the radar call it for every edge of every thing in range.
    """
    dx, dy = math.cos(angle), math.sin(angle)
    ex, ey = b[0] - a[0], b[1] - a[1]
    denom = dx * ey - dy * ex
    if denom == 0:  # parallel: never meets
        return None
    ox, oy = a[0] - origin[0], a[1] - origin[1]
    distance = (ox * ey - oy * ex) / denom  # along the ray
    t = (ox * dy - oy * dx) / denom  # along the segment, 0 to 1
    return distance if distance >= 0 and 0 <= t <= 1 else None
