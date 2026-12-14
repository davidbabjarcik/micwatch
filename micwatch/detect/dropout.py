"""Výpadok: digitálne ticho a pokles pod naučený šumový prah.

Ticho samo nie je chyba. Hlási sa len na kanáli, ktorý má byť živý.
"""

from __future__ import annotations

import numpy as np

from ..config import ChannelConfig, Thresholds
from ..events import ALARM, Event

# po otvorení zariadenia ovládač chvíľu posiela nuly
START_GRACE_SECONDS = 1.5


class DropoutDetector:
    def __init__(self, thresholds: Thresholds, channel: ChannelConfig):
        self.t = thresholds
        self.channel = channel
        self.silent_since: float | None = None
        self.low_since: float | None = None
        self.state: str | None = None  # None, "silence", "drop"

    def process(self, peak_db: float, rms_db: float, now: float) -> list[Event]:
        if now < START_GRACE_SECONDS:
            return []
        silent = peak_db < self.t.silence_dbfs
        floor = self.channel.noise_floor_dbfs
        low = not silent and floor is not None and rms_db < floor - self.t.floor_drop_db
        self.silent_since = (self.silent_since or now) if silent else None
        self.low_since = (self.low_since or now) if low else None

        state = None
        if self.channel.expect_live:
            if self.silent_since is not None and now - self.silent_since >= self.t.silence_seconds:
                state = "silence"
            elif self.low_since is not None and now - self.low_since >= self.t.floor_drop_seconds:
                state = "drop"
            elif (silent or low) and self.state:
                state = self.state  # prechod medzi tichom a poklesom nie je obnovenie

        if state == self.state:
            return []
        previous, self.state = self.state, state
        if state == "silence":
            return [Event("silence", ALARM, "Výpadok: digitálne ticho", now)]
        if state == "drop":
            return [Event("drop", ALARM, "Výpadok: signál pod šumovým prahom", now)]
        return [Event(previous, ALARM, "Signál sa obnovil", now, active=False)]


def learn_floor(rms_values: list[float]) -> float | None:
    """Šumový prah z nahratých blokov: nižší percentil, aby reč nevadila."""
    usable = [v for v in rms_values if v > -120.0]
    if not usable:
        return None
    return round(float(np.percentile(usable, 20)), 1)
