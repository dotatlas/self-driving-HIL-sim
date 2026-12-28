"""The score of a run (D18): what the learned driver is trained to raise, each rule on its own.

Reaching the goal is worth 100. A hit costs more than a whole route earns, by who gets hurt:
human life first, then damage to our car. Being hit through no fault of our own costs nothing.
"""

from hilsim.world import World

ROUTE_POINTS = 100.0  # for the whole route; half the route earns half
TIME_COST = 0.1  # per second, so crawling is not free
OFF_ROAD_COST = 1.0  # per second off the road
RED_COST = 100.0  # for each stop line driven over on red, a stop sign without a stop too
# shortcut: every vehicle counts as having a person in it, also a parked one; maps do not say.
ENDING_COST = {
    "hit a pedestrian": 300.0,
    "hit a cyclist": 300.0,
    "hit a vehicle": 300.0,
    "hit a building": 200.0,
    "drove on the sidewalk": 200.0,
    "hit an obstacle": 100.0,
    "left the road": 100.0,
    "hit by a pedestrian": 0.0,  # not our driver's fault: see drive.drove_into_us
    "hit by a cyclist": 0.0,
    "hit by a vehicle": 0.0,
    "arrived": 0.0,
    "timeout": 0.0,
    "stopped": 0.0,  # the owner left the run
}


def score_terms(world: World, ending: str | None) -> dict[str, float]:
    """Return the points of each rule so far; their sum is the score. ending is None mid-run."""
    route = max(1.0, world.route.length - world.start_progress)
    # The goal counts as reached from 4 m away, so arriving earns the whole route.
    covered = 1.0 if ending == "arrived" else (world.progress - world.start_progress) / route
    return {
        "route": ROUTE_POINTS * covered,
        "time": -TIME_COST * world.time,
        "off road": -OFF_ROAD_COST * world.off_road_total_s,
        "signals": -RED_COST * world.reds_run,
        "ending": 0.0 if ending is None else -ENDING_COST[ending],
    }


def score(world: World, ending: str | None) -> float:
    """Return the run's score so far. A step's reward is how much this changed in the step."""
    return sum(score_terms(world, ending).values())
