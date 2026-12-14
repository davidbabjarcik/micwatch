"""Demo režim: dve vymyslené karty s generovaným zvukom namiesto mikrofónov.

Scenár sa opakuje po 40 sekundách a ukáže postupne pískanie, výpadok, brum a praskanie.
"""

from __future__ import annotations

import queue
import time

import numpy as np

from . import signals as s
from .config import Preset
from .engine.session import DeviceSession
from .engine.worker import orphaned

LOOP_SECONDS = 40
BLOCK = s.RATE // 100
DEVICES = ("Demo karta A", "Demo karta B")
NAMES = {DEVICES[0]: ("Moderátor 1", "Moderátor 2"), DEVICES[1]: ("Hosť 1", "Hosť 2")}


def scan() -> list[dict]:
    return [{"key": k, "name": k, "index": i, "channels": 2, "sample_rate": s.RATE} for i, k in enumerate(DEVICES)]


def preset() -> Preset:
    result = Preset(name="Demo")
    for device, names in NAMES.items():
        for index, name in enumerate(names):
            channel = result.channel(device, index)
            channel.name = name
            channel.expect_live = True
            channel.noise_floor_dbfs = -70.0
    return result


def _slice(start: float, end: float) -> slice:
    return slice(int(start * s.RATE), int(end * s.RATE))


def scenario(device: str) -> np.ndarray:
    """Jedna slučka, tvar (vzorky, 2 kanály)."""
    if device == DEVICES[0]:
        first = s.speech(LOOP_SECONDS, -22, seed=11)
        part = _slice(8, 20)
        first[part] = s.noise(12, -60, seed=2) + s.feedback(12, 1003)
        second = s.speech(LOOP_SECONDS, -23, seed=12)
        second[_slice(14, 24)] = 0.0
    else:
        first = s.speech(LOOP_SECONDS, -22, seed=13)
        first[_slice(4, 30)] = s.noise(26, -68, seed=3) + s.hum(26, -42)
        second = s.speech(LOOP_SECONDS, -24, seed=14)
        second[_slice(10, 22)] = s.crackle(s.noise(12, -66, seed=4), tuple(np.arange(0.5, 11.5, 0.9)))
    return np.stack((first, second), axis=1)


def take(channel_noise_seed: int) -> np.ndarray:
    """Signál počas testu mikrofónu: ticho a potom reč."""
    return np.concatenate((s.noise(4, -70, seed=channel_noise_seed), s.speech(9, -20, seed=channel_noise_seed)))


def run(device_key: str, thresholds: dict, channels: dict, output, commands) -> None:
    """Náhrada za proces zariadenia so zvukovou kartou."""

    def send(message: dict) -> None:
        output.put({**message, "device": device_key})

    session = DeviceSession(s.RATE, thresholds, channels)
    signal = scenario(device_key)
    tests: dict[int, tuple[np.ndarray, int]] = {}
    send({"type": "opened", "sample_rate": s.RATE, "channel_count": 2})
    started = time.monotonic()
    done = 0
    last_status = 0.0
    while not orphaned(output):
        try:
            while True:
                command = commands.get_nowait()
                if command["cmd"] == "stop":
                    return
                if command["cmd"] == "start_test":
                    tests[command["channel"]] = (take(20 + command["channel"]), 0)
                session.command(command)
        except queue.Empty:
            pass

        due = int((time.monotonic() - started) * s.RATE / BLOCK)
        while done < due:
            offset = (done * BLOCK) % len(signal)
            block = signal[offset : offset + BLOCK].copy()
            for channel, (samples, position) in list(tests.items()):
                part = samples[position : position + BLOCK]
                if len(part) < BLOCK:
                    del tests[channel]
                    continue
                block[:, channel] = part
                tests[channel] = (samples, position + BLOCK)
            for message in session.feed(block):
                send(message)
            done += 1

        if time.monotonic() - last_status >= 0.1:
            last_status = time.monotonic()
            send(session.status())
        time.sleep(0.01)
