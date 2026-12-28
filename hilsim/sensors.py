"""The car's sensors: one Sensor base class, one subclass per kind of sensor (D12).

A new sensor is a new subclass with its own measure(), appended to car.sensors. World.sense()
reads every sensor in the list; nothing else needs to change.
"""

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from hilsim.geometry import Point, ray_hit
from hilsim.things import Thing

if TYPE_CHECKING:
    from hilsim.car import Car
    from hilsim.world import World

RED = {"green": 0.0, "yellow": 0.5, "red": 1.0}  # how much a signal's color says "stop"

type Reading = dict[str, float | tuple[float, ...]]
type Edge = tuple[Point, Point, Thing]


@dataclass
class Sensor:
    """What every sensor shares: a name, where it sits on the car, and how often it updates.

    shortcut: the period counts 10 ms simulation steps; make it seconds if dt ever changes.
    """

    name: str
    period_steps: int = 1  # update every this many steps (1 = 100 Hz at 10 ms)
    forward: float = 0.0  # m ahead of the car's centre
    left: float = 0.0  # m to the left of the car's centre
    yaw: float = 0.0  # rad the sensor is turned from the car's heading
    reading: Reading = field(default_factory=dict, init=False)
    last_step: int | None = field(default=None, init=False)  # when it measured: its time stamp

    def read(self, world: World) -> Reading:
        """Return the latest reading, measuring again only when the sensor is due."""
        if self.last_step is None or world.steps - self.last_step >= self.period_steps:
            self.reading = self.measure(world)
            self.last_step = world.steps
        return self.reading

    def mount_pose(self, car: Car) -> tuple[float, float, float]:
        """Return the sensor's (x, y, heading) in the world, from the car's pose and the mount."""
        c, s = math.cos(car.heading), math.sin(car.heading)
        x = car.x + c * self.forward - s * self.left
        y = car.y + s * self.forward + c * self.left
        return x, y, car.heading + self.yaw

    def measure(self, world: World) -> Reading:
        """Return a new reading. Each subclass writes this."""
        raise NotImplementedError


def edges_in_range(
    world: World, origin: Point, max_range: float, heading: float = 0.0, fov: float = math.pi
) -> list[Edge]:
    """Return the edges of every thing that could be within max_range of origin and within fov
    (half-width, rad) of heading. The lidar looks all round; the radar only ahead."""
    edges = []
    for thing in world.things:
        if not thing.present:
            continue
        size = (thing.length + thing.width) / 2  # more than the distance to any corner
        gap = math.dist(origin, (thing.x, thing.y))
        if gap - size > max_range:
            continue
        if fov < math.pi and gap > size:  # skip things clearly outside the cone
            bearing = math.atan2(thing.y - origin[1], thing.x - origin[0]) - heading
            if abs(math.remainder(bearing, math.tau)) > fov + math.asin(size / gap):
                continue
        corners = thing.corners()
        edges += [(corners[i], corners[(i + 1) % 4], thing) for i in range(4)]
    return edges


def cast(origin: Point, angle: float, edges: list[Edge], max_range: float) -> tuple:
    """Return (distance, thing) of the nearest edge along a ray, or (max_range, None)."""
    best, hit = max_range, None
    for a, b, thing in edges:
        distance = ray_hit(origin, angle, a, b)
        if distance is not None and distance < best:
            best, hit = distance, thing
    return best, hit


@dataclass
class Lidar(Sensor):
    """A 360-degree lidar: one flat ring of beams, each giving the distance to the nearest thing.

    It does not see the road edge: real cars take lanes from their map. shortcut: one flat ring.
    """

    name: str = "lidar"
    period_steps: int = 10  # 10 Hz, like a spinning lidar
    beams: int = 180  # one every 2 degrees: a person 10 m away is never between two beams
    max_range: float = 50.0
    noise: float = 0.03  # m, standard deviation

    def measure(self, world: World) -> Reading:
        """Return the distance along each beam, beam 0 pointing where the car faces."""
        x, y, heading = self.mount_pose(world.car)
        edges = edges_in_range(world, (x, y), self.max_range)
        distances = []
        for i in range(self.beams):
            angle = heading + 2 * math.pi * i / self.beams
            distance, hit = cast((x, y), angle, edges, self.max_range)
            if hit is not None:
                distance = min(self.max_range, max(0.0, world.noise.gauss(distance, self.noise)))
            distances.append(distance)
        return {"distances": tuple(distances)}


@dataclass
class Radar(Sensor):
    """A front radar: the distance and closing speed of the nearest thing in its field of view.

    It casts a fan of rays across its field of view, so any part of a thing inside the cone is
    seen, and a near thing hides a far one. shortcut: one target (the nearest); real radars
    report many targets and a tracker picks the one in the car's path (A4, Part B).
    """

    name: str = "radar"
    period_steps: int = 5  # 20 Hz
    forward: float = 2.25  # front bumper
    fov: float = math.radians(10)  # half-width of the field of view
    max_range: float = 120.0
    rays: int = 21  # one every degree across the 20 degree cone
    distance_noise: float = 0.1  # m
    speed_noise: float = 0.1  # m/s
    fan: list[float] = field(
        default_factory=list, repr=False
    )  # each ray's distance, for the window

    def measure(self, world: World) -> Reading:
        """Return detected (0 or 1), distance and closing_speed (> 0 when the gap shrinks)."""
        x, y, heading = self.mount_pose(world.car)
        edges = edges_in_range(world, (x, y), self.max_range, heading, self.fov)
        self.fan, nearest = [], None
        for i in range(self.rays):
            bearing = heading + self.fov * (2 * i / (self.rays - 1) - 1)
            distance, hit = cast((x, y), bearing, edges, self.max_range)
            self.fan.append(distance)
            if hit is not None and (nearest is None or distance < nearest[0]):
                nearest = (distance, hit, bearing)
        if nearest is None:
            return {"detected": 0.0, "distance": self.max_range, "closing_speed": 0.0}
        distance, thing, bearing = nearest
        car, (vx, vy) = world.car, thing.velocity()
        swing = car.yaw_rate * (
            car.params.rear_axle + self.forward
        )  # the nose moves left in a turn
        rel_x = car.speed * math.cos(car.heading) - swing * math.sin(car.heading) - vx
        rel_y = car.speed * math.sin(car.heading) + swing * math.cos(car.heading) - vy
        closing = rel_x * math.cos(bearing) + rel_y * math.sin(bearing)
        return {
            "detected": 1.0,
            "distance": max(0.0, world.noise.gauss(distance, self.distance_noise)),
            "closing_speed": world.noise.gauss(closing, self.speed_noise),
        }


@dataclass
class SignalCamera(Sensor):
    """A camera that reads the next traffic light or stop sign on the car's route.

    The map tells a real car where to look, so it does not mix up another lane's light.
    shortcut: nothing ever blocks its view; let big things hide a light if training needs it.
    """

    name: str = "signal"
    period_steps: int = 10  # 10 Hz
    max_range: float = 100.0  # m, enough to brake gently from the top speed
    noise: float = 0.3  # m, standard deviation of the distance

    def measure(self, world: World) -> Reading:
        """Return detected (0 or 1), the distance to the stop line, and red (see RED)."""
        signal = world.next_signal()
        color = signal.color(world.time) if signal else None
        distance = signal.along - world.progress if color else self.max_range
        if distance >= self.max_range:
            return {"detected": 0.0, "distance": self.max_range, "red": 0.0}
        distance = max(0.0, world.noise.gauss(distance, self.noise))
        return {"detected": 1.0, "distance": distance, "red": RED[color]}


def default_sensors() -> list[Sensor]:
    """Return the car's standard sensor set (ARCHITECTURE.md, Sensors). The map loader calls it."""
    return [Lidar(), Radar(), Gnss(), Imu(), WheelSpeeds(), SignalCamera()]


@dataclass
class Gnss(Sensor):
    """Satellite positioning: the car's x and y with noise.

    shortcut: independent noise each reading; real GNSS error drifts slowly.
    """

    name: str = "gnss"
    period_steps: int = 10  # 10 Hz
    noise: float = 1.0  # m, a phone-grade receiver

    def measure(self, world: World) -> Reading:
        """Return the car's position with noise."""
        car, gauss = world.car, world.noise.gauss
        return {"x": gauss(car.x, self.noise), "y": gauss(car.y, self.noise)}


@dataclass
class Imu(Sensor):
    """An inertial unit: forward and sideways acceleration, and yaw rate, as the car feels them."""

    name: str = "imu"
    accel_noise: float = 0.05  # m/s^2
    yaw_noise: float = 0.005  # rad/s

    def measure(self, world: World) -> Reading:
        """Return the accelerations and yaw rate with noise; sideways is v x yaw rate."""
        car, gauss = world.car, world.noise.gauss
        return {
            "forward_accel": gauss(car.accel, self.accel_noise),
            "side_accel": gauss(car.speed * car.yaw_rate, self.accel_noise),
            "yaw_rate": gauss(car.yaw_rate, self.yaw_noise),
        }


@dataclass
class WheelSpeeds(Sensor):
    """The speed of each wheel: the outer wheels turn faster in a turn.

    shortcut: front wheels read the same as the rear ones; fine for a kinematic car.
    """

    name: str = "wheels"
    track: float = 1.6  # m between the left and right wheels
    noise: float = 0.05  # m/s

    def measure(self, world: World) -> Reading:
        """Return the four wheel speeds with noise; left turns (yaw rate > 0) speed up the right."""
        car, gauss = world.car, world.noise.gauss
        left = car.speed - car.yaw_rate * self.track / 2
        right = car.speed + car.yaw_rate * self.track / 2
        return {
            "front_left": gauss(left, self.noise),
            "front_right": gauss(right, self.noise),
            "rear_left": gauss(left, self.noise),
            "rear_right": gauss(right, self.noise),
        }
