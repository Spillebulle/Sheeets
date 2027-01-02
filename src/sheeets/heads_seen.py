"""Whether a note of the reading has a head of this page where it stands.

Where the second reading has every note of a bar but one, either it missed
that one or the first reading took something else for a head: a whole bar's
rest or the digit of a rest's count for a whole note, a p under the staff for a half
note.  The rule that such a bar is right (`two_engines._only_less`) had been held
against engraved parts, where no such thing happens; on real paper 4 of the 27
bars a musician looked at had a note nobody printed (2027-01-02).

The page says which.  Its own heads are all drawn alike, so the ink at the
note's box is held against the page's surest heads of the same value
(normalised correlation, as `repeat_ink` and `hole_rests` do for other signs).
Of 49 such notes on 56 scans, all looked at, the printed heads had 0.49 to 0.98, a p taken for a
half note -0.01, 0.14 and 0.16, a rest 0.51, and the digit of a count 0.04.  Under LIKE, or with no head boxed
there at all, nothing is vouched for and the question stays."""

from __future__ import annotations

from fractions import Fraction
from typing import Mapping, Sequence

import numpy as np

from . import repeat_ink, witness

LIKE = 0.6          # the least likeness of a head to the page's own that vouches for it
SURE = 0.9          # the confidence of a head used as a model
MODELS = 40         # how many of them are tried
BEST = 5            # and how many of the best answers are taken together
MARGIN = 0.3        # staff spaces round the box


class Heads:
    """The pages of one reading, each asked only when a bar of it is."""

    def __init__(self, tree, spans: Sequence, pages: Mapping[int, tuple[dict, np.ndarray]]):
        self.tree, self.spans, self.pages = tree, list(spans), pages
        self._bars: dict | None = None
        self._models: dict[tuple[int, str], list[tuple[dict, np.ndarray]]] = {}

    def _bar(self, part: str, staff: int, measure: int):
        if self._bars is None:
            from . import staff_text

            order = [(part.get("id"), number) for part, number in witness._staves(self.tree)]
            self._bars = {}
            for span in self.spans:
                if span.page not in self.pages:
                    continue
                for bar in staff_text.bars_of(self.tree, span, self.pages[span.page][0]):
                    if bar.measure is not None and bar.box and bar.row < len(order):
                        self._bars.setdefault((*order[bar.row], bar.measure), (bar, span.page))
        return self._bars.get((part, staff, measure))

    def _of_page(self, page: int, name: str) -> list[tuple[dict, np.ndarray]]:
        key = (page, name)
        if key not in self._models:
            reading, gray = self.pages[page]
            sure = [t for t in repeat_ink._tokens(reading)
                    if "box" in t and witness._detected(t) == name and witness._confidence(t) > SURE
                    and witness._real(t) >= SURE]
            out = []
            for token in sorted(sure, key=witness._confidence, reverse=True)[:MODELS]:
                x0, y0, x1, y1 = (int(round(v)) for v in token["box"])
                crop = gray[max(y0, 0):y1, max(x0, 0):x1]
                if min(crop.shape) >= 4 and crop.std() > 1:
                    out.append((token, crop))
            self._models[key] = out
        return self._models[key]

    def like(self, part: str, staff: int, measure: int, onset: Fraction) -> float | None:
        """How like the page's heads the least like of the heads at `onset` is;
        None where none is boxed there, or the page has no other of its value."""
        found = self._bar(part, staff, measure)
        if found is None:
            return None
        bar, page = found
        gray = self.pages[page][1]
        room = MARGIN * (bar.box[3] - bar.box[1]) / 4
        here = [t for t in bar.tokens if "box" in t and t.get("onset") is not None
                and witness._detected(t).startswith("note_") and witness._real(t) >= witness.REAL
                and abs(float(t["onset"]) - float(onset)) < 0.04]
        each = []
        for token in here:
            x0, y0, x1, y1 = token["box"]
            region = gray[max(0, int(y0 - room)):int(y1 + room), max(0, int(x0 - room)):int(x1 + room)]
            answers = []
            for other, crop in self._of_page(page, witness._detected(token)):
                if other is token or crop.shape[0] > region.shape[0] or crop.shape[1] > region.shape[1]:
                    continue
                at = repeat_ink.correlation(region, crop)
                if at is not None:
                    answers.append(float(at.max()))
            if not answers:
                return None
            each.append(float(np.mean(sorted(answers)[-BEST:])))
        return min(each) if each else None

    def vouch(self, part: str, staff: int, measure: int, onset: Fraction) -> bool:
        like = self.like(part, staff, measure, onset)
        return like is not None and like >= LIKE
