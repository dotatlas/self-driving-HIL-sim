"""A polyline that roads, routes and pedestrians follow: points joined by straight segments.

Roads are built from pieces of length and curl (from_pieces), as road formats like OpenDRIVE do.
"""

import math
from dataclasses import dataclass, field

from hilsim.geometry import Point, project_on_segment

CHORD_ERROR_M = 0.02  # a kept straight line stays this close to the true curve
WALK_STEP_M = 0.1  # how finely from_pieces walks along a curve


@dataclass
class Path:
    """A list of points joined by straight lines, measured by distance along it from the start."""

    points: list[Point]
    starts: list[float] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        """Store how far along the path each point is, for at() and project()."""
        self.starts = [0.0]
        for a, b in zip(self.points, self.points[1:], strict=False):
            self.starts.append(self.starts[-1] + math.dist(a, b))

    @classmethod
    def from_pieces(
        cls, x: float, y: float, heading: float, pieces: list[tuple[float, float, float]]
    ) -> Path:
        """Return a smooth path from a start pose and (length, curl at start, curl at end) pieces.

        Curl is 1/radius, positive to the left. It walks each piece in small steps, turning by
        curl x step, and keeps a point only as often as needed to stay within 2 cm of the curve.
        """
        points = [(x, y)]
        for length, curl_start, curl_end in pieces:
            sharpest = max(abs(curl_start), abs(curl_end))
            # A straight line of length c across a bend of radius R sits c²/(8R) inside it.
            keep_every = math.sqrt(8 * CHORD_ERROR_M / sharpest) if sharpest else length
            steps = max(1, math.ceil(length / WALK_STEP_M))
            step = length / steps
            since_kept = 0.0
            for i in range(steps):
                curl = curl_start + (curl_end - curl_start) * (i + 0.5) / steps
                middle = (
                    heading + curl * step / 2
                )  # move along the heading halfway through the turn
                x, y = x + math.cos(middle) * step, y + math.sin(middle) * step
                heading += curl * step
                since_kept += step
                if since_kept >= keep_every - 1e-9 or i == steps - 1:
                    points.append((x, y))
                    since_kept = 0.0
        return cls(points)

    def until(self, along: float) -> Path:
        """Return the part of this path from its start to a distance along it."""
        kept = [p for p, start in zip(self.points, self.starts, strict=True) if start < along]
        return Path([*kept, self.at(along)[:2]])

    def offset(self, distance: float) -> Path:
        """Return this path moved sideways by distance metres (left is +): a lane or a road edge."""
        moved = []
        for i, (x, y) in enumerate(self.points):
            (ax, ay) = self.points[max(i - 1, 0)]
            (bx, by) = self.points[min(i + 1, len(self.points) - 1)]
            heading = math.atan2(by - ay, bx - ax)  # the direction through this point
            moved.append((x - math.sin(heading) * distance, y + math.cos(heading) * distance))
        return Path(moved)

    def locate(self, p: Point) -> tuple[float, float]:
        """Return (distance along, distance sideways) like project(), sideways + on the left."""
        along, sideways = self.project(p)
        x, y, heading = self.at(along)
        left = math.cos(heading) * (p[1] - y) - math.sin(heading) * (p[0] - x)
        return along, math.copysign(sideways, left)

    @property
    def length(self) -> float:
        """Return the path's total length in metres."""
        return self.starts[-1]

    def at(self, along: float) -> tuple[float, float, float]:
        """Return (x, y, heading) at a distance along the path, clamped to its two ends."""
        along = min(self.length, max(0.0, along))
        for i in range(len(self.points) - 1):
            seg_length = self.starts[i + 1] - self.starts[i]
            if along <= self.starts[i + 1] or i == len(self.points) - 2:
                (ax, ay), (bx, by) = self.points[i], self.points[i + 1]
                t = 0.0 if seg_length == 0 else (along - self.starts[i]) / seg_length
                return ax + t * (bx - ax), ay + t * (by - ay), math.atan2(by - ay, bx - ax)
        raise ValueError("a path needs at least 2 points")

    def project(self, p: Point) -> tuple[float, float]:
        """Return (distance along, distance sideways) of the path's point nearest to p."""
        best_along, best_sideways = 0.0, math.inf
        for i in range(len(self.points) - 1):
            t, sideways = project_on_segment(p, self.points[i], self.points[i + 1])
            if sideways < best_sideways:
                seg_length = self.starts[i + 1] - self.starts[i]
                best_along, best_sideways = self.starts[i] + t * seg_length, sideways
        return best_along, best_sideways
