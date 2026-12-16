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
