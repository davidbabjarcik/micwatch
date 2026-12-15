"""Dohľad nad procesmi zariadení: spustenie, odpojenie a automatické napojenie."""

from __future__ import annotations

import multiprocessing as mp
import queue
import time
from dataclasses import asdict

from ..config import ChannelConfig, Preset
from ..events import ALARM, INFO, Event
from . import devices as devices_module
from . import worker

RETRY_SECONDS = 2.0


class Manager:
    def __init__(self, preset: Preset, scan=devices_module.scan, target=worker.run, context=None):
        self.preset = preset
        self.scan = scan
        self.target = target
        self.context = context or mp.get_context("spawn")
        self.output = self.context.Queue()
        self.workers: dict[str, tuple] = {}  # kľúč -> (proces, fronta príkazov)
        self.wanted: set[str] = set()
        self.lost: set[str] = set()
        self.paused: set[str] = set()  # karty, ktoré práve meria skúška slučky
        self.next_try = 0.0
        self.available: list[dict] = []

    def select(self, keys: list[str]) -> None:
        """Vybrané zariadenia; ostatné sa zatvoria."""
        for key in list(self.workers):
            if key not in keys:
                self._stop(key)
        self.wanted = set(keys)
        self.lost &= self.wanted
        self.next_try = 0.0

    def refresh(self) -> list[dict]:
        self.available = self.scan()
        return self.available

    def send(self, device: str, command: dict) -> None:
        if device in self.workers:
            self.workers[device][1].put(command)

    def pause(self, key: str) -> None:
        self.paused.add(key)
        if key in self.workers:
            self._stop(key)

    def resume(self, key: str) -> None:
        self.paused.discard(key)
        self.next_try = 0.0

    def restart(self) -> None:
        """Po zmene prahov alebo kanálov sa streamy otvoria nanovo."""
        for key in list(self.workers):
            self._stop(key)
        self.next_try = 0.0

    def stop(self) -> None:
        self.wanted = set()
        for key in list(self.workers):
            self._stop(key)

    def poll(self, timeout: float = 0.0) -> list[dict]:
        """Správy od procesov a pokus o napojenie chýbajúcich zariadení."""
        messages = []
        try:
            while True:
                message = self.output.get(timeout=timeout) if timeout else self.output.get_nowait()
                timeout = 0.0
                messages += self._handle(message)
                if len(messages) >= 500:
                    break
        except queue.Empty:
            pass

        for key, (process, _) in list(self.workers.items()):
            if not process.is_alive() and self.output.empty():
                messages += self._lose(key, "Proces zariadenia skončil")

        if self.wanted - set(self.workers) - self.paused and time.monotonic() >= self.next_try:
            self.next_try = time.monotonic() + RETRY_SECONDS
            self._connect()
        return messages

    def _connect(self) -> None:
        try:
            present = {d["key"]: d for d in self.refresh()}
        except RuntimeError:
            return
        for key in self.wanted - set(self.workers) - self.paused:
            if key not in present:
                continue
            for index in range(present[key]["channels"]):
                self.preset.channel(key, index)
            commands = self.context.Queue()
            channels = {i: asdict(c) for i, c in self.preset.devices[key].items()}
            process = self.context.Process(
                target=self.target,
                args=(key, asdict(self.preset.thresholds), channels, self.output, commands),
                daemon=True,
            )
            process.start()
            self.workers[key] = (process, commands)

    def _handle(self, message: dict) -> list[dict]:
        key = message["device"]
        if key not in self.workers:
            return []  # oneskorená správa zo zatvoreného zariadenia
        if message["type"] == "lost":
            return self._lose(key, message["reason"])
        if message["type"] == "opened" and key in self.lost:
            self.lost.discard(key)
            back = Event("device", INFO, "Zariadenie je znova pripojené", active=False)
            return [message, {"type": "event", "device": key, "channel": None, "event": back.to_dict()}]
        if "config" in message:
            self.preset.devices[key][message["channel"]] = ChannelConfig.from_dict(message["config"])
        return [message]

    def _lose(self, key: str, reason: str) -> list[dict]:
        self._stop(key)
        self.next_try = time.monotonic() + RETRY_SECONDS
        if key in self.lost:
            return []  # odpojenie sa hlási raz, nie pri každom pokuse
        self.lost.add(key)
        event = Event("device", ALARM, f"Zariadenie odpojené: {reason}")
        return [{"type": "event", "device": key, "channel": None, "event": event.to_dict()}]

    def _stop(self, key: str) -> None:
        process, commands = self.workers.pop(key)
        commands.put({"cmd": "stop"})
        process.join(1.0)
        if process.is_alive():
            # pri odpojenom USB môže zatvorenie streamu zamrznúť
            process.terminate()
            process.join(1.0)
