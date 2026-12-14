"""Clipping: niekoľko vzoriek po sebe na maxime."""

from __future__ import annotations

import numpy as np

from ..config import Thresholds
from ..events import ALARM, Event

HOLD_SECONDS = 2.0


class ClippingDetector:
    def __init__(self, thresholds: Thresholds):
        self.t = thresholds
        self.limit = 10.0 ** (thresholds.clip_dbfs / 20.0)
        self.run = 0  # beh pokračuje cez hranicu bloku
        self.until = -1.0
        self.active = False

    def process(self, block: np.ndarray, now: float) -> list[Event]:
        clipped = False
        over = np.abs(block) >= self.limit
        if over.any():
            for value in over:
                self.run = self.run + 1 if value else 0
                clipped = clipped or self.run >= self.t.clip_samples
        else:
            self.run = 0

        if clipped:
            self.until = now + HOLD_SECONDS
            if not self.active:
                self.active = True
                return [Event("clipping", ALARM, "Clipping: vstup je prebudený", now)]
        elif self.active and now > self.until:
            self.active = False
            return [Event("clipping", ALARM, "Clipping už prestal", now, active=False)]
        return []
