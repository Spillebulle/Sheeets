"""Loudness evened out across the keys (`tools/make_sounds.even_keys`)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from make_sounds import evened_across  # noqa: E402


def test_a_clip_far_off_the_line_across_the_keys_is_brought_to_within_its_room():
    # 0.8.0: a viola's soft layer jumped 8 dB from one key to the next
    pitches = [48, 51, 54, 57, 60, 63, 66]
    loud = [-20.0, -20.5, -12.0, -21.0, -21.5, -22.0, -22.5]
    moved = [a + b for a, b in zip(loud, evened_across(pitches, loud, room=0.5))]
    assert all(abs(b - a) <= 2.0 for a, b in zip(moved, moved[1:]))
    assert moved[2] < -16


def test_a_register_louder_at_one_end_keeps_its_slope_and_a_clip_near_the_line_is_not_moved():
    pitches = [40, 45, 50, 55, 60, 65]
    loud = [-10.0, -12.0, -14.0, -16.0, -18.0, -20.0]
    assert all(abs(by) < 1e-9 for by in evened_across(pitches, loud, room=0.5))


def test_two_clips_are_left_as_they_are():
    assert evened_across([60, 72], [-10.0, -30.0]) == [0.0, 0.0]
