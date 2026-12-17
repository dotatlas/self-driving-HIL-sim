"""The world: roads, things and the car, stepped together by a fixed time step (D10)."""

import math
import random
from dataclasses import dataclass, field

from hilsim.car import Car, Controls
from hilsim.geometry import Point, rects_overlap
from hilsim.path import Path
from hilsim.things import Thing

ARRIVAL_RADIUS = 4.0  # m from the destination


@dataclass
class Road:
    """A road: a centre line and a width that spreads equally to both sides.

    It has `lanes` lanes each way; traffic keeps right, so our lane is right of the centre line.
    """

    path: Path
    width: float
    lanes: int = 1  # each way

    @property
    def lane_width(self) -> float:
        """Return one lane's width in metres."""
        return self.width / (2 * self.lanes)

    def lane(self, forward: bool, k: int = 0) -> Path:
        """Return the centre of lane k (0 is next to the centre line), the way traffic drives it.

        Forward lanes run with the road, right of its centre line; the others run against it.
        """
        side = (k + 0.5) * self.lane_width
        if forward:
            return self.path.offset(-side)
        return Path(self.path.offset(side).points[::-1])

    def contains(self, p: Point) -> bool:
        """Return True when p is within half the road's width of its centre line."""
        return self.path.project(p)[1] <= self.width / 2


@dataclass(frozen=True)
class StepResult:
    """What happened in one step. The run and its score (A4) read it."""

    hit: Thing | None  # the first thing the car touches, if any
    off_road: bool  # a corner of the car is outside every road
    arrived: bool  # the car is within ARRIVAL_RADIUS of the destination
    progress: float  # m along the route to the car's nearest point on it
    lane_offset: float  # m from the route (the centre of the car's lane), + to the left
    wrong_side: bool  # the car's centre is left of its road's centre line: the oncoming side


@dataclass
class World:
    """Everything the simulation steps. It never reads the clock; the window only reads it."""

    roads: list[Road]
    things: list[Thing]
    car: Car
    route: Path
    destination: Point
    sidewalk_width: float = 2.0  # drawn beside each road; driving on it counts as off road
    name: str = ""
    time: float = 0.0  # s of simulated time
    steps: int = 0  # steps taken; sensors count their update periods in steps
    noise: random.Random = field(default_factory=lambda: random.Random(0))  # sensor noise only

    def step(self, controls: Controls, dt: float) -> StepResult:
        """Move the car and every thing by one time step, then report what happened."""
        self.car.step(controls, dt)
        for thing in self.things:
            thing.step(dt)
        self.time += dt
        self.steps += 1
        return self.check()

    def sense(self) -> dict:
        """Return every sensor's latest reading by name. Call it after step(); it moves nothing."""
        return {sensor.name: sensor.read(self) for sensor in self.car.sensors}

    def check(self) -> StepResult:
        """Return the collision, road, arrival and progress checks for the car where it is now."""
        corners = self.car.corners()
        hit = next((t for t in self.things if rects_overlap(corners, t.corners())), None)
        off_road = not all(any(road.contains(c) for road in self.roads) for c in corners)
        position = (self.car.x, self.car.y)
        arrived = math.dist(position, self.destination) <= ARRIVAL_RADIUS
        progress, lane_offset = self.route.locate(position)
        sides = [road.path.locate(position)[1] for road in self.roads]
        wrong_side = min(sides, key=abs) > 0  # left of the nearest road's centre line
        return StepResult(hit, off_road, arrived, progress, lane_offset, wrong_side)
