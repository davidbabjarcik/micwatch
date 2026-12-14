"""Analýza všetkých kanálov jedného zariadenia, bez závislosti od zvukovej karty."""

from __future__ import annotations

from dataclasses import asdict

import numpy as np

from ..analyzer import ChannelAnalyzer
from ..config import ChannelConfig, Thresholds
from ..detect import crosstalk
from ..events import WARNING, Event

CROSSTALK_EVERY_SECONDS = 0.5
CROSSTALK_HITS = 3
CROSSTALK_HOLD_SECONDS = 30.0


class DeviceSession:
    def __init__(self, sample_rate: int, thresholds: dict, channels: dict[int, dict]):
        self.sample_rate = sample_rate
        self.thresholds = Thresholds.from_dict(thresholds)
        self.analyzers: dict[int, ChannelAnalyzer] = {}
        for index, data in channels.items():
            channel = ChannelConfig.from_dict(data)
            if channel.enabled:
                self.analyzers[int(index)] = ChannelAnalyzer(sample_rate, self.thresholds, channel)
        self.next_check = 0
        self.hits: dict[tuple[int, int], int] = {}
        self.confirmed: dict[int, float] = {}  # kanál -> kedy sa presluch naposledy potvrdil

    def feed(self, block: np.ndarray, lost: bool = False) -> list[dict]:
        """`block` má tvar (vzorky, kanály)."""
        messages = []
        for index, analyzer in self.analyzers.items():
            if index >= block.shape[1]:
                continue
            if lost:
                analyzer.mark_discontinuity()
            for event in analyzer.feed(block[:, index]):
                message = {"type": "event", "channel": index, "event": event.to_dict()}
                if event.kind in ("noise", "test"):
                    # naučený prah a referencia sa majú uložiť do presetu
                    message["config"] = asdict(analyzer.channel)
                messages.append(message)
        return messages + self._crosstalk()

    def _crosstalk(self) -> list[dict]:
        if len(self.analyzers) < 2:
            return []
        seen = max(a.samples_seen for a in self.analyzers.values())
        if seen < max(self.next_check, crosstalk.SIZE):
            return []
        self.next_check = seen + int(CROSSTALK_EVERY_SECONDS * self.sample_rate)
        now = seen / self.sample_rate
        messages = []
        for victim, target in self.analyzers.items():
            for source, other in self.analyzers.items():
                if source == victim:
                    continue
                found, difference = crosstalk.check(
                    other.history[-crosstalk.SIZE :], target.history[-crosstalk.SIZE :], self.thresholds
                )
                if found is None:
                    continue
                pair = (source, victim)
                self.hits[pair] = self.hits.get(pair, 0) + 1 if found else 0
                if self.hits[pair] < CROSSTALK_HITS:
                    continue
                self.confirmed[victim] = now
                if target.crosstalk is None:
                    target.crosstalk = other.channel.name
                    text = f"Presluch: počuť tu {other.channel.name} (o {difference:.0f} dB tichšie)"
                    event = Event("crosstalk", WARNING, text, now)
                    messages.append({"type": "event", "channel": victim, "event": event.to_dict()})
            if target.crosstalk and now - self.confirmed[victim] > CROSSTALK_HOLD_SECONDS:
                target.crosstalk = None
                event = Event("crosstalk", WARNING, "Presluch sa už neprejavuje", now, active=False)
                messages.append({"type": "event", "channel": victim, "event": event.to_dict()})
        return messages

    def status(self) -> dict:
        channels = {}
        for index, a in self.analyzers.items():
            test = a.mic_test
            channels[index] = {
                "peak": round(a.peak, 1),
                "rms": round(a.rms, 1),
                "state": a.state(),
                "tones": a.feedback.ringing()
                + ([{"freq": round(a.whine.freq, 1), "kind": "whine", "level": round(a.whine.level, 1)}] if a.whine.active else []),
                "crosstalk": a.crosstalk,
                "learning": a.learning is not None,
                "test": None if test is None else {"phase": test.phase, "remaining": round(test.remaining, 1)},
            }
        return {"type": "status", "channels": channels}

    def command(self, command: dict) -> None:
        analyzer = self.analyzers.get(command.get("channel"))
        if analyzer is None:
            return
        if command["cmd"] == "learn_noise":
            analyzer.learn_noise()
        elif command["cmd"] == "start_test":
            analyzer.start_test()
        elif command["cmd"] == "set_channel":
            for name in ("name", "expect_live"):
                if name in command:
                    setattr(analyzer.channel, name, command[name])
