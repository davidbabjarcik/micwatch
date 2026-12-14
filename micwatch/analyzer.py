"""Analýza jedného kanála: drží históriu vzoriek a púšťa detektory po 20 ms."""

from __future__ import annotations

import numpy as np

from .config import ChannelConfig, Thresholds
from .detect.clipping import ClippingDetector
from .detect.crackle import CrackleDetector
from .detect.dropout import DropoutDetector, learn_floor
from .detect.feedback import FeedbackDetector
from .detect.hum import HumDetector
from .detect.whine import WhineDetector
from .dsp import peak_dbfs, rms_dbfs
from .events import INFO, WARNING, Event
from .mictest import MicTest

HOP_SECONDS = 0.020
LEARN_SECONDS = 5.0


class ChannelAnalyzer:
    def __init__(self, sample_rate: int, thresholds: Thresholds, channel: ChannelConfig):
        self.sample_rate = sample_rate
        self.t = thresholds
        self.channel = channel
        self.hop = int(round(sample_rate * HOP_SECONDS))
        self.feedback = FeedbackDetector(sample_rate, thresholds)
        self.dropout = DropoutDetector(thresholds, channel)
        self.clipping = ClippingDetector(thresholds)
        self.crackle = CrackleDetector(sample_rate, thresholds)
        self.hum = HumDetector(sample_rate, thresholds)
        self.whine = WhineDetector(sample_rate, thresholds)
        self.crosstalk: str | None = None  # z ktorého kanála presakuje, nastavuje DeviceSession
        self.history = np.zeros(max(self.hum.size, self.feedback.size))
        self.pending = np.zeros(0)
        self.samples_seen = 0
        self.skip_crackle_until = 0
        self.peak = -200.0
        self.rms = -200.0
        self.mic_test: MicTest | None = None
        self.learning: list[float] | None = None

    @property
    def now(self) -> float:
        return self.samples_seen / self.sample_rate

    def mark_discontinuity(self) -> None:
        """Po stratených blokoch je vo vlne skok, ktorý nie je chybou mikrofónu."""
        self.skip_crackle_until = self.samples_seen + len(self.pending) + 3 * self.hop

    def start_test(self) -> None:
        self.mic_test = MicTest(self.t, self.channel.reference)

    def learn_noise(self) -> None:
        self.learning = []

    def state(self) -> str:
        kinds = {t["kind"] for t in self.feedback.ringing()}
        if "feedback" in kinds:
            return "feedback"
        if self.dropout.state:
            return self.dropout.state
        if self.clipping.active:
            return "clipping"
        if "ringing" in kinds:
            return "ringing"
        if self.crackle.active:
            return "crackle"
        if self.crosstalk:
            return "crosstalk"
        if self.hum.active:
            return "hum"
        if self.whine.active:
            return "whine"
        return "ok"

    def feed(self, samples: np.ndarray) -> list[Event]:
        self.pending = np.concatenate((self.pending, np.asarray(samples, dtype=np.float64)))
        events: list[Event] = []
        offset = 0
        while len(self.pending) - offset >= self.hop:
            events += self._step(self.pending[offset : offset + self.hop])
            offset += self.hop
        self.pending = self.pending[offset:]
        return events

    def _step(self, block: np.ndarray) -> list[Event]:
        hop = self.hop
        self.history[:-hop] = self.history[hop:]
        self.history[-hop:] = block
        self.samples_seen += hop
        now = self.now
        self.peak = peak_dbfs(block)
        self.rms = rms_dbfs(block)

        events = self.dropout.process(self.peak, self.rms, now)
        clip_events = self.clipping.process(block, now)
        events += clip_events

        crackles = 0
        if self.samples_seen > self.skip_crackle_until:
            # vyhodnocuje sa predposledný blok, aby mal okolie z oboch strán
            segment = self.history[-(hop + 2 * self.crackle.margin + 1) :]
            before = self.crackle.total
            events += self.crackle.process(segment, now)
            crackles = self.crackle.total - before

        if self.samples_seen >= self.feedback.size:
            events += self.feedback.process(self.history[-self.feedback.size :], now)
        if self.samples_seen >= self.hum.size:
            events += self.hum.process(self.history[-self.hum.size :], now)
        if self.samples_seen >= self.whine.size:
            events += self.whine.process(self.history[-self.whine.size :], now)

        if self.learning is not None:
            self.learning.append(self.rms)
            if len(self.learning) * HOP_SECONDS >= LEARN_SECONDS:
                events.append(self._finish_learning(now))
        if self.mic_test is not None:
            events += self._step_test(now, crackles)
        return events

    def _finish_learning(self, now: float) -> Event:
        floor = learn_floor(self.learning or [])
        self.learning = None
        if floor is None:
            return Event("noise", INFO, "Šum sa nedá naučiť, na vstupe nie je signál", now)
        self.channel.noise_floor_dbfs = floor
        return Event("noise", INFO, f"Šumový prah naučený: {floor:.0f} dBFS", now)

    def _step_test(self, now: float, crackles: int) -> list[Event]:
        test = self.mic_test
        test.add(HOP_SECONDS, self.rms, self.peak, self.clipping.active, crackles, bool(self._hum_now(test)))
        if not test.result:
            return []
        self.mic_test = None
        result = test.result
        if result["ok"]:
            self.channel.reference = {"noise": result["noise"], "speech": result["speech"]}
            self.channel.noise_floor_dbfs = result["noise"] if result["noise"] > -120 else None
            return [Event("test", INFO, "Test: mikrofón je v poriadku", now)]
        return [Event("test", WARNING, "Test: " + " ".join(result["problems"]), now)]

    def _hum_now(self, test: MicTest) -> bool:
        # okno brumu je dlhé, preto sa počíta až keď je celé v tichej časti testu
        if test.phase != "silence" or test.elapsed < self.hum.size / self.sample_rate:
            return False
        found = self.hum.found
        return len(found) >= 2 and (50.0 in found or 150.0 in found)
