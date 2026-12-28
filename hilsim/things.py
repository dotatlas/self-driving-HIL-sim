"""The things in the world besides the car: one small base class, one level of subclasses (D12)."""

import math
from bisect import bisect_right
from dataclasses import dataclass, field

from hilsim.geometry import Point, rect_corners
from hilsim.path import Path

PEDESTRIAN_SIZE = 0.5  # m, a pedestrian's square footprint
VEHICLE_LENGTH, VEHICLE_WIDTH = 4.5, 1.8  # m, the same size as our car
REPLAY_STEP_S = 0.1  # s between recorded states (Waymo records 10 a second)


@dataclass
class Thing:
    """What every world object shares: a pose and a rectangular footprint."""

    x: float
    y: float
    heading: float
    length: float
    width: float
    present = True  # not a field: only a Replay is ever absent; the world and sensors skip it

    def corners(self) -> list[Point]:
        """Return the footprint corners, for collisions, the lidar and drawing."""
        return rect_corners(self.x, self.y, self.heading, self.length, self.width)

    def step(self, dt: float) -> None:
        """Do nothing: most things stay where they are. World.step calls it on every thing."""

    def velocity(self) -> tuple[float, float]:
        """Return the velocity (vx, vy) in m/s: most things stand still. The radar reads it."""
        return 0.0, 0.0


def kind_of(thing: Thing) -> str:
    """Return what a thing is, for its colour, its name and the cost of hitting it."""
    return getattr(thing, "kind", type(thing).__name__.lower())  # a replay says it itself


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


@dataclass
class Replay(Thing):
    """A recorded road user (vehicle, pedestrian or cyclist) that moves as it really did.

    states holds [x, y, heading, vx, vy] every REPLAY_STEP_S, or None where it was not seen.
    It is there from the first time it was seen to the last. In between it moves in a straight
    line from one seen state to the next, also when it was hidden for a moment.
    After the recording ends it is gone, so a slow car finishes its route on an empty road.
    shortcut: it replays the record and never reacts to our car (log replay).
    """

    kind: str
    states: list
    time: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    seen: list[int] = field(init=False, repr=False)  # which states are not None

    def __post_init__(self) -> None:
        """List the seen states, so place() finds the two around the current time quickly."""
        self.seen = [k for k, state in enumerate(self.states) if state is not None]

    @classmethod
    def from_states(cls, kind: str, length: float, width: float, states: list):
        """Return a replay at its first state. The map loader calls it."""
        thing = cls(0.0, 0.0, 0.0, length, width, kind, states)
        thing.place()
        return thing

    def velocity(self) -> tuple[float, float]:
        """Return the recorded velocity, for the radar."""
        return self.vx, self.vy

    def over(self) -> bool:
        """Return True once the recording has ended. The window's run line says so."""
        return self.time > (len(self.states) - 1) * REPLAY_STEP_S + 1e-9

    def place(self) -> None:
        """Set the pose between the two seen states around the current time."""
        index = self.time / REPLAY_STEP_S + 1e-9  # the small nudge keeps 0.3 / 0.1 at 3
        later = bisect_right(self.seen, index)
        self.present = 0 < later < len(self.seen)
        if not self.present:
            return
        k, k_next = self.seen[later - 1], self.seen[later]
        a, b, t = self.states[k], self.states[k_next], (index - k) / (k_next - k)
        turn = math.remainder(b[2] - a[2], math.tau)  # the short way round
        self.x, self.y = a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
        self.heading = a[2] + t * turn
        self.vx, self.vy = a[3] + t * (b[3] - a[3]), a[4] + t * (b[4] - a[4])

    def step(self, dt: float) -> None:
        """Move on by one time step along the recording."""
        self.time += dt
        self.place()
