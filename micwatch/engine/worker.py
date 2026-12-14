"""Proces jedného zariadenia: len vstupný stream, nič sa neposiela na výstup."""

from __future__ import annotations

import multiprocessing
import queue
import time

from .session import DeviceSession

STATUS_SECONDS = 0.1
STALL_SECONDS = 1.5


def orphaned(output) -> bool:
    """Po páde hlavného procesu nesmie zariadenie ostať otvorené."""
    parent = multiprocessing.parent_process()
    if parent is None or parent.is_alive():
        return False
    output.cancel_join_thread()  # neodoslané správy už nemá kto čítať
    return True


def run(device_key: str, thresholds: dict, channels: dict, output, commands) -> None:
    def send(message: dict) -> None:
        output.put({**message, "device": device_key})

    try:
        import sounddevice as sd

        from .devices import query_inputs

        device = next((d for d in query_inputs() if d["key"] == device_key), None)
        if device is None:
            send({"type": "lost", "reason": "Zariadenie nie je pripojené"})
            return

        rate = device["sample_rate"]
        session = DeviceSession(rate, thresholds, channels)
        blocks: queue.Queue = queue.Queue(maxsize=200)
        dropped = False

        def callback(indata, frames, time_info, status):
            nonlocal dropped
            try:
                blocks.put_nowait((indata.copy(), bool(status.input_overflow) or dropped))
                dropped = False
            except queue.Full:
                dropped = True

        with sd.InputStream(
            device=device["index"],
            channels=device["channels"],
            samplerate=rate,
            dtype="float32",
            blocksize=int(rate * 0.010),
            callback=callback,
        ) as stream:
            send({"type": "opened", "sample_rate": rate, "channel_count": device["channels"]})
            last_block = last_status = time.monotonic()
            while not orphaned(output):
                try:
                    command = commands.get_nowait()
                    if command["cmd"] == "stop":
                        return
                    session.command(command)
                except queue.Empty:
                    pass
                try:
                    block, lost = blocks.get(timeout=0.05)
                    last_block = time.monotonic()
                    for message in session.feed(block, lost):
                        send(message)
                except queue.Empty:
                    if not stream.active or time.monotonic() - last_block > STALL_SECONDS:
                        send({"type": "lost", "reason": "Zariadenie prestalo posielať zvuk"})
                        return
                if time.monotonic() - last_status >= STATUS_SECONDS:
                    last_status = time.monotonic()
                    send(session.status())
    except Exception as error:
        send({"type": "lost", "reason": str(error)})
