"""Stály vysoký tón (14 až 22 kHz): rušenie zo zdroja, prevodníka alebo kabeláže.

Nie je to spätná väzba a býva veľmi tichý, preto má vlastný detektor s nízkou
hranicou úrovne. Hlas ani hudba nedržia v tomto pásme presne jednu frekvenciu.
"""

from __future__ import annotations

import numpy as np

from ..config import Thresholds
from ..dsp import Spectrum
from ..events import WARNING, Event

LOW_HZ, HIGH_HZ = 14000.0, 22000.0
EVERY_SECONDS = 0.5
SAME_HZ = 30.0


class WhineDetector:
    def __init__(self, sample_rate: int, thresholds: Thresholds):
        self.t = thresholds
        self.spectrum = Spectrum(16384 if sample_rate <= 50000 else 32768, sample_rate)
        self.high = min(HIGH_HZ, sample_rate / 2 - 500.0)
        self.next_run = 0.0
        self.since: float | None = None
        self.freq: float | None = None
        self.level = -200.0
        self.active = False

    @property
    def size(self) -> int:
        return self.spectrum.size

    def strongest(self, samples: np.ndarray) -> tuple[float, float] | None:
        levels = self.spectrum.levels(samples)
        bin_hz = self.spectrum.bin_hz
        low, high = int(LOW_HZ / bin_hz), int(self.high / bin_hz)
        if high - low < 10:
            return None
        index = low + int(np.argmax(levels[low:high]))
        near, far = int(100 / bin_hz), int(400 / bin_hz)
        around = np.concatenate((levels[index - far : index - near], levels[index + near : index + far]))
        freq, level = self.spectrum.interpolate(levels, index)
        if level < self.t.whine_min_level_dbfs or level - float(np.median(around)) < self.t.whine_prominence_db:
            return None
        return freq, level

    def process(self, samples: np.ndarray, now: float) -> list[Event]:
        if now < self.next_run:
            return []
        self.next_run = now + EVERY_SECONDS
        found = self.strongest(samples)
        if found is None:
            self.since = None
            if self.active:
                self.active = False
                return [Event.tone("whine", WARNING, "Vysoký tón už nepočuť", now, self.freq, active=False)]
            return []

        freq, self.level = found
        if self.since is None or abs(freq - self.freq) > SAME_HZ:
            self.since = now
        self.freq = freq
        if not self.active and now - self.since >= self.t.whine_seconds:
            self.active = True
            return [Event.tone("whine", WARNING, "Rušivý vysoký tón", now, freq)]
        return []
