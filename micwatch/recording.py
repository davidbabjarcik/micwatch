"""Nahratie surových vstupov a ich spätný rozbor, na ladenie prahov podľa štúdia.

Nahrávky ostávajú v počítači. Rozbor ich pustí cez tie isté detektory ako apka.
"""

from __future__ import annotations

import queue
import re
import time
import wave
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import numpy as np

from .config import Preset
from .dsp import peak_dbfs, rms_dbfs
from .engine.session import DeviceSession

FULL_SCALE = 2**31 - 1


def write_wav(handle: wave.Wave_write, block: np.ndarray) -> None:
    handle.writeframes((np.clip(block, -1.0, 1.0).astype(np.float64) * FULL_SCALE).astype("<i4").tobytes())


def open_wav(path: Path, channels: int, rate: int) -> wave.Wave_write:
    handle = wave.open(str(path), "wb")
    handle.setnchannels(channels)
    handle.setsampwidth(4)
    handle.setframerate(rate)
    return handle


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        if handle.getsampwidth() != 4:
            raise ValueError("Rozbor číta len nahrávky z príkazu record")
        data = np.frombuffer(handle.readframes(handle.getnframes()), dtype="<i4")
        return data.reshape(-1, handle.getnchannels()) / FULL_SCALE, handle.getframerate()


def record(devices: list[dict], seconds: float, folder: Path) -> list[Path]:
    """Každá karta do vlastného súboru, všetky naraz."""
    import sounddevice as sd

    folder.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now():%Y-%m-%d_%H-%M-%S}"
    takes = []
    for number, device in enumerate(devices, 1):
        name = re.sub(r"[^\w\-]+", "_", device["key"]).strip("_")
        path = folder / f"{stamp}_{number}_{name}.wav"
        blocks: queue.Queue = queue.Queue()
        stream = sd.InputStream(
            device=device["index"],
            channels=device["channels"],
            samplerate=device["sample_rate"],
            dtype="float32",
            callback=lambda indata, frames, when, status, blocks=blocks: blocks.put(indata.copy()),
        )
        takes.append((path, stream, blocks, open_wav(path, device["channels"], device["sample_rate"])))

    def drain() -> None:
        for _, _, blocks, handle in takes:
            while not blocks.empty():
                write_wav(handle, blocks.get())

    try:
        for _, stream, _, _ in takes:
            stream.start()
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(0.1)
            drain()
    except KeyboardInterrupt:
        pass  # skončené nahrávanie sa aj tak uloží
    finally:
        for _, stream, _, _ in takes:
            stream.stop()
            stream.close()
        drain()
        for *_, handle in takes:
            handle.close()
    return [path for path, *_ in takes]


def analyze(path: Path, live: set[int], preset: Preset | None = None) -> dict:
    """Udalosti a úrovne z nahrávky. `live` sú kanály (od 0), ktoré majú byť živé."""
    data, rate = read_wav(path)
    preset = preset or Preset()
    channels = {}
    for index in range(data.shape[1]):
        config = preset.channel("nahravka", index)
        config.enabled = True
        config.expect_live = index in live
        channels[index] = asdict(config)
    session = DeviceSession(rate, asdict(preset.thresholds), channels)

    events = []
    step = rate // 100
    for start in range(0, len(data), step):
        for message in session.feed(data[start : start + step]):
            events.append({"channel": message["channel"], **message["event"]})

    levels = []
    block = rate // 10
    for index in range(data.shape[1]):
        values = [rms_dbfs(data[i : i + block, index]) for i in range(0, len(data) - block + 1, block)]
        levels.append(
            {
                "channel": index,
                "quiet": round(float(np.percentile(values, 10)), 1) if values else None,
                "loud": round(float(np.percentile(values, 90)), 1) if values else None,
                "peak": round(peak_dbfs(data[:, index]), 1),
            }
        )
    return {"seconds": len(data) / rate, "events": events, "levels": levels}
