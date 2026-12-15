"""Umelý štúdiový reťazec s chybami: na testy a na demo režim skúšky slučky."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import loopback


@dataclass
class Fault:
    """Čo robí reťazec jedného kanála (výstup karty, krabička, kompresor, návrat na vstup)."""

    gain_db: float = -6.0
    lowpass_hz: float | None = None  # chýbajú výšky
    highpass_hz: float | None = None  # chýbajú hĺbky
    drive: float = 0.0  # saturácia kompresora, 0 = čisté
    noise_dbfs: float = -85.0
    hum_dbfs: float | None = None
    whine_hz: float | None = None
    whine_dbfs: float = -60.0
    crackle_times: tuple[float, ...] = ()  # sekundy od začiatku skúšobného signálu
    dropout: tuple[float, float] | None = None  # (začiatok, dĺžka) v sekundách
    crosstalk: dict[int, float] = field(default_factory=dict)  # z ktorého výstupu -> útlm v dB pri 1 kHz
    crosstalk_tilt: float = 1.0  # 1 = silnejší presluch vo výškach (kapacitná väzba)
    swap_to: int | None = None  # signál sa vráti na iný vstup


def _filter(x: np.ndarray, rate: int, low: float | None, high: float | None, tilt: float = 0.0) -> np.ndarray:
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1.0 / rate)
    response = np.ones_like(freqs)
    if low:
        response /= np.sqrt(1.0 + (freqs / low) ** 4)
    if high:
        response *= 1.0 / np.sqrt(1.0 + (high / np.maximum(freqs, 1.0)) ** 4)
    if tilt:
        response *= (np.maximum(freqs, 1.0) / 1000.0) ** tilt
    return np.fft.irfft(spectrum * response, len(x))


def simulate(tx: np.ndarray, rate: int, out_channel: int, faults: dict[int, Fault], lead: float = 0.5,
             latency_ms: float = 4.0, seed: int = 0) -> np.ndarray:
    """Nahrávka všetkých vstupov, keď sa `tx` prehráva na výstupe `out_channel`."""
    rng = np.random.default_rng(seed + out_channel)
    tail = int(rate * loopback.EXTRA_RECORD_SECONDS)
    offset = int(rate * (lead + latency_ms / 1000.0))
    length = offset + len(tx) + tail - int(rate * lead)
    channels = sorted(faults)
    rx = np.zeros((length, len(channels)), dtype=np.float64)
    t = np.arange(length) / rate
    own = faults[out_channel]
    target = own.swap_to if own.swap_to is not None else out_channel

    for column, channel in enumerate(channels):
        fault = faults[channel]
        path = np.zeros(length)
        if channel == target:
            clean = np.asarray(tx, dtype=np.float64)
            if own.lowpass_hz or own.highpass_hz:
                clean = _filter(clean, rate, own.lowpass_hz, own.highpass_hz)
            clean = clean * 10.0 ** (own.gain_db / 20.0)
            if own.drive:
                clean = np.tanh(own.drive * clean) / own.drive
            path[offset : offset + len(clean)] = clean
        elif out_channel in fault.crosstalk:
            coupled = _filter(np.asarray(tx, dtype=np.float64), rate, None, None, fault.crosstalk_tilt)
            coupled = coupled * 10.0 ** ((own.gain_db - fault.crosstalk[out_channel]) / 20.0)
            path[offset : offset + len(coupled)] = coupled

        path += rng.normal(0.0, 10.0 ** (fault.noise_dbfs / 20.0), length)
        if fault.hum_dbfs is not None:
            amp = 10.0 ** (fault.hum_dbfs / 20.0)
            for harmonic, share in ((1, 1.0), (2, 0.6), (3, 0.4)):
                path += amp * share * np.sin(2 * np.pi * 50.0 * harmonic * t)
        if fault.whine_hz:
            path += 10.0 ** (fault.whine_dbfs / 20.0) * np.sin(2 * np.pi * fault.whine_hz * t)
        if channel == target:
            for moment in own.crackle_times:
                start = offset + int(rate * moment)
                path[start : start + 3] += np.array([0.06, -0.05, 0.03])
            if own.dropout:
                begin = offset + int(rate * own.dropout[0])
                path[begin : begin + int(rate * own.dropout[1])] = 0.0
        rx[:, column] = path
    return np.clip(rx, -1.0, 1.0).astype(np.float32)


# štúdio v demo režime: dva kanály jednej karty, druhý má presluch z prvého a slabé výšky
def demo_faults(device: str) -> dict[int, Fault]:
    if device.endswith("B"):
        return {0: Fault(gain_db=-6.0), 1: Fault(gain_db=-6.0, whine_hz=18500.0, whine_dbfs=-62.0)}
    return {
        0: Fault(gain_db=-4.0, noise_dbfs=-80.0, hum_dbfs=-72.0),
        1: Fault(gain_db=-5.0, noise_dbfs=-84.0, lowpass_hz=6000.0, crosstalk={0: 38.0}),
    }


def demo_io(rate: int, channels: list[int], device: str = "Demo karta A"):
    faults = {c: f for c, f in demo_faults(device).items() if c in channels}

    def io(signal, channel):
        import time

        time.sleep(0.4)  # aby priebeh bol v apke vidieť
        return simulate(signal, rate, channel, faults)

    return io
