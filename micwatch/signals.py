"""Umelé signály pre testy a demo režim."""

from __future__ import annotations

import numpy as np

RATE = 48000


def _time(seconds: float, rate: int = RATE) -> np.ndarray:
    return np.arange(int(seconds * rate)) / rate


def amplitude(dbfs: float) -> float:
    return 10.0 ** (dbfs / 20.0)


def noise(seconds: float, dbfs: float = -70.0, seed: int = 1, rate: int = RATE) -> np.ndarray:
    return np.random.default_rng(seed).normal(0.0, amplitude(dbfs), int(seconds * rate))


def silence(seconds: float, rate: int = RATE) -> np.ndarray:
    return np.zeros(int(seconds * rate))


def sine(seconds: float, freq: float, dbfs: float = -20.0, rate: int = RATE) -> np.ndarray:
    return amplitude(dbfs) * np.sin(2 * np.pi * freq * _time(seconds, rate))


def feedback(
    seconds: float, freq: float, start_dbfs: float = -55.0, db_per_second: float = 15.0,
    max_dbfs: float = -8.0, rate: int = RATE,
) -> np.ndarray:
    """Narastajúci sínus, ktorý sa nakoniec ustáli, ako pri spätnej väzbe."""
    t = _time(seconds, rate)
    level = np.minimum(start_dbfs + db_per_second * t, max_dbfs)
    return amplitude(level) * np.sin(2 * np.pi * freq * t)


def hum(seconds: float, dbfs: float = -40.0, rate: int = RATE) -> np.ndarray:
    return sine(seconds, 50, dbfs, rate) + sine(seconds, 150, dbfs - 8, rate) + sine(seconds, 250, dbfs - 14, rate)


def crackle(signal: np.ndarray, times: tuple[float, ...], height: float = 0.4, rate: int = RATE) -> np.ndarray:
    out = signal.copy()
    for t in times:
        i = int(t * rate)
        out[i : i + 3] += np.array([height, -height * 0.8, height * 0.3])
    return out


def _resonate(x: np.ndarray, freq: float, width: float, rate: int) -> np.ndarray:
    """Jeden formant ako filter vo frekvenčnej oblasti."""
    f = np.fft.rfftfreq(len(x), 1 / rate)
    return np.fft.irfft(np.fft.rfft(x) / (1 + 1j * (f - freq) / width), len(x))


def _voiced(f0: np.ndarray, rate: int) -> np.ndarray:
    phase = 2 * np.pi * np.cumsum(f0) / rate
    harmonics = int(4000 / f0.max())
    return sum(np.sin(n * phase) / n for n in range(1, harmonics + 1))


def speech(seconds: float, dbfs: float = -20.0, seed: int = 3, rate: int = RATE) -> np.ndarray:
    """Slabiky s kĺzavou výškou hlasu, sykavky a krátke prestávky."""
    rng = np.random.default_rng(seed)
    out = np.zeros(int(seconds * rate))
    position = 0
    while position < len(out):
        length = int(rng.uniform(0.12, 0.3) * rate)
        kind = rng.random()
        t = np.linspace(0, 1, length)
        if kind < 0.7:
            start = rng.uniform(95, 200)
            f0 = start * (1 + rng.uniform(-0.25, 0.25) * t + 0.03 * np.sin(2 * np.pi * 5 * t))
            part = _voiced(f0, rate)
            part = _resonate(part, rng.uniform(300, 800), 90, rate) + 0.5 * _resonate(part, rng.uniform(900, 2200), 120, rate)
        elif kind < 0.85:
            part = np.diff(rng.normal(0, 0.2, length + 1))  # sykavka
        else:
            part = np.zeros(length)
        part = part * np.minimum(1, np.minimum(t, 1 - t) * 8)
        part = part[: len(out) - position]
        out[position : position + len(part)] = part
        position += length
    return out * amplitude(dbfs) / max(float(np.sqrt(np.mean(out**2))), 1e-9) + noise(seconds, -70, seed, rate)[: len(out)]


def singing(seconds: float, notes: tuple[float, ...] = (220, 262, 330, 294), note_seconds: float = 1.2,
            dbfs: float = -18.0, rate: int = RATE) -> np.ndarray:
    """Tóny s vibratom ±50 centov."""
    t = _time(seconds, rate)
    index = (t // note_seconds).astype(int) % len(notes)
    f0 = np.asarray(notes, dtype=float)[index] * 2 ** (0.5 / 12 * np.sin(2 * np.pi * 5.5 * t))
    out = _voiced(f0, rate)
    return out * amplitude(dbfs) / float(np.sqrt(np.mean(out**2))) + noise(seconds, -70, 5, rate)


def music(seconds: float, bpm: float = 120, rate: int = RATE) -> np.ndarray:
    """Doznievajúce akordy, basa a bubny."""
    rng = np.random.default_rng(7)
    out = noise(seconds, -65, 8, rate)
    beat = 60.0 / bpm
    chords = ((220.0, 277.2, 329.6), (196.0, 246.9, 293.7), (174.6, 220.0, 261.6), (164.8, 207.7, 246.9))
    for n in range(int(seconds / beat)):
        start = int(n * beat * rate)
        length = min(int(beat * rate), len(out) - start)
        t = np.arange(length) / rate
        part = 0.12 * np.exp(-60 * t) * rng.normal(0, 1, length)
        part += 0.3 * np.exp(-12 * t) * np.sin(2 * np.pi * (50 + 80 * np.exp(-30 * t)) * t)
        for freq in chords[(n // 4) % len(chords)]:
            part += sum(0.04 / h * np.exp(-4 * t) * np.sin(2 * np.pi * h * freq * t) for h in (1, 2, 3))
        out[start : start + length] += part * np.minimum(1, t * 200)
    return out
