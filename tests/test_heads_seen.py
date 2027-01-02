"""A note of the reading held against the page's own heads."""

from types import SimpleNamespace

import numpy as np

from sheeets import heads_seen


def _token(name, x, onset, sure=0.95):
    return {"cls": {"v": name}, "det": {"class": name}, "box": [x, 40, x + 13, 50], "onset": onset, "sure": sure}


def _page(kinds):
    """A white page with a head (an ellipse) or another shape (a cross of two strokes) every 60 px."""
    gray = np.full((100, 60 * len(kinds) + 60), 255.0)
    y, x = np.mgrid[0:10, 0:13]
    head = ((x - 6) / 6.5) ** 2 + ((y - 4.5) / 5) ** 2 <= 1
    other = (abs(x - 2) <= 1) | (abs(y - 1) <= 0)
    for k, kind in enumerate(kinds):
        at = gray[40:50, 30 + 60 * k:43 + 60 * k]
        at[head if kind == "head" else other] = 0
    return gray


def test_a_shape_that_is_no_head_of_the_page_vouches_for_nothing(monkeypatch):
    kinds = ["head"] * 6 + ["letter"]
    tokens = [_token("note_quarter", 30 + 60 * k, k, 0.95 if kind == "head" else 0.7) for k, kind in enumerate(kinds)]
    monkeypatch.setattr(heads_seen.witness, "_detected", lambda t: t["det"]["class"])
    monkeypatch.setattr(heads_seen.witness, "_confidence", lambda t: t["sure"])
    monkeypatch.setattr(heads_seen.witness, "_real", lambda t: 1.0)
    monkeypatch.setattr(heads_seen.repeat_ink, "_tokens", lambda reading: tokens)
    heads = heads_seen.Heads(None, [], {1: ({}, _page(kinds))})
    heads._bars = {("P1", 1, 3): (SimpleNamespace(box=[0, 30, 480, 70], tokens=tokens), 1)}
    assert heads.vouch("P1", 1, 3, 2) and heads.like("P1", 1, 3, 2) > 0.95
    assert not heads.vouch("P1", 1, 3, 6)
    assert not heads.vouch("P1", 1, 3, 9)      # nothing is boxed there
    assert not heads.vouch("P1", 1, 4, 2)      # nor is the bar known
