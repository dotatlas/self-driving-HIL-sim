"""Tests for the pacer: playback speed, leftover time, stalls and pause (D10)."""

import math

from hilsim.pacing import MAX_FRAME_S, Pacer

FRAME = 1 / 60


def run_frames(pacer: Pacer, frames: int) -> list[int]:
    """Return the ticks the pacer gives for a number of 60 fps frames."""
    return [pacer.ticks_for(FRAME) for _ in range(frames)]


def test_real_time_runs_100_ticks_a_second_in_1_or_2_per_frame():
    """At 1x, 60 frames of 16.7 ms run 100 ticks, never 0 or 3 in one frame."""
    ticks = run_frames(Pacer(), 60)
    assert abs(sum(ticks) - 100) <= 1 and set(ticks) <= {1, 2}


def test_quarter_speed_runs_25_ticks_a_second():
    """At 0.25x most frames run no tick, and the leftover adds up to 25 a second."""
    assert abs(sum(run_frames(Pacer(speed=0.25), 60)) - 25) <= 1


def test_a_stall_runs_at_most_one_capped_frame():
    """After a 2 s stall only MAX_FRAME_S x speed is run, at 1x and at 8x."""
    for speed in (1.0, 8.0):
        assert Pacer(speed=speed).ticks_for(2.0) == round(MAX_FRAME_S * speed / 0.01)


def test_pause_runs_nothing_and_never_catches_up():
    """Paused: 0 ticks. Unpaused: the next frame runs 1 or 2 ticks, not the paused second."""
    pacer = Pacer()
    pacer.toggle_pause()
    assert pacer.ticks_for(1.0) == 0
    pacer.toggle_pause()
    assert pacer.ticks_for(FRAME) in (1, 2)


def test_speeds_step_up_and_down_and_report_actual_speed():
    """+ and - walk the speed list, and the actual speed follows what was run."""
    pacer = Pacer()
    pacer.faster()
    assert pacer.speed == 2.0
    run_frames(pacer, 120)
    assert math.isclose(pacer.actual_speed, 2.0, rel_tol=0.05)
    pacer.slower()
    pacer.slower()
    assert pacer.speed == 0.5
