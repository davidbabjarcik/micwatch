"""Ring-out: zoznam všetkých zachytených frekvencií pri ladení zostavy."""

from __future__ import annotations

from .dsp import iso_band


class RingOut:
    def __init__(self):
        self.items: list[dict] = []

    def add(self, event: dict, channel_name: str) -> None:
        if event["kind"] not in ("ringing", "feedback") or not event["active"]:
            return
        freq = event["freq"]
        for item in self.items:
            if abs(item["freq"] - freq) <= 0.02 * freq:  # tá istá rezonancia
                if event["kind"] == "feedback":
                    item["kind"] = "feedback"
                item["channels"] = sorted({*item["channels"], channel_name})
                item["count"] += 1
                return
        self.items.append(
            {"freq": freq, "band": iso_band(freq), "kind": event["kind"], "channels": [channel_name], "count": 1}
        )
        self.items.sort(key=lambda i: i["freq"])

    def clear(self) -> None:
        self.items = []
