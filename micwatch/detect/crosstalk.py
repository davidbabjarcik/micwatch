"""Presluch: signál z jedného vstupu sa objaví na druhom bez oneskorenia.

Zvuk, ktorý druhý mikrofón chytí vzduchom, prichádza neskôr (1 m je asi 3 ms),
elektrický presluch v kábli alebo krabičke nie. Porovnávajú sa len vstupy tej
istej karty, dve karty nemajú spoločné hodiny.
"""

from __future__ import annotations

import numpy as np

from ..config import Thresholds
from ..dsp import rms_dbfs

SIZE = 16384
MAX_LAG = 48  # hľadá sa do 1 ms na obe strany
ELECTRIC_LAG = 3


def check(source: np.ndarray, victim: np.ndarray, t: Thresholds) -> tuple[bool | None, float]:
    """(presluch áno/nie, o koľko dB je tichší). None = teraz sa to nedá posúdiť."""
    loud, quiet = rms_dbfs(source), rms_dbfs(victim)
    difference = loud - quiet
    if loud < t.crosstalk_source_dbfs or quiet < -100.0:
        return None, difference
    a = source - source.mean()
    b = victim - victim.mean()
    norm = float(np.sqrt(np.dot(a, a) * np.dot(b, b)))
    if norm == 0.0:
        return None, difference
    spectrum = np.fft.rfft(b, 2 * len(b)) * np.conj(np.fft.rfft(a, 2 * len(a)))
    correlation = np.fft.irfft(spectrum)
    window = np.concatenate((correlation[-MAX_LAG:], correlation[: MAX_LAG + 1])) / norm
    lag = int(np.argmax(np.abs(window))) - MAX_LAG
    found = (
        abs(lag) <= ELECTRIC_LAG
        and abs(window[lag + MAX_LAG]) >= t.crosstalk_correlation
        # rovnako hlasný signál z oboch mikrofónov je skôr rečník presne medzi nimi
        and difference >= t.crosstalk_min_difference_db
    )
    return bool(found), difference
