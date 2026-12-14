"""Praskanie: osamelé krátke skoky vo vlne.

Skok sa porovnáva s okolím (20 ms na každú stranu). Sykavky, výbušné spoluhlásky
a hlasivkové pulzy majú vo svojom okolí podobne veľké zmeny, porucha kontaktu nie.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from ..config import Thresholds
from ..events import WARNING, Event

QUIET_SECONDS = 10.0


class CrackleDetector:
    def __init__(self, sample_rate: int, thresholds: Thresholds):
        self.t = thresholds
        self.margin = int(sample_rate * 0.020)
        self.max_width = int(sample_rate * 0.002)
        self.join = int(sample_rate * 0.001)
        self.hits: deque[float] = deque()
        self.total = 0
        self.active = False

    def count(self, segment: np.ndarray) -> int:
        """Počet prasknutí v strede `segment` (bez okrajov o šírke margin)."""
        step = np.abs(np.diff(segment))
        start, end = self.margin, len(step) - self.margin
        loud = np.nonzero(step[start:end] > self.t.crackle_min_step)[0] + start
        found = 0
        done_until = -1
        for index in loud:
            if index <= done_until:
                continue
            # zoskupenie blízkych skokov do jednej udalosti
            stop = index
            for other in loud[loud > index]:
                if other - stop > self.join:
                    break
                stop = other
            done_until = stop
            cluster = step[index : stop + 1]
            height = float(cluster.max())
            # do šírky sa rátajú len podstatné skoky, nie ich dozvuk
            strong = np.nonzero(cluster >= height * 0.5)[0]
            if strong[-1] - strong[0] > self.max_width:
                continue
            around = np.concatenate(
                (step[max(0, index - self.margin) : max(0, index - self.join)], step[stop + self.join : stop + self.margin])
            )
            if around.size and height >= self.t.crackle_ratio * max(float(np.percentile(around, 99)), 1e-4):
                found += 1
        return found

    def process(self, segment: np.ndarray, now: float) -> list[Event]:
        found = self.count(segment)
        self.total += found
        self.hits.extend([now] * found)
        while self.hits and now - self.hits[0] > self.t.crackle_window_seconds:
            self.hits.popleft()

        if not self.active and len(self.hits) >= self.t.crackle_count:
            self.active = True
            return [Event("crackle", WARNING, "Praská: skontroluj kábel a konektor", now)]
        if self.active and (not self.hits or now - self.hits[-1] > QUIET_SECONDS):
            self.active = False
            return [Event("crackle", WARNING, "Praskanie už prestalo", now, active=False)]
        return []
