"""Detekcia pískania: úzky vrchol, ktorý drží frekvenciu a neslabne.

Hlas a hudba sa po frekvenciách hýbu a majú rad harmonických, spätná väzba je
takmer čistý tón na jednom mieste. Dlhý držaný tón sa od nej odlíši len rastom
úrovne, preto bez rastu skončí najviac ako „zvoní“.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..config import Thresholds
from ..dsp import Spectrum
from ..events import ALARM, WARNING, Event

MAX_PEAKS = 32
FAMILY_PROMINENCE_DB = 9.0  # slabšie vrcholy sa rátajú len do harmonického radu
FAMILY_RANGE_DB = 30.0
DOMINANCE_DB = 15.0  # o toľko smie byť tón slabší ako najsilnejší vrchol
DIP_DB = 6.0  # feedback neklesá; väčší pokles znamená nový tón
GAP_SECONDS = 0.05  # krátky výpadok vrcholu stopu neukončí
END_SECONDS = 1.0


@dataclass
class Peak:
    freq: float
    level: float
    prominence: float
    harmonic: bool = False


@dataclass
class Track:
    start: float
    last: float
    freqs: list[float] = field(default_factory=list)
    levels: list[float] = field(default_factory=list)
    times: list[float] = field(default_factory=list)
    harmonic: list[bool] = field(default_factory=list)
    reported: str | None = None
    mains: bool = False  # raz rozpoznaný brum ostáva brumom až do konca stopy
    # najnižšia úroveň po naplnení okna FFT, od nej sa meria rast
    baseline: float | None = None

    @property
    def freq(self) -> float:
        return float(np.median(self.freqs[-15:]))


class FeedbackDetector:
    def __init__(self, sample_rate: int, thresholds: Thresholds):
        self.t = thresholds
        size = 8192 if sample_rate <= 50000 else 16384
        self.spectrum = Spectrum(size, sample_rate)
        self.window_seconds = size / sample_rate
        self.tracks: list[Track] = []
        self.mains_level = -200.0  # úroveň na 50 Hz v poslednom spektre

    @property
    def size(self) -> int:
        return self.spectrum.size

    def ringing(self) -> list[dict]:
        """Práve hlásené tóny, pre UI."""
        return [
            {"freq": round(t.freq, 1), "kind": t.reported, "level": round(t.levels[-1], 1)}
            for t in self.tracks
            if t.reported
        ]

    def peaks(self, samples: np.ndarray) -> list[Peak]:
        levels = self.spectrum.levels(samples)
        bin_hz = self.spectrum.bin_hz
        center = int(round(50.0 / bin_hz))
        self.mains_level = float(levels[center - 1 : center + 2].max())
        low = max(2, int(self.t.fb_min_hz / bin_hz))
        high = min(len(levels) - 2, int(self.t.fb_max_hz / bin_hz))
        mid = levels[low:high]
        is_max = (mid > levels[low - 1 : high - 1]) & (mid >= levels[low + 1 : high + 1])
        candidates = np.nonzero(is_max & (mid > self.t.fb_min_level_dbfs))[0] + low
        strongest = float(levels[candidates].max()) if candidates.size else 0.0
        # vrcholy hlboko pod najsilnejším nič nemenia a len by stáli výkon
        candidates = candidates[levels[candidates] > strongest - FAMILY_RANGE_DB]
        if candidates.size > MAX_PEAKS:
            candidates = candidates[np.argsort(levels[candidates])[-MAX_PEAKS:]]

        found = []
        for index in candidates:
            # okolie ±1/3 oktávy, aspoň ±20 binov, bez samotného vrcholu
            half = max(20, int(index * 0.26))
            left = levels[max(1, index - half) : max(1, index - 3)]
            right = levels[index + 4 : index + half + 1]
            around = np.concatenate((left, right))
            if around.size == 0:
                continue
            prominence = float(levels[index] - np.median(around))
            if prominence < min(FAMILY_PROMINENCE_DB, self.t.fb_prominence_db):
                continue
            freq, level = self.spectrum.interpolate(levels, int(index))
            found.append(Peak(freq, level, prominence))
        self._mark_harmonics(found)
        return [p for p in found if p.prominence >= self.t.fb_prominence_db and p.level >= strongest - DOMINANCE_DB]

    def _mark_harmonics(self, peaks: list[Peak]) -> None:
        """Vrchol patrí do harmonického radu, ak k nemu sedia aspoň dva ďalšie."""
        if len(peaks) < 3:
            return
        freqs = np.array([p.freq for p in peaks])
        f0 = (freqs[:, None] / (1.0, 2.0, 3.0)).ravel()
        f0 = f0[f0 >= 70.0][:, None]
        n = np.rint(freqs / f0)
        tolerance = np.maximum(self.spectrum.bin_hz, 0.006 * freqs)
        match = (n >= 1) & (n <= 12) & (np.abs(freqs - n * f0) <= tolerance)
        member = match[match.sum(axis=1) >= 3].any(axis=0)
        for peak, harmonic in zip(peaks, member):
            peak.harmonic = bool(harmonic)

    def process(self, samples: np.ndarray, now: float) -> list[Event]:
        """`samples` je posledných `size` vzoriek, `now` čas ich konca."""
        events: list[Event] = []
        bin_hz = self.spectrum.bin_hz
        free = list(self.tracks)
        peaks = sorted(self.peaks(samples), key=lambda p: -p.level)
        matched: list[tuple[Track, Peak]] = []

        for peak in peaks:
            tolerance = max(1.2 * bin_hz, 0.004 * peak.freq)
            best = min(free, key=lambda t: abs(t.freqs[-1] - peak.freq), default=None)
            if best is not None and abs(best.freqs[-1] - peak.freq) <= tolerance:
                free.remove(best)
            else:
                best = Track(start=now, last=now)
                self.tracks.append(best)
            if best.reported is None and best.levels and peak.level < max(best.levels) - DIP_DB:
                best.start, best.baseline, best.mains = now, None, False
                best.freqs, best.levels, best.times, best.harmonic = [], [], [], []
            best.last = now
            best.harmonic.append(peak.harmonic)
            best.freqs.append(peak.freq)
            best.levels.append(peak.level)
            best.times.append(now)
            # stačí história na meranie sklonu a stability
            del best.freqs[:-100], best.levels[:-100], best.times[:-100], best.harmonic[:-100]
            matched.append((best, peak))

        for track, peak in matched:
            event = self._judge(track, peak, now)
            if event:
                events.append(event)

        for track in list(self.tracks):
            limit = END_SECONDS if track.reported else GAP_SECONDS
            if now - track.last > limit:
                if track.reported:
                    events.append(Event.tone(track.reported, WARNING, "Tón skončil", now, track.freq, active=False))
                self.tracks.remove(track)
        return events

    def _judge(self, track: Track, peak: Peak, now: float) -> Event | None:
        age = now - track.start
        if track.reported is None and self._is_mains(peak.freq) and self.mains_level > peak.level - 15.0:
            track.mains = True
        if track.mains:
            return None  # hlási ho detektor brumu
        if age < self.window_seconds:
            return None
        track.baseline = peak.level if track.baseline is None else min(track.baseline, peak.level)
        if age < self.t.fb_ring_seconds or track.reported == "feedback":
            return None

        times = np.asarray(track.times)
        recent = times >= now - self.t.fb_ring_seconds
        freqs = np.asarray(track.freqs)[recent]
        if freqs.size < 5 or np.ptp(freqs) > 2.0 * self.spectrum.bin_hz or np.std(freqs) > 0.35 * self.spectrum.bin_hz:
            return None
        slope = np.polyfit(times[recent] - now, np.asarray(track.levels)[recent], 1)[0]
        if slope < -6.0:  # doznievajúci tón (klavír, gitara)
            return None

        growth = peak.level - track.baseline
        grew = growth >= self.t.fb_alarm_growth_db
        hot = peak.level >= self.t.fb_hot_level_dbfs
        harmonic = np.mean(track.harmonic[-25:]) > 0.3
        if harmonic and not hot:
            return None  # hlas alebo nástroj
        if not grew and self._is_mains(peak.freq):
            return None  # brum rieši vlastný detektor

        if age >= self.t.fb_alarm_seconds and (hot or grew):
            track.reported = "feedback"
            return Event.tone("feedback", ALARM, "Píska", now, track.freq)
        if track.reported is None:
            track.reported = "ringing"
            return Event.tone("ringing", WARNING, "Zvoní", now, track.freq)
        return None

    @staticmethod
    def _is_mains(freq: float) -> bool:
        return freq <= 460.0 and abs(freq - 50.0 * round(freq / 50.0)) <= 2.0
