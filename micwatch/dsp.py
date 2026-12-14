"""Spoločné výpočty."""

from __future__ import annotations

import numpy as np

# stredné frekvencie 31-pásmového EQ podľa ISO 266
ISO_BANDS = (
    20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800,
    1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000,
)


def iso_band(freq: float) -> float:
    """Najbližšie pásmo EQ; vzdialenosť sa meria logaritmicky (v oktávach)."""
    return min(ISO_BANDS, key=lambda band: abs(np.log2(freq / band)))


def band_label(band: float) -> str:
    if band >= 1000:
        return f"{band / 1000:g}".replace(".", ",") + " kHz"
    return f"{band:g}".replace(".", ",") + " Hz"


def db(value: float) -> float:
    return float(20.0 * np.log10(max(value, 1e-10)))


def rms_dbfs(block: np.ndarray) -> float:
    return db(float(np.sqrt(np.mean(np.square(block, dtype=np.float64))))) if block.size else -200.0


def peak_dbfs(block: np.ndarray) -> float:
    return db(float(np.max(np.abs(block)))) if block.size else -200.0


class Spectrum:
    """Spektrum s Hannovým oknom; sínus na plnom rozsahu má 0 dB."""

    def __init__(self, size: int, sample_rate: int):
        self.size = size
        self.bin_hz = sample_rate / size
        self.window = np.hanning(size)
        self.scale = 2.0 / self.window.sum()

    def levels(self, samples: np.ndarray) -> np.ndarray:
        magnitude = np.abs(np.fft.rfft(samples * self.window)) * self.scale
        return 20.0 * np.log10(np.maximum(magnitude, 1e-10))

    def interpolate(self, levels: np.ndarray, index: int) -> tuple[float, float]:
        """Parabolické spresnenie vrcholu: (frekvencia v Hz, úroveň v dB)."""
        left, mid, right = levels[index - 1], levels[index], levels[index + 1]
        denom = left - 2.0 * mid + right
        offset = 0.0 if denom == 0 else 0.5 * (left - right) / denom
        return (index + offset) * self.bin_hz, float(mid - 0.25 * (left - right) * offset)
