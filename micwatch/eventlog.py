"""Log udalostí do CSV, jeden súbor na deň."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

COLUMNS = ("čas", "zariadenie", "kanál", "názov", "typ", "závažnosť", "frekvencia_Hz", "pásmo_EQ_Hz", "popis")


class EventLog:
    def __init__(self, folder: Path):
        self.folder = folder

    def write(self, event: dict, device: str, channel: int | None = None, name: str = "", when: datetime | None = None) -> Path:
        when = when or datetime.now()
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"micwatch-{when:%Y-%m-%d}.csv"
        new = not path.exists()
        # utf-8-sig a bodkočiarka, aby slovenský Excel otvoril súbor správne
        with path.open("a", newline="", encoding="utf-8-sig" if new else "utf-8") as handle:
            writer = csv.writer(handle, delimiter=";")
            if new:
                writer.writerow(COLUMNS)
            writer.writerow(
                (
                    f"{when:%Y-%m-%d %H:%M:%S}",
                    device,
                    "" if channel is None else channel + 1,
                    name,
                    event["kind"],
                    event["severity"],
                    "" if event.get("freq") is None else str(event["freq"]).replace(".", ","),
                    "" if event.get("band") is None else f"{event['band']:g}".replace(".", ","),
                    event["message"],
                )
            )
        return path
