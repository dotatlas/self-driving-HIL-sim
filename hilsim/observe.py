"""What a learned planner sees (D17): 392 numbers from -1 to 1, all relative to the car.

Nothing here is a map position, so what is learned on one road works on every road.
"""

from hilsim.car import CarParams, clamp
from hilsim.estimate import Estimate
from hilsim.path import Path
from hilsim.world import DT

ROUTE_AHEAD_M = (3, 6, 10, 15, 20, 30, 40, 55, 75, 100, 130, 160)  # close together near the car
MAX_CLOSING = 40.0  # m/s, two cars at top speed head-on
MAX_ACCEL = 8.0  # m/s^2, full brake
MAX_YAW_RATE = 1.0  # rad/s


class Observer:
    """Turns the estimate, the route and the sensors into the network's input.

    It remembers the last two lidar scans, because how fast each distance changes is an input.
    """

    def __init__(self, route: Path, params: CarParams) -> None:
        """Start with no scan seen yet."""
        self.route = route
        self.params = params
        self.scan: tuple[float, ...] = ()
        self.scan_step = 0  # when it was measured
        self.changes: list[float] = []  # m/s for each beam, + when the gap grows

    def observe(self, estimate: Estimate, sensors: list) -> list[float]:
        """Return the 392 inputs for the latest readings."""
        by_name = {sensor.name: sensor for sensor in sensors}
        numbers = self.route_ahead(estimate)
        numbers += self.lidar(by_name["lidar"])
        radar = by_name["radar"]
        numbers.append(radar.reading["distance"] / radar.max_range)
        numbers.append(radar.reading["closing_speed"] / MAX_CLOSING)
        signal = by_name["signal"]  # the next traffic light or stop sign
        numbers.append(signal.reading["distance"] / signal.max_range)
        numbers.append(signal.reading["red"])
        numbers.append(estimate.speed / self.params.top_speed)
        numbers.append(estimate.steer / self.params.max_steer)
        numbers.append(estimate.accel / MAX_ACCEL)
        numbers.append(estimate.yaw_rate / MAX_YAW_RATE)
        return [clamp(number, -1.0, 1.0) for number in numbers]

    def route_ahead(self, estimate: Estimate) -> list[float]:
        """Return ahead, left of each route point; past the goal they stay on the goal."""
        along, _ = self.route.project((estimate.x, estimate.y))
        numbers = []
        for distance in ROUTE_AHEAD_M:
            x, y, _ = self.route.at(along + distance)
            ahead, left = estimate.to_car(x, y)
            numbers += [ahead / ROUTE_AHEAD_M[-1], left / ROUTE_AHEAD_M[-1]]
        return numbers

    def lidar(self, lidar) -> list[float]:
        """Return each beam's distance, then how fast each one changed since the scan before."""
        scan = lidar.reading["distances"]
        if not self.scan:  # the first scan has nothing to compare with
            self.changes = [0.0] * len(scan)
        elif lidar.last_step > self.scan_step:
            seconds = (lidar.last_step - self.scan_step) * DT
            self.changes = [(new - old) / seconds for new, old in zip(scan, self.scan, strict=True)]
        self.scan, self.scan_step = scan, lidar.last_step
        return [d / lidar.max_range for d in scan] + [c / MAX_CLOSING for c in self.changes]
