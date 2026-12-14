"""Brum 50 Hz a jeho harmonické (zem, kábel).

Potrebuje dlhšie okno ako pískanie, aby rozlíšil 50 Hz od okolitých frekvencií.
"""

from __future__ import annotations

import numpy as np

from ..config import Thresholds
from ..dsp import Spectrum
from ..events import WARNING, Event

HARMONICS = (50.0, 100.0, 150.0, 200.0, 250.0)
EVERY_SECONDS = 0.5


class HumDetector:
    def __init__(self, sample_rate: int, thresholds: Thresholds):
        self.t = thresholds
        size = 32768 if sample_rate <= 50000 else 65536
        self.spectrum = Spectrum(size, sample_rate)
        self.next_run = 0.0
        self.since: float | None = None
        self.found: list[float] = []
        self.active = False

    @property
    def size(self) -> int:
        return self.spectrum.size

    def harmonics(self, samples: np.ndarray) -> list[float]:
        levels = self.spectrum.levels(samples)
        bin_hz = self.spectrum.bin_hz
        found = []
        for freq in HARMONICS:
            center = int(round(freq / bin_hz))
            window = levels[center - 2 : center + 3]
            index = center - 2 + int(np.argmax(window))
            near, far = int(10 / bin_hz), int(25 / bin_hz)
            around = np.concatenate((levels[max(1, index - far) : max(1, index - near)], levels[index + near : index + far]))
            exact, level = self.spectrum.interpolate(levels, index)
            if (
                abs(exact - freq) <= 1.2
                and level >= self.t.hum_min_level_dbfs
                and level - float(np.median(around)) >= self.t.hum_prominence_db
            ):
                found.append(freq)
        return found

    def process(self, samples: np.ndarray, now: float) -> list[Event]:
        if now < self.next_run:
            return []
        self.next_run = now + EVERY_SECONDS
        self.found = self.harmonics(samples)
        # musí byť prítomná nepárna harmonická, inak to môže byť aj hlas na 100 Hz
        present = len(self.found) >= 2 and (50.0 in self.found or 150.0 in self.found)
        self.since = (self.since or now) if present else None

        if not self.active and self.since is not None and now - self.since >= self.t.hum_seconds:
            self.active = True
            listed = ", ".join(f"{f:.0f}" for f in self.found)
            return [Event("hum", WARNING, f"Brum zo siete ({listed} Hz): skontroluj kábel a zem", now)]
        if self.active and not present:
            self.active = False
            return [Event("hum", WARNING, "Brum už nepočuť", now, active=False)]
        return []
