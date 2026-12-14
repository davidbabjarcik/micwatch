"""Udalosť, ktorú detektory hlásia do UI a logu."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .dsp import band_label, iso_band

INFO, WARNING, ALARM = "info", "vystraha", "alarm"


@dataclass
class Event:
    kind: str  # ringing, feedback, silence, drop, crackle, hum, clipping, test, device
    severity: str
    message: str
    time: float = 0.0  # sekundy od začiatku streamu
    freq: float | None = None
    band: float | None = None
    active: bool = True  # False = stav skončil

    @classmethod
    def tone(cls, kind: str, severity: str, label: str, time: float, freq: float, active: bool = True) -> "Event":
        band = iso_band(freq)
        return cls(
            kind=kind,
            severity=severity,
            message=f"{label} {freq:.0f} Hz (EQ {band_label(band)})",
            time=time,
            freq=round(freq, 1),
            band=band,
            active=active,
        )

    def to_dict(self) -> dict:
        return asdict(self)
