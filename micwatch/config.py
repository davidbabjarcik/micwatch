"""Prahy, nastavenia kanálov a presety (JSON)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


@dataclass
class Thresholds:
    # pískanie
    fb_prominence_db: float = 15.0
    fb_min_level_dbfs: float = -65.0
    fb_ring_seconds: float = 0.3
    fb_alarm_seconds: float = 0.7
    fb_alarm_growth_db: float = 6.0
    fb_hot_level_dbfs: float = -6.0
    fb_min_hz: float = 80.0
    fb_max_hz: float = 16000.0
    # výpadok
    silence_dbfs: float = -90.0
    silence_seconds: float = 0.5
    floor_drop_db: float = 10.0
    floor_drop_seconds: float = 1.0
    # clipping
    clip_dbfs: float = -0.1
    clip_samples: int = 3
    # praskanie
    crackle_ratio: float = 6.0
    crackle_min_step: float = 0.05
    crackle_count: int = 3
    crackle_window_seconds: float = 10.0
    # brum
    hum_prominence_db: float = 20.0
    hum_min_level_dbfs: float = -70.0
    hum_seconds: float = 3.0
    # vysoký rušivý tón
    whine_prominence_db: float = 25.0
    whine_min_level_dbfs: float = -85.0
    whine_seconds: float = 3.0
    # presluch
    crosstalk_source_dbfs: float = -40.0
    crosstalk_correlation: float = 0.6
    crosstalk_min_difference_db: float = 12.0
    # test mikrofónu
    test_silence_seconds: float = 4.0
    test_speech_seconds: float = 8.0
    test_min_speech_dbfs: float = -40.0
    test_max_noise_dbfs: float = -55.0
    test_min_snr_db: float = 20.0
    test_reference_tolerance_db: float = 6.0

    @classmethod
    def from_dict(cls, data: dict) -> "Thresholds":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class ChannelConfig:
    name: str = ""
    enabled: bool = True
    expect_live: bool = False
    noise_floor_dbfs: float | None = None
    # výsledok posledného dobrého testu mikrofónu
    reference: dict | None = None

    @classmethod
    def from_dict(cls, data: dict) -> "ChannelConfig":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class Preset:
    name: str = "Štúdio"
    thresholds: Thresholds = field(default_factory=Thresholds)
    # kľúč zariadenia -> číslo kanála (od 0) -> nastavenie
    devices: dict[str, dict[int, ChannelConfig]] = field(default_factory=dict)

    def channel(self, device: str, index: int) -> ChannelConfig:
        channels = self.devices.setdefault(device, {})
        if index not in channels:
            # Scarlett má popri mikrofónoch aj loopback vstupy, preto sú zapnuté prvé dva
            channels[index] = ChannelConfig(name=f"Kanál {index + 1}", enabled=index < 2)
        return channels[index]

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "thresholds": asdict(self.thresholds),
            "devices": {
                key: {str(i): asdict(c) for i, c in channels.items()}
                for key, channels in self.devices.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Preset":
        return cls(
            name=data.get("name", "Štúdio"),
            thresholds=Thresholds.from_dict(data.get("thresholds", {})),
            devices={
                key: {int(i): ChannelConfig.from_dict(c) for i, c in channels.items()}
                for key, channels in data.get("devices", {}).items()
            },
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        # najprv dočasný súbor, aby pád pri zápise nezničil uložený preset
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: Path) -> "Preset":
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
