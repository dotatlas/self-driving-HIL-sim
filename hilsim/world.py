"""The world: roads, things and the car, stepped together by a fixed time step (D10)."""

import math
import random
from dataclasses import dataclass, field

from hilsim.car import Car, Controls
from hilsim.geometry import Point, rects_overlap
from hilsim.path import Path
from hilsim.things import Thing

DT = 0.01  # s per step (D10)
ARRIVAL_RADIUS = 4.0  # m from the destination
LANE_SLACK = 0.3  # m a corner may pass a recorded lane's edge: they are all drawn equally wide
AT_LINE_M = 6.0  # m before a stop sign's line where standing still counts as the stop
OFF_ROAD_LIMIT_S = 2.0  # a run ends after this long off the road without a break
STANDING_SPEED = 0.1  # m/s; slower than this, the car counts as standing still
TIME_LIMIT_S = 180.0  # a kill switch for a car that is stuck, far longer than any run needs


@dataclass
class Road:
    """A road: a centre line and a width that spreads equally to both sides.

    It has `lanes` lanes each way; traffic keeps right, so our lane is right of the centre line.
    A one-way road is a single lane: its path is the lane's centre, in the way traffic drives.
    """

    path: Path
    width: float
    lanes: int = 1  # each way
    one_way: bool = False
    box: tuple[float, float, float, float] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        """Store the box around the centre line, so far-away roads are skipped quickly."""
        xs, ys = [x for x, _ in self.path.points], [y for _, y in self.path.points]
        self.box = (min(xs), min(ys), max(xs), max(ys))

    def near(self, p: Point, margin: float) -> bool:
        """Return True when p is within margin of the box around the centre line."""
        x0, y0, x1, y1 = self.box
        return x0 - margin <= p[0] <= x1 + margin and y0 - margin <= p[1] <= y1 + margin

    @property
    def lane_width(self) -> float:
        """Return one lane's width in metres."""
        return self.width / (2 * self.lanes)

    def lane(self, forward: bool, k: int = 0) -> Path:
        """Return the centre of lane k (0 is next to the centre line), the way traffic drives it.

        Forward lanes run with the road, right of its centre line; the others run against it.
        """
        if self.one_way:
            return self.path
        side = (k + 0.5) * self.lane_width
        if forward:
            return self.path.offset(-side)
        return Path(self.path.offset(side).points[::-1])

    def contains(self, p: Point, beside: float = 0.0) -> bool:
        """Return True when p is on the road, or within `beside` metres of its side."""
        half = self.width / 2 + beside
        return self.near(p, half) and self.path.project(p)[1] <= half

    def allows(self, corner: Point) -> bool:
        """Return True when a corner of the car may be here. Our own roads are drawn exactly."""
        return self.contains(corner, LANE_SLACK if self.one_way else 0.0)


@dataclass(frozen=True)
class Marking:
    """A painted line, a kerb or a crosswalk. Only drawn: nothing in the simulation reads it."""

    kind: str  # "edge", "white", "yellow" or "crosswalk"
    dashed: bool
    points: list[Point]


@dataclass
class Signal:
    """A traffic light or a stop sign on the route, at its stop line.

    A stop sign counts as red until the car has stood still at its line, then as green.
    """

    along: float  # m along the route to the stop line
    light: list | None = None  # [second, color]: what it shows from when on. None: a stop sign
    stopped: bool = False  # the car has stood still at this stop sign

    def color(self, time: float) -> str | None:
        """Return "red", "yellow" or "green" at a time, or None while the light is not seen."""
        if self.light is None:
            return "green" if self.stopped else "red"
        shown = [color for start, color in self.light if start <= time + 1e-9]
        return shown[-1] if shown else None


@dataclass(frozen=True)
class StepResult:
    """What happened in one step. The run and its score (A4) read it."""

    hit: Thing | None  # the first thing the car touches, if any
    off_road: bool  # a corner of the car is outside every road (see Road.allows)
    on_sidewalk: bool  # one of those corners is on a road's sidewalk
    arrived: bool  # the car is within ARRIVAL_RADIUS of the destination, at the route's end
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
    sidewalk_width: float = 2.0  # beside each road; driving on it ends the run at once
    name: str = ""
    markings: list[Marking] = field(default_factory=list)
    signals: list[Signal] = field(default_factory=list)  # in the order the route meets them
    cruise_speed: float = 8.0  # m/s the scripted driver holds on this map
    recorded_drive: list = field(default_factory=list)  # how a real driver drove this scene
    time: float = 0.0  # s of simulated time
    off_road_s: float = 0.0  # s off the road without a break; back on the road it is 0 again
    off_road_total_s: float = 0.0  # s off the road in the whole run, for the score
    reds_run: int = 0  # stop lines driven over on red in the whole run, for the score
    steps: int = 0  # steps taken; sensors count their update periods in steps
    noise: random.Random = field(default_factory=lambda: random.Random(0))  # sensor noise only
    start_progress: float = field(init=False)  # m along the route where the run began
    progress: float = field(init=False)  # m along the route now

    def __post_init__(self) -> None:
        """Note where on the route the car starts, so the score counts only what it covers."""
        self.start_progress = self.progress = self.route.project((self.car.x, self.car.y))[0]

    def step(self, controls: Controls, dt: float) -> StepResult:
        """Move the car and every thing by one time step, then report what happened."""
        self.car.step(controls, dt)
        for thing in self.things:
            thing.step(dt)
        self.time += dt
        self.steps += 1
        result = self.check()
        self.off_road_s = self.off_road_s + dt if result.off_road else 0.0
        self.off_road_total_s += dt if result.off_road else 0.0
        before, self.progress = self.progress, result.progress
        self.watch_signals(before)
        return result

    def watch_signals(self, before: float) -> None:
        """Note a stop at a stop sign, and count a line the car just drove over on red.

        The middle of the car counts: with the nose over the line it can still wait.
        shortcut: a right turn on red counts too, which the US allows after a stop; tell turns
        apart when a map has many.
        """
        for signal in self.signals:
            standing = self.car.speed < STANDING_SPEED
            if standing and 0 <= signal.along - self.progress <= AT_LINE_M:
                signal.stopped = True
            if before < signal.along <= self.progress and signal.color(self.time) == "red":
                self.reds_run += 1

    def next_signal(self) -> Signal | None:
        """Return the first signal whose line the car has not driven over. The camera calls it."""
        return next((s for s in self.signals if s.along > self.progress), None)

    def sense(self) -> dict:
        """Return every sensor's latest reading by name. Call it after step(); it moves nothing."""
        return {sensor.name: sensor.read(self) for sensor in self.car.sensors}

    def check(self) -> StepResult:
        """Return the collision, road, arrival and progress checks for the car where it is now."""
        corners = self.car.corners()
        hit = next(
            (t for t in self.things if t.present and rects_overlap(corners, t.corners())), None
        )
        position, walk = (self.car.x, self.car.y), self.sidewalk_width
        reach = math.hypot(self.car.params.length, self.car.params.width) / 2  # centre to corner
        reach += max(walk, LANE_SLACK)
        nearby = [road for road in self.roads if road.near(position, road.width / 2 + reach)]
        outside = [c for c in corners if not any(road.allows(c) for road in nearby)]
        on_sidewalk = walk > 0 and any(r.contains(c, walk) for r in nearby for c in outside)
        progress, lane_offset = self.route.locate(position)
        # A route that turns back can pass beside its goal long before its end.
        near_the_end = self.route.length - progress <= 2 * ARRIVAL_RADIUS
        arrived = near_the_end and math.dist(position, self.destination) <= ARRIVAL_RADIUS
        wrong_side = self.wrong_side()
        return StepResult(
            hit, bool(outside), on_sidewalk, arrived, progress, lane_offset, wrong_side
        )

    def wrong_side(self) -> bool:
        """Return True when the car is on the oncoming side of the road nearest to it.

        On a two-way road that is left of its centre line; on a one-way lane it is facing more
        than 90 degrees away from the lane's direction.
        """
        position = (self.car.x, self.car.y)
        nearby = [road for road in self.roads if road.near(position, 10.0)] or self.roads
        found = [(road, *road.path.locate(position)) for road in nearby]
        road, along, side = min(found, key=lambda f: abs(f[2]))
        if road.one_way:
            return math.cos(self.car.heading - road.path.at(along)[2]) < 0
        return side > 0
