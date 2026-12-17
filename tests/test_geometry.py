"""Tests for the 2D geometry helpers and the Path polyline."""

import math

import pytest

from hilsim.geometry import project_on_segment, ray_hit, rect_corners, rects_overlap
from hilsim.path import Path


def test_rect_corners_of_an_unturned_rectangle():
    """A 4 x 2 rectangle at (10, 5) with heading 0 has its corners 2 and 1 away."""
    corners = rect_corners(10, 5, 0, 4, 2)
    assert sorted(corners) == sorted([(12, 6), (8, 6), (8, 4), (12, 4)])


def test_rect_corners_turned_a_quarter():
    """Turned by 90 degrees, the long side points along y."""
    corners = rect_corners(0, 0, math.pi / 2, 4, 2)
    xs = [round(x, 9) for x, _ in corners]
    ys = [round(y, 9) for _, y in corners]
    assert max(xs) == 1 and max(ys) == 2


def test_project_on_segment():
    """A point above the middle of a segment projects to t = 0.5, at its height."""
    t, distance = project_on_segment((5, 3), (0, 0), (10, 0))
    assert t == pytest.approx(0.5) and distance == pytest.approx(3)


def test_project_past_the_end_clamps_to_the_end():
    """A point beyond the end is measured from the end point."""
    t, distance = project_on_segment((13, 4), (0, 0), (10, 0))
    assert t == 1 and distance == pytest.approx(5)


def test_rects_overlap_and_apart():
    """Two boxes that share space overlap; two boxes 1 m apart do not."""
    a = rect_corners(0, 0, 0, 2, 2)
    assert rects_overlap(a, rect_corners(1.5, 0, 0, 2, 2))
    assert not rects_overlap(a, rect_corners(3, 0, 0, 2, 2))


def test_rects_overlap_needs_the_turned_axes():
    """A diamond near a box's corner is apart, though their bounding boxes overlap."""
    box = rect_corners(0, 0, 0, 2, 2)
    diamond = rect_corners(2.3, 2.3, math.pi / 4, 2, 2)
    assert not rects_overlap(box, diamond)


def test_path_length_and_point_at():
    """An L-shaped path is 20 m long; 15 m along it is halfway up the second leg."""
    path = Path([(0, 0), (10, 0), (10, 10)])
    assert path.length == pytest.approx(20)
    x, y, heading = path.at(15)
    assert (x, y) == pytest.approx((10, 5)) and heading == pytest.approx(math.pi / 2)


def test_path_at_clamps_to_its_ends():
    """Distances before the start or past the end give the end points."""
    path = Path([(0, 0), (10, 0)])
    assert path.at(-5)[:2] == pytest.approx((0, 0))
    assert path.at(50)[:2] == pytest.approx((10, 0))


def test_path_project():
    """A point beside the second leg projects onto it, with its sideways distance."""
    path = Path([(0, 0), (10, 0), (10, 10)])
    along, sideways = path.project((12, 4))
    assert along == pytest.approx(14) and sideways == pytest.approx(2)


def test_ray_hits_a_segment_ahead():
    """A ray along +x from the origin meets a vertical segment at x = 5 after 5 m."""
    assert ray_hit((0, 0), 0.0, (5, -1), (5, 1)) == pytest.approx(5)


def test_ray_misses_segments_behind_or_beside():
    """A segment behind the ray or off to its side is not hit."""
    assert ray_hit((0, 0), 0.0, (-5, -1), (-5, 1)) is None
    assert ray_hit((0, 0), 0.0, (5, 2), (5, 4)) is None


def test_a_straight_piece_ends_its_length_ahead_with_two_points():
    """A piece with no curl is a straight: only its two ends are kept."""
    path = Path.from_pieces(1, 2, math.pi / 2, [(10, 0, 0)])
    assert path.points[0] == (1, 2) and len(path.points) == 2
    assert math.dist(path.points[-1], (1, 12)) < 1e-9


def test_a_quarter_turn_ends_at_radius_radius_and_stays_on_the_circle():
    """Curl 1/R over a quarter circle turns left 90 degrees; every kept point is on the arc."""
    radius = 30
    path = Path.from_pieces(0, 0, 0, [(math.pi * radius / 2, 1 / radius, 1 / radius)])
    assert math.dist(path.points[-1], (radius, radius)) < 0.01
    assert all(abs(math.dist(p, (0, radius)) - radius) < 0.01 for p in path.points)
    assert 10 < len(path.points) < 40  # smooth, but not a point every few cm
    right = Path.from_pieces(0, 0, 0, [(math.pi * radius / 2, -1 / radius, -1 / radius)])
    assert math.dist(right.points[-1], (radius, -radius)) < 0.01


def test_a_spiral_turns_by_its_average_curl_times_its_length():
    """A curl that changes evenly from 0 to k over L turns the heading by k * L / 2."""
    path = Path.from_pieces(0, 0, 0, [(20, 0, -0.05), (100, 0, 0)])
    (ax, ay), (bx, by) = path.points[-2], path.points[-1]
    assert abs(math.atan2(by - ay, bx - ax) - (-0.05 * 20 / 2)) < 1e-3


def test_until_cuts_a_path_at_a_distance_along_it():
    """until(d) keeps the path's start and ends exactly d along it."""
    path = Path([(0, 0), (10, 0), (10, 10)]).until(15)
    assert path.points == [(0, 0), (10, 0), (10.0, 5.0)] and path.length == 15


def test_offset_moves_a_path_sideways_left_positive():
    """A straight moves by the offset; a bend's offset stays on a circle R minus the offset."""
    assert Path([(0, 0), (10, 0)]).offset(-1.75).points == [(0, -1.75), (10, -1.75)]
    bend = Path.from_pieces(0, 0, 0, [(math.pi * 30 / 2, 1 / 30, 1 / 30)])
    outside = bend.offset(-1.75)  # right of a left turn: the outside of the bend
    assert all(abs(math.dist(p, (0, 30)) - 31.75) < 0.01 for p in outside.points)


def test_locate_gives_the_sideways_distance_positive_to_the_left():
    """A point left of an eastward path is +, right of it is -."""
    path = Path([(0, 0), (10, 0)])
    assert path.locate((5, 2)) == pytest.approx((5, 2))
    assert path.locate((5, -2)) == pytest.approx((5, -2))
