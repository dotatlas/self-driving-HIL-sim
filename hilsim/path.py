"""A polyline that roads, routes and pedestrians follow: points joined by straight segments."""

import math
from dataclasses import dataclass, field

from hilsim.geometry import Point, project_on_segment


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
