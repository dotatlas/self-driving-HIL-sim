"""The things in the world besides the car: one small base class, one level of subclasses (D12)."""

import math
from dataclasses import dataclass

from hilsim.geometry import Point, rect_corners
from hilsim.path import Path

PEDESTRIAN_SIZE = 0.5  # m, a pedestrian's square footprint
VEHICLE_LENGTH, VEHICLE_WIDTH = 4.5, 1.8  # m, the same size as our car


@dataclass
class Thing:
    """What every world object shares: a pose and a rectangular footprint."""

    x: float
    y: float
    heading: float
    length: float
    width: float

    def corners(self) -> list[Point]:
        """Return the footprint corners, for collisions, the lidar and drawing."""
        return rect_corners(self.x, self.y, self.heading, self.length, self.width)

    def step(self, dt: float) -> None:
        """Do nothing: most things stay where they are. World.step calls it on every thing."""

    def velocity(self) -> tuple[float, float]:
        """Return the velocity (vx, vy) in m/s: most things stand still. The radar reads it."""
        return 0.0, 0.0


class Building(Thing):
    """A building: a rectangle the car must not touch."""


class Obstacle(Thing):
    """A static obstacle on or beside the road, such as a cone or a box."""


@dataclass
class Pedestrian(Thing):
    """A person who walks along a path at their own speed, and turns back at each end."""

    path: Path
    speed: float
    along: float = 0.0
    direction: int = 1  # 1 walks toward the path's end, -1 back toward its start

    @classmethod
    def on_path(cls, path: Path, speed: float, along: float = 0.0, direction: int = 1):
        """Return a pedestrian placed a distance along a path. The map loader calls it."""
        walker = cls(0.0, 0.0, 0.0, PEDESTRIAN_SIZE, PEDESTRIAN_SIZE, path, speed, along, direction)
        walker.place()
        return walker

    def velocity(self) -> tuple[float, float]:
        """Return the walking velocity: the speed along the way the pedestrian faces."""
        return self.speed * math.cos(self.heading), self.speed * math.sin(self.heading)

    def place(self) -> None:
        """Set the pose from how far along the path the pedestrian is and which way it walks."""
        self.x, self.y, heading = self.path.at(self.along)
        self.heading = heading if self.direction == 1 else heading + math.pi

    def step(self, dt: float) -> None:
        """Walk one time step along the path, turning back at either end."""
        self.along += self.direction * self.speed * dt
        if self.along >= self.path.length:
            self.along, self.direction = 2 * self.path.length - self.along, -1
        elif self.along <= 0.0:
            self.along, self.direction = -self.along, 1
        self.place()


@dataclass
class Vehicle(Thing):
    """Another car that drives one lane at a constant speed, and starts over at the lane's end.

    shortcut: it never brakes or reacts to anything; smarter traffic is later.
    """

    path: Path
    speed: float
    along: float = 0.0

    @classmethod
    def on_lane(cls, path: Path, speed: float, along: float = 0.0):
        """Return a vehicle placed a distance along its lane. The map loader calls it."""
        vehicle = cls(0.0, 0.0, 0.0, VEHICLE_LENGTH, VEHICLE_WIDTH, path, speed, along)
        vehicle.place()
        return vehicle

    def velocity(self) -> tuple[float, float]:
        """Return the driving velocity: the speed along the lane."""
        return self.speed * math.cos(self.heading), self.speed * math.sin(self.heading)

    def place(self) -> None:
        """Set the pose from how far along the lane the vehicle is."""
        self.x, self.y, self.heading = self.path.at(self.along)

    def step(self, dt: float) -> None:
        """Drive one time step along the lane; past its end, start again at its beginning."""
        self.along = (self.along + self.speed * dt) % self.path.length
        self.place()
